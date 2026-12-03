"""WorkspaceStore caches one extracted snapshot per commit and never leaves half-built ones."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from prreview.config import WorkspaceSettings
from prreview.workspace.archive import ArchiveError
from prreview.workspace.store import WorkspaceStore
from tests.conftest import make_tarball

SHA = "a" * 40


class FakeGitHub:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.downloads = 0

    async def download_tarball(self, owner: str, repo: str, sha: str, max_bytes: int) -> bytes:
        self.downloads += 1
        await asyncio.sleep(0)
        return self.data


def _store(tmp_path: Path, data: bytes) -> tuple[WorkspaceStore, FakeGitHub]:
    github = FakeGitHub(data)
    return WorkspaceStore(WorkspaceSettings(root=tmp_path / "ws"), github), github  # type: ignore[arg-type]


def test_path_is_keyed_by_owner_repo_and_sha(tmp_path: Path) -> None:
    store, _ = _store(tmp_path, b"")
    assert store.path_for("octo", "demo", SHA) == tmp_path / "ws" / "octo" / "demo" / SHA


def test_path_rejects_a_branch_name_instead_of_a_sha(tmp_path: Path) -> None:
    store, _ = _store(tmp_path, b"")
    with pytest.raises(ValueError, match="40-character"):
        store.path_for("octo", "demo", "main")


def test_snapshot_is_downloaded_once_then_served_from_cache(tmp_path: Path) -> None:
    store, github = _store(tmp_path, make_tarball({"a.py": b"x = 1\n"}))
    first = asyncio.run(store.get("octo", "demo", SHA))
    second = asyncio.run(store.get("octo", "demo", SHA))
    assert first == second
    assert (first / "a.py").read_text() == "x = 1\n"
    assert github.downloads == 1


def test_concurrent_requests_share_one_download(tmp_path: Path) -> None:
    store, github = _store(tmp_path, make_tarball({"a.py": b"x"}))

    async def fetch_three() -> list[Path]:
        return list(await asyncio.gather(*(store.get("octo", "demo", SHA) for _ in range(3))))

    paths = asyncio.run(fetch_three())
    assert len(set(paths)) == 1
    assert github.downloads == 1


def test_failed_extraction_leaves_no_snapshot_or_staging_directory(tmp_path: Path) -> None:
    store, _ = _store(tmp_path, b"not a tarball")
    with pytest.raises(ArchiveError):
        asyncio.run(store.get("octo", "demo", SHA))
    assert not store.path_for("octo", "demo", SHA).exists()
    assert list((tmp_path / "ws" / "octo" / "demo").glob("*")) == []
