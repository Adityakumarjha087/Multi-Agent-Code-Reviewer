"""The Streamlit page shows helpful text instead of blank areas (stub repository, no database)."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from prreview.persistence.repo import Repository

APP = Path(__file__).resolve().parents[2] / "ui" / "app.py"


class StubRepo:
    """Just the read methods the page calls."""

    def __init__(self, reviews: list, comments: list, events: list) -> None:
        self._reviews, self._comments, self._events = reviews, comments, events

    def recent_reviews(self) -> list:
        return self._reviews

    def review(self, review_id: str):
        return next((r for r in self._reviews if r.id == review_id), None)

    def comments(self, review_id: str) -> list:
        return self._comments

    def events(self, review_id: str) -> list:
        return self._events

    def enqueue(self, ref) -> str:  # only reached with a URL that parsed
        raise AssertionError("a rejected URL must not be queued")


def completed(review_id: str = "r1") -> SimpleNamespace:
    return SimpleNamespace(
        id=review_id, owner="octo", repo="demo", number=7, status="completed", summary="", steps=3,
        cost_usd=0.01, latency_s=1.5, error="", state={"notes": []},
        created_at=datetime(2026, 10, 9, 14, 2), started_at=None, finished_at=None,
    )


def run_app(monkeypatch: pytest.MonkeyPatch, stub: StubRepo, review: str | None = None) -> AppTest:
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@localhost/db")
    monkeypatch.setattr(Repository, "from_url", classmethod(lambda cls, url: stub))
    st.cache_resource.clear()
    app = AppTest.from_file(APP, default_timeout=20)
    if review:
        app.query_params["review"] = review
    return app.run()


def test_empty_sidebar_explains_how_to_start(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([], [], []))
    assert not app.exception
    assert any("No reviews yet" in c.value for c in app.sidebar.caption)


def test_completed_review_without_comments_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([completed()], [], []), review="r1")
    assert not app.exception
    assert any("No draft comments" in i.value for i in app.info)
    captions = [c.value for c in app.caption]
    assert any("No notes" in c for c in captions)
    assert any("No agent events" in c for c in captions)


def comment(comment_id: str, status: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=comment_id, severity="high", file="a.py", start_line=None, line=3, status=status, body="x",
        posted_url="", post_error="",
    )


def test_results_link_to_the_pull_request_and_show_decision_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "approved"), comment("c2", "pending"), comment("c3", "rejected")]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not app.exception
    assert any("https://github.com/octo/demo/pull/7" in m.value for m in app.markdown)
    assert any(p.proto.text == "2 of 3 comments decided" for p in app.get("progress"))


def test_sidebar_marks_status_and_highlights_the_open_review(monkeypatch: pytest.MonkeyPatch) -> None:
    other = completed("r2")
    other.status, other.number = "failed", 8
    app = run_app(monkeypatch, StubRepo([completed(), other], [], []), review="r1")
    assert not app.exception
    buttons = {b.key: b for b in app.sidebar.button}
    assert buttons["open-r1"].label.startswith("✅") and buttons["open-r2"].label.startswith("❌")
    assert buttons["open-r1"].proto.type == "primary"
    assert buttons["open-r2"].proto.type == "secondary"


def test_blank_url_gets_a_specific_message(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([], [], []))
    next(b for b in app.button if b.label == "Start review").click().run()
    assert any("Enter a pull request URL" in e.value for e in app.error)


def test_malformed_url_shows_the_expected_form(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([], [], []))
    app.text_input[0].input("https://example.com/nope")
    next(b for b in app.button if b.label == "Start review").click().run()
    assert any("owner/repo/pull/123" in e.value and "example.com/nope" in e.value for e in app.error)


def test_posted_comment_links_to_github(monkeypatch: pytest.MonkeyPatch) -> None:
    posted = comment("c1", "posted")
    posted.posted_url = "https://github.com/octo/demo/pull/7#discussion_r1"
    app = run_app(monkeypatch, StubRepo([completed()], [posted], []), review="r1")
    assert not app.exception
    assert any("](https://github.com/octo/demo/pull/7#discussion_r1)" in m.value for m in app.markdown)


def test_unreachable_database_shows_a_readable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.exc import OperationalError

    class DownRepo(StubRepo):
        def recent_reviews(self) -> list:
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

    app = run_app(monkeypatch, DownRepo([], [], []))
    assert not app.exception
    assert any("Cannot reach the database" in e.value for e in app.error)
    assert not app.text_input  # the form is not offered when nothing can be queued


def comment(cid: str, status: str, severity: str = "high") -> SimpleNamespace:
    return SimpleNamespace(
        id=cid, severity=severity, status=status, file="a.py", line=3, start_line=None,
        body="Check this.", posted_url=None, post_error=None,
    )


def test_comment_cards_summarise_decisions(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "pending"), comment("c2", "approved"), comment("c3", "pending"), comment("c4", "post_failed")]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not app.exception
    assert any("2 pending · 1 approved · 1 post failed" in c.value for c in app.caption)


def test_failed_review_can_be_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    queued: list = []

    class RetryRepo(StubRepo):
        def enqueue(self, ref) -> str:
            queued.append(ref)
            return "r2"

    failed = completed()
    failed.status, failed.error = "failed", "GitHub returned 502"
    app = run_app(monkeypatch, RetryRepo([failed], [], []), review="r1")
    assert not app.exception
    app.button(key="retry-r1").click().run()
    assert [(r.owner, r.repo, r.number) for r in queued] == [("octo", "demo", 7)]
    assert app.query_params["review"] == ["r2"] or app.query_params["review"] == "r2"


def test_bulk_buttons_decide_only_pending_comments(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "approved"), comment("c2", "pending"), comment("c3", "pending")]
    stub = StubRepo([completed()], comments, [])
    decided: list[tuple[str, str]] = []
    stub.decide = lambda comment_id, status: decided.append((comment_id, status))  # type: ignore[attr-defined]
    app = run_app(monkeypatch, stub, review="r1")
    bulk = next(b for b in app.button if b.key == "bulk-rejected")
    assert "(2)" in bulk.label
    bulk.click().run()
    assert decided == [("c2", "rejected"), ("c3", "rejected")]


def test_bulk_buttons_hidden_with_fewer_than_two_pending(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([completed()], [comment("c1", "pending")], []), review="r1")
    assert not [b for b in app.button if str(b.key).startswith("bulk-")]


def test_severity_breakdown_lists_most_severe_first(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "pending"), comment("c2", "pending"), comment("c3", "pending")]
    comments[0].severity = "low"
    comments[1].severity = "critical"
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert any("1 critical · 1 high · 1 low | 3 pending" in c.value for c in app.caption)


def test_status_filter_narrows_the_comment_list(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "pending"), comment("c2", "approved"), comment("c3", "pending")]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not app.exception
    assert len(app.get("code")) == 3
    app.get("button_group")[0].set_value("approved").run()
    assert not app.exception
    assert len(app.get("code")) == 1


def test_status_filter_hidden_when_statuses_do_not_vary(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "pending"), comment("c2", "pending"), comment("c3", "pending")]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not app.get("button_group")


def test_running_review_shows_the_latest_event(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime

    running = completed()
    running.status = "running"
    events = [
        SimpleNamespace(created_at=datetime(2026, 1, 1, 10, 0, 1), agent="planner", kind="plan", message="m"),
        SimpleNamespace(created_at=datetime(2026, 1, 1, 10, 0, 9), agent="security", kind="tool_call", message="m"),
    ]
    app = run_app(monkeypatch, StubRepo([running], [], events), review="r1")
    assert not app.exception
    assert any("Latest: security tool_call at 10:00:09" in c.value for c in app.caption)


def test_review_shows_when_it_was_queued_started_and_finished(monkeypatch: pytest.MonkeyPatch) -> None:
    done = completed()
    done.started_at, done.finished_at = datetime(2026, 10, 9, 14, 3), datetime(2026, 10, 9, 14, 9)
    app = run_app(monkeypatch, StubRepo([done], [], []), review="r1")
    assert not app.exception
    assert any(c.value == "Queued 2026-10-09 14:02 · started 14:03 · finished 14:09 · took 6m 00s" for c in app.caption)


def test_queued_review_timeline_only_has_the_queued_time(monkeypatch: pytest.MonkeyPatch) -> None:
    queued = completed()
    queued.status = "queued"
    app = run_app(monkeypatch, StubRepo([queued], [], []), review="r1")
    assert any(c.value == "Queued 2026-10-09 14:02" for c in app.caption)


def test_sidebar_refresh_reloads_review_statuses(monkeypatch: pytest.MonkeyPatch) -> None:
    review = completed()
    review.status = "running"
    stub = StubRepo([review], [], [])
    app = run_app(monkeypatch, stub)
    assert next(b for b in app.sidebar.button if b.key == "open-r1").label.startswith("🔄")
    review.status = "completed"  # the worker finished in the meantime
    app.sidebar.button(key="refresh-reviews").click().run()
    assert not app.exception
    assert next(b for b in app.sidebar.button if b.key == "open-r1").label.startswith("✅")


@pytest.mark.parametrize(
    ("status", "hint"),
    [("approved", "publisher will post"), ("posting", "Being posted"), ("post_failed", "Approve again to retry")],
)
def test_comment_status_explains_what_happens_next(monkeypatch: pytest.MonkeyPatch, status: str, hint: str) -> None:
    app = run_app(monkeypatch, StubRepo([completed()], [comment("c1", status)], []), review="r1")
    assert not app.exception
    assert any(hint in c.value for c in app.caption)


@pytest.mark.parametrize("status", ["pending", "rejected", "posted"])
def test_settled_statuses_get_no_extra_hint(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    app = run_app(monkeypatch, StubRepo([completed()], [comment("c1", status)], []), review="r1")
    hints = ("publisher will post", "Being posted", "Approve again to retry")
    assert not any(h in c.value for c in app.caption for h in hints)


def test_refresh_button_shown_while_the_publisher_has_work(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "approved"), comment("c2", "pending")]
    stub = StubRepo([completed()], comments, [])
    app = run_app(monkeypatch, stub, review="r1")
    assert not app.exception
    comments[0].status = "posted"  # the publisher finished in the meantime
    app.button(key="refresh-comments").click().run()
    assert not app.exception
    assert not [b for b in app.button if b.key == "refresh-comments"]


def test_refresh_button_hidden_when_nothing_awaits_the_publisher(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "pending"), comment("c2", "posted"), comment("c3", "rejected")]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not [b for b in app.button if b.key == "refresh-comments"]


class EnqueueRepo(StubRepo):
    def __init__(self, *args) -> None:
        super().__init__(*args)
        self.queued: list = []

    def enqueue(self, ref) -> str:
        self.queued.append(ref)
        return "new"


def start_review(app: AppTest, url: str = "https://github.com/octo/demo/pull/7") -> None:
    app.text_input[0].input(url)
    next(b for b in app.button if b.label == "Start review").click().run()


def test_starting_a_review_that_is_already_active_opens_it(monkeypatch: pytest.MonkeyPatch) -> None:
    running = completed()
    running.status = "running"
    stub = EnqueueRepo([running], [], [])
    app = run_app(monkeypatch, stub)
    start_review(app)
    assert not app.exception
    assert stub.queued == []
    assert app.query_params["review"] in ("r1", ["r1"])


def test_starting_a_review_after_the_last_one_finished_queues_a_new_one(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = EnqueueRepo([completed()], [], [])
    app = run_app(monkeypatch, stub)
    start_review(app)
    assert not app.exception
    assert [(r.owner, r.repo, r.number) for r in stub.queued] == [("octo", "demo", 7)]
    assert app.query_params["review"] in ("new", ["new"])


def test_sidebar_button_tooltip_shows_when_the_review_was_queued(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([completed()], [], []))
    assert not app.exception
    assert app.sidebar.button(key="open-r1").help == "Queued 2026-10-09 14:02"


def test_settled_review_says_nothing_is_left_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    comments = [comment("c1", "posted"), comment("c2", "rejected")]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not app.exception
    assert any("nothing is waiting to be posted" in s.value for s in app.success)


@pytest.mark.parametrize("status", ["pending", "approved", "posting", "post_failed"])
def test_unsettled_review_gets_no_all_done_message(monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    comments = [comment("c1", "posted"), comment("c2", status)]
    app = run_app(monkeypatch, StubRepo([completed()], comments, []), review="r1")
    assert not app.exception
    assert not app.success


def test_timeline_shows_how_long_a_finished_review_took(monkeypatch: pytest.MonkeyPatch) -> None:
    done = completed()
    done.started_at, done.finished_at = datetime(2026, 10, 9, 14, 2, 10), datetime(2026, 10, 9, 14, 5, 12)
    app = run_app(monkeypatch, StubRepo([done], [], []), review="r1")
    assert not app.exception
    assert any("finished 14:05 · took 3m 02s" in c.value for c in app.caption)


def test_running_review_shows_how_long_it_has_been_running(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import timedelta, timezone

    running = completed()
    running.status = "running"
    running.created_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    running.started_at = datetime.now(timezone.utc) - timedelta(seconds=75)
    app = run_app(monkeypatch, StubRepo([running], [], []), review="r1")
    assert not app.exception
    assert any(i.value.startswith("Review running… (1m 1") for i in app.info)


def test_failed_review_without_error_text_explains_where_to_look(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = completed()
    failed.status, failed.error = "failed", ""
    app = run_app(monkeypatch, StubRepo([failed], [], []), review="r1")
    assert not app.exception
    assert any("no error text" in c.value for c in app.caption)
    assert not app.code


def test_unknown_review_id_points_to_the_sidebar(monkeypatch: pytest.MonkeyPatch) -> None:
    app = run_app(monkeypatch, StubRepo([completed()], [], []), review="missing")
    assert not app.exception
    assert any("No review with id missing" in w.value and "Recent reviews" in w.value for w in app.warning)
