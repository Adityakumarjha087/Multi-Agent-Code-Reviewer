"""The review models reject malformed LLM output and keep injection-proof shape (D7)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from prreview.schemas.review import (
    SEVERITY_RANK,
    DraftComment,
    Finding,
    FindingDraft,
    ReviewState,
    UsageRecord,
)
from tests.builders import pr_context

BASE = dict(
    category="logic_error", severity="high", confidence=0.8, file="a.py",
    line_start=3, line_end=4, title="t", explanation="e", evidence="x",
)


def _draft(**overrides: object) -> FindingDraft:
    return FindingDraft(**{**BASE, **overrides})


@pytest.mark.parametrize("field,value", [
    ("confidence", 1.5), ("confidence", -0.1), ("line_start", 0), ("line_end", 0),
    ("severity", "blocker"), ("category", "style"),
])
def test_finding_draft_rejects_out_of_range_values(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        _draft(**{field: value})


def test_finding_draft_has_no_approval_or_verdict_field() -> None:
    fields = set(FindingDraft.model_fields)
    assert not fields & {"approve", "approved", "verdict", "merge"}


def test_suggested_fix_is_optional() -> None:
    assert _draft().suggested_fix == ""


def test_findings_and_comments_get_distinct_short_ids() -> None:
    a, b = (Finding(**BASE, agent="bug") for _ in range(2))
    assert a.id != b.id and len(a.id) == 12
    c = DraftComment(finding_ids=[a.id], file="a.py", line=3, severity="high", body="x")
    assert c.status == "pending"


def test_severity_rank_orders_most_severe_first() -> None:
    assert sorted(SEVERITY_RANK, key=SEVERITY_RANK.get) == ["critical", "high", "medium", "low", "info"]


def test_total_cost_sums_usage_and_rounds() -> None:
    usage = [
        UsageRecord(agent="bug", model="m", input_tokens=1, output_tokens=1, cost_usd=0.1234567, latency_ms=1),
        UsageRecord(agent="security", model="m", input_tokens=1, output_tokens=1, cost_usd=0.0000004, latency_ms=1),
    ]
    state = ReviewState(review_id="r1", context=pr_context([]), usage=usage)
    assert state.total_cost_usd == 0.123457
    assert ReviewState(review_id="r2", context=pr_context([])).total_cost_usd == 0
