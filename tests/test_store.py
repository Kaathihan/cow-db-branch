"""Tests for BranchStore lifecycle: init, branch, checkout, rollback, sync, list."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from cow_db_branch.cow import sha256_file
from cow_db_branch.store import BranchStore, BranchStoreError


def test_init_and_branch_lineage_and_checksums(
    sample_sqlite_db: Path, tmp_path: Path
) -> None:
    store_dir = tmp_path / ".cowdb"
    store = BranchStore(store_dir)

    manifest, init_clone = store.init(sample_sqlite_db)
    assert manifest.active_branch == "main"
    assert "main" in manifest.branches
    assert manifest.branches["main"].parent is None
    assert manifest.branches["main"].sha256 == init_clone.sha256
    assert (store_dir / "manifest.json").is_file()

    feat_rec, feat_clone = store.create_branch("feat-auth", from_branch="main")
    assert feat_rec.parent == "main"
    assert feat_rec.sha256 == sha256_file(sample_sqlite_db)
    assert feat_rec.clone_strategy == feat_clone.strategy.value

    sub_rec, _ = store.create_branch("feat-auth-v2", from_branch="feat-auth")
    assert sub_rec.parent == "feat-auth"

    loaded = json.loads((store_dir / "manifest.json").read_text(encoding="utf-8"))
    assert set(loaded["branches"].keys()) == {"main", "feat-auth", "feat-auth-v2"}
    assert loaded["branches"]["feat-auth-v2"]["parent"] == "feat-auth"


def test_checkout_mutate_and_rollback(sample_sqlite_db: Path, tmp_path: Path) -> None:
    store = BranchStore(tmp_path / ".cowdb")
    store.init(sample_sqlite_db)
    store.create_branch("dev", from_branch="main")

    # Checkout dev and mutate the active database
    manifest, _, _ = store.checkout("dev")
    assert manifest.active_branch == "dev"

    conn = sqlite3.connect(str(sample_sqlite_db))
    conn.execute("DELETE FROM users")
    conn.commit()
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
    conn.close()

    # Rollback to main restores all 50 users
    rb_manifest, _, _ = store.rollback("main")
    assert rb_manifest.active_branch == "main"

    conn = sqlite3.connect(str(sample_sqlite_db))
    count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    conn.close()
    assert count == 50


def test_sync_updates_active_branch_snapshot(
    sample_sqlite_db: Path, tmp_path: Path
) -> None:
    store = BranchStore(tmp_path / ".cowdb")
    store.init(sample_sqlite_db)
    store.create_branch("feature", from_branch="main")
    store.checkout("feature")

    conn = sqlite3.connect(str(sample_sqlite_db))
    conn.execute("INSERT INTO users (email, plan) VALUES ('new@example.com', 'pro')")
    conn.commit()
    conn.close()

    updated_rec, _ = store.sync()
    assert updated_rec.sha256 == sha256_file(sample_sqlite_db)

    diff = store.diff("main", "feature")
    users_diff = next(t for t in diff.tables if t.table == "users")
    assert users_diff.rows_a == 50
    assert users_diff.rows_b == 51
    assert users_diff.row_delta == 1


def test_store_validation_errors(sample_sqlite_db: Path, tmp_path: Path) -> None:
    store = BranchStore(tmp_path / ".cowdb")

    with pytest.raises(BranchStoreError):
        store.list_branches()

    store.init(sample_sqlite_db)

    with pytest.raises(BranchStoreError):
        store.init(sample_sqlite_db, force=False)

    with pytest.raises(BranchStoreError):
        store.create_branch("main")

    with pytest.raises(BranchStoreError):
        store.create_branch("../escape")

    with pytest.raises(BranchStoreError):
        store.create_branch("@active")

    with pytest.raises(BranchStoreError):
        store.create_branch("ok", from_branch="nonexistent")

    with pytest.raises(BranchStoreError):
        store.checkout("nonexistent")
