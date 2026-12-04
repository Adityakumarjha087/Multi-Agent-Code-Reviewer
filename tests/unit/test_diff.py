"""Tests for unified-diff parsing."""

import pytest

from prreview.github.diff import DiffParseError, new_side_lines, parse_patch, unified_patch
from prreview.schemas.github import ChangedFile

PATCH = """@@ -10,4 +10,5 @@ def f():
 context a
-removed b
+added b
+added c
 context d
@@ -40 +41,2 @@
-old
+new
+newer
\\ No newline at end of file"""


def test_parses_line_numbers_for_each_hunk() -> None:
    first, second = parse_patch(PATCH)
    assert (first.new_start, first.new_lines) == (10, 5)
    assert first.added_lines == [11, 12]
    assert first.removed_lines == [11]
    assert second.old_lines == 1  # omitted length means 1
    assert second.added_lines == [41, 42]
    assert second.removed_lines == [40]


def test_commentable_lines_cover_new_side_of_hunks() -> None:
    file = ChangedFile(path="a.py", status="modified", additions=4, deletions=2, patch=PATCH, hunks=parse_patch(PATCH))
    assert file.commentable_lines == {10, 11, 12, 13, 14, 41, 42}


def test_rejects_text_before_first_hunk() -> None:
    with pytest.raises(DiffParseError):
        parse_patch("garbage\n@@ -1 +1 @@\n-a\n+b")


def test_empty_patch_has_no_hunks() -> None:
    assert parse_patch("") == []


def test_new_side_lines_numbers_added_and_context_lines_only() -> None:
    lines = new_side_lines(PATCH)
    assert lines == {10: "context a", 11: "added b", 12: "added c", 13: "context d", 41: "new", 42: "newer"}


def test_new_side_lines_of_an_empty_patch_is_empty() -> None:
    assert new_side_lines("") == {}


def test_empty_context_line_without_its_leading_space_still_advances_both_sides() -> None:
    patch = "@@ -1,3 +1,3 @@\n a\n\n-b\n+c"  # GitHub can strip the space of a blank context line
    (hunk,) = parse_patch(patch)
    assert (hunk.added_lines, hunk.removed_lines) == ([3], [3])


def test_unified_patch_round_trips_through_the_parser() -> None:
    patch = unified_patch("a\nb\nc\n", "a\nB\nc\nd\n")
    (hunk,) = parse_patch(patch)
    assert (hunk.removed_lines, hunk.added_lines) == ([2], [2, 4])
    assert not any(line.startswith(("---", "+++")) for line in patch.splitlines())


def test_unified_patch_of_identical_text_is_empty() -> None:
    assert unified_patch("same\n", "same\n") == ""
