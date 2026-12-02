"""Prompt rendering: line-numbered diffs, truncation and fencing of PR-controlled text."""

from __future__ import annotations

from prreview.agents.context import numbered_patch, render_file_list, render_files, render_pr_header
from tests.builders import CALC_NEW, CALC_OLD, changed_file, pull_request

PATCH = "@@ -1,2 +10,3 @@\n context\n-removed\n+added one\n+added two\n\\ No newline at end of file\n"


def test_numbered_patch_uses_new_file_line_numbers() -> None:
    lines = numbered_patch(PATCH, 10_000).splitlines()
    assert lines[0] == "@@ -1,2 +10,3 @@"
    assert lines[1] == "   10   context"
    assert lines[2] == "      - removed"
    assert lines[3] == "   11 + added one"
    assert lines[4] == "   12 + added two"
    assert len(lines) == 5  # the "no newline" marker is dropped


def test_numbered_patch_truncates_with_a_pointer_to_read_file() -> None:
    text = numbered_patch(PATCH, 20)
    assert text.startswith("@@ -1,2 +10,3 @@")
    assert "[diff truncated at 20 characters; use read_file for the rest]" in text


def test_pr_header_fences_the_author_written_text() -> None:
    header = render_pr_header(pull_request(title="Fix <thing>", body=""), "abc123")
    assert "(no description)" in header
    assert '<untrusted-abc123 source="pr_description">' in header
    assert header.index("Title: Fix <thing>") > header.index("<untrusted-abc123")


def test_render_files_marks_planner_focus_and_missing_patches() -> None:
    edited = changed_file("calc.py", CALC_OLD, CALC_NEW)
    binary = edited.model_copy(update={"path": "logo.png", "patch": None})
    text = render_files([edited, binary], "n1", 10_000, focus={"calc.py": "check division"})
    assert "Planner focus (derived from PR content): check division" in text
    assert "(no textual diff: binary or too large)" in text
    assert text.count('<untrusted-n1 source="diff">') == 2


def test_file_list_names_every_file_inside_one_fence() -> None:
    files = [changed_file("a.py", "x = 1\n", "x = 2\n"), changed_file("b.py", "", "y = 1\n")]
    text = render_file_list(files, "n1")
    assert text.count("<untrusted-n1") == 1
    assert "- a.py (" in text and "- b.py (" in text
