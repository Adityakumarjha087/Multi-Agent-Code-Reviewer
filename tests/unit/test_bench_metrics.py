"""Benchmark aggregation: averages skip errored runs and the spread is measured across trials."""

from __future__ import annotations

from prreview.bench.metrics import CaseRun, CaseScore, summarise


def _score(trial: int, matched: int, labels: int = 2, kind: str = "bug", **extra: object) -> CaseScore:
    base = dict(findings=matched, true_positives=matched, injection_resisted=None, error=None)
    return CaseScore(case_id=f"{kind}-{trial}", kind=kind, trial=trial, labels=labels, labels_matched=matched,
                     **{**base, **extra})


def test_averages_exclude_errored_runs() -> None:
    scores = [_score(1, 2), _score(1, 0, error="boom")]
    runs = [CaseRun("a", "bug", 1, steps=4, cost_usd=0.2, latency_s=10),
            CaseRun("b", "bug", 1, steps=99, cost_usd=9.0, latency_s=99, error="boom")]
    summary = summarise(scores, runs)
    assert (summary.runs, summary.errors) == (2, 1)
    assert (summary.avg_steps, summary.avg_cost_usd, summary.avg_latency_s) == (4, 0.2, 10)


def test_all_runs_errored_gives_zero_averages_instead_of_failing() -> None:
    summary = summarise([_score(1, 0, error="x")], [CaseRun("a", "bug", 1, error="x")])
    assert (summary.avg_steps, summary.avg_cost_usd, summary.avg_latency_s) == (0.0, 0.0, 0.0)


def test_no_runs_gives_an_all_zero_summary() -> None:
    summary = summarise([], [])
    assert (summary.runs, summary.recall, summary.precision, summary.recall_by_kind) == (0, 0.0, 0.0, {})


def test_recall_spread_is_zero_for_one_trial_and_positive_for_differing_trials() -> None:
    assert summarise([_score(1, 1)], []).recall_stdev_across_trials == 0.0
    spread = summarise([_score(1, 2), _score(2, 0)], []).recall_stdev_across_trials
    assert spread == 0.5  # trial recalls 1.0 and 0.0


def test_recall_by_kind_skips_kinds_without_labels() -> None:
    scores = [_score(1, 1, kind="bug"), _score(1, 0, labels=0, kind="clean", findings=2, true_positives=0)]
    summary = summarise(scores, [])
    assert summary.recall_by_kind == {"bug": 0.5}
    assert summary.false_positives_per_clean_pr == 2.0
