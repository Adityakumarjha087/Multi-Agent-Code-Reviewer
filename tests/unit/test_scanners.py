"""Secret and dependency scanners: every credential format, masking, and what must be ignored."""

from __future__ import annotations

import httpx
import pytest

from prreview.scanners import mask_secret, scan_dependencies, scan_secrets
from tests.builders import changed_file

SAMPLES = {
    "private_key": "-----BEGIN RSA PRIVATE KEY-----",
    "aws_access_key": "AKIA" + "ABCDEFGHIJKLMNOP",
    "github_token": "ghp_" + "a" * 36,
    "anthropic_key": "sk-ant-" + "x" * 24,
    "slack_token": "xoxb-" + "1234567890",
}


@pytest.mark.parametrize("kind", sorted(SAMPLES))
def test_each_high_confidence_format_is_a_masked_finding(kind: str) -> None:
    secret = SAMPLES[kind]
    findings, candidates = scan_secrets([changed_file("cfg.py", "", f"value = '{secret}'\n")])
    assert [f.category for f in findings] == ["hardcoded_secret"]
    assert kind.replace("_", " ") in findings[0].title
    assert secret not in findings[0].evidence
    assert "[redacted]" in findings[0].evidence
    assert candidates == []


def test_removed_and_unchanged_lines_are_not_scanned() -> None:
    old = f"KEY = '{SAMPLES['github_token']}'\nkeep = 1\n"
    findings, candidates = scan_secrets([changed_file("cfg.py", old, "keep = 1\nother = 2\n")])
    assert findings == [] and candidates == []


def test_short_generic_values_are_not_candidates() -> None:
    _, candidates = scan_secrets([changed_file("cfg.py", "", 'password = "abc"\ntoken = "long-enough-value"\n')])
    assert [(c.line, c.kind) for c in candidates] == [(2, "generic_secret")]


def test_mask_secret_keeps_four_characters_and_other_text() -> None:
    masked = mask_secret(f"x = {SAMPLES['aws_access_key']} # prod", "aws_access_key")
    assert masked == "x = AKIA****[redacted] # prod"


def osv_client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_only_requirement_files_are_checked_for_dependencies() -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no OSV call expected")

    other = changed_file("notes.txt", "", "pyyaml==5.3\n")
    async with osv_client(never) as http:
        assert await scan_dependencies([other], http) == []


async def test_unpinned_and_range_requirements_are_not_queried() -> None:
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no OSV call expected")

    reqs = changed_file("requirements.txt", "", "requests>=2\nflask\nnumpy>=1,<2\n# pyyaml==5.3 in a comment\n")
    async with osv_client(never) as http:
        assert await scan_dependencies([reqs], http) == []


async def test_long_advisory_lists_are_truncated_in_the_explanation() -> None:
    vulns = [{"id": f"PYSEC-{n}"} for n in range(7)]
    reqs = changed_file("requirements.txt", "", "pyyaml==5.3\n")
    async with osv_client(lambda r: httpx.Response(200, json={"results": [{"vulns": vulns}]})) as http:
        findings = await scan_dependencies([reqs], http)
    assert "7 advisories" in findings[0].explanation
    assert "PYSEC-4 ..." in findings[0].explanation and "PYSEC-5" not in findings[0].explanation


async def test_osv_failure_is_raised_not_swallowed() -> None:
    reqs = changed_file("requirements.txt", "", "pyyaml==5.3\n")
    async with osv_client(lambda r: httpx.Response(503)) as http:
        with pytest.raises(httpx.HTTPStatusError):
            await scan_dependencies([reqs], http)
