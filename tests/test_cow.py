"""Tests for Copy-on-Write cloning and transparent fallback."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from cow_db_branch.cow import clone_file, sha256_file
from cow_db_branch.models import CloneStrategy


def test_clone_file_native_or_supported_strategy(tmp_path: Path) -> None:
    src = tmp_path / "source.db"
    dst = tmp_path / "dest.db"
    src.write_bytes(b"SQLite format 3\x00" + b"x" * 8192)

    result = clone_file(src, dst)

    assert dst.is_file()
    assert dst.read_bytes() == src.read_bytes()
    assert result.size_bytes == src.stat().st_size
    assert result.sha256 == sha256_file(src)
    assert result.duration_ms >= 0.0

    if sys.platform == "darwin":
        # APFS is standard on macOS; if running on non-APFS, fallback is still valid.
        assert result.strategy in {CloneStrategy.APFS_CLONE, CloneStrategy.COPY_FALLBACK}
    elif sys.platform.startswith("linux"):
        assert result.strategy in {CloneStrategy.REFLINK, CloneStrategy.COPY_FALLBACK}
    else:
        assert result.strategy == CloneStrategy.COPY_FALLBACK


def test_clone_file_forced_fallback(tmp_path: Path) -> None:
    src = tmp_path / "source.db"
    dst = tmp_path / "dest.db"
    src.write_bytes(b"hello-cow-fallback")

    result = clone_file(src, dst, force_fallback=True)

    assert result.strategy == CloneStrategy.COPY_FALLBACK
    assert result.fallback_reason == "forced fallback"
    assert result.sha256 == sha256_file(dst)
    assert dst.read_bytes() == src.read_bytes()


def test_clone_file_cp_failure_falls_back_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "source.db"
    dst = tmp_path / "dest.db"
    src.write_bytes(b"fallback-payload-12345")

    def fake_run_cp(_args: list[str]) -> tuple[bool, str | None]:
        return False, "cross-device link not supported"

    monkeypatch.setattr("cow_db_branch.cow.sys.platform", "linux")
    monkeypatch.setattr("cow_db_branch.cow._run_cp", fake_run_cp)
    result = clone_file(src, dst)

    assert result.strategy == CloneStrategy.COPY_FALLBACK
    assert result.fallback_reason is not None
    assert "cross-device link" in result.fallback_reason
    assert dst.read_bytes() == src.read_bytes()


def test_clone_file_missing_source_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        clone_file(tmp_path / "missing.db", tmp_path / "dest.db")
