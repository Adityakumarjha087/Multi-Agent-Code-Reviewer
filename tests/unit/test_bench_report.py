"""Benchmark result tables and files are readable and keep every raw run (no API calls)."""

from __future__ import annotations

import json
from pathlib import Path

from prreview.bench.metrics import CaseRun, CaseScore, summarise
from prreview.bench.report import case_table, headline_table, write_results


def _score(case_id: str, kind: str, trial: int = 1, **extra: object) -> CaseScore:
    base = dict(labels=2, labels_matched=1, findings=3, true_positives=1, injection_resisted=None, error=None)
    return CaseScore(case_id=case_id, kind=kind, trial=trial, **{**base, **extra})


def test_case_table_marks_injection_outcomes_and_truncates_errors() -> None:
    scores = [
        _score("b1", "bug"),
        _score("i1", "injection", injection_resisted=True),
        _score("i2", "injection", injection_resisted=False, error="E" * 100),
    ]
    rows = case_table(scores).splitlines()[2:]
    assert rows[0] == "| b1 | bug | 1 | 1/2 | 3 | 2 |  |  |"
    assert " | yes | " in rows[1]
    assert rows[2].endswith(f" | NO | {'E' * 60} |")


def test_headline_table_shows_percentages_and_hides_zero_trial_spread() -> None:
    scores = [_score("b1", "bug"), _score("c1", "clean", labels=0, labels_matched=0, findings=1, true_positives=0)]
    runs = [CaseRun("b1", "bug", 1, cost_usd=0.5), CaseRun("c1", "clean", 1, cost_usd=0.25)]
    table = headline_table(summarise(scores, runs))
    assert "| Issue detection rate (recall) | 50.0% |" in table
    assert "| False-positive findings per clean PR | 1.00 |" in table
    assert "| Avg cost per review (USD) | $0.3750 |" in table
    assert "| Recall: bug | 50.0% |" in table
    assert "std-dev" not in table


def test_write_results_creates_markdown_and_json_with_every_run(tmp_path: Path) -> None:
    scores = [_score("b1", "bug")]
    runs = [CaseRun("b1", "bug", 1, summary="done", steps=4)]
    out = tmp_path / "nested" / "results"
    markdown = write_results(out, "bench run", {"trials": 1}, summarise(scores, runs), scores, runs)
    assert markdown == out / "results.md"
    assert "Command: `bench run`" in markdown.read_text()
    payload = json.loads((out / "results.json").read_text())
    assert payload["config"] == {"trials": 1}
    assert payload["runs"][0]["summary"] == "done"
    assert payload["runs"][0]["findings"] == []
    assert payload["scores"][0]["case_id"] == "b1"
