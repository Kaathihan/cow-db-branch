"""Tests for SQLite schema/row diffing and lightweight subsetting."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from cow_db_branch.store import BranchStore


def test_sqlite_diff_detects_added_removed_schema_and_row_changes(
    sample_sqlite_db: Path, tmp_path: Path
) -> None:
    store = BranchStore(tmp_path / ".cowdb")
    store.init(sample_sqlite_db)
    store.create_branch("exp", from_branch="main")
    store.checkout("exp")

    # Mutate active DB: add a table, alter users schema, add rows, drop orders
    conn = sqlite3.connect(str(sample_sqlite_db))
    conn.execute("ALTER TABLE users ADD COLUMN role TEXT DEFAULT 'member'")
    conn.execute("INSERT INTO users (email, plan, role) VALUES ('extra@x.io', 'pro', 'admin')")
    conn.execute("CREATE TABLE audit_log (id INTEGER PRIMARY KEY, event TEXT)")
    conn.execute("INSERT INTO audit_log (event) VALUES ('init'), ('migrate')")
    conn.execute("DROP TABLE orders")
    conn.commit()
    conn.close()

    # Diff main against @active
    report = store.diff("main", "@active")
    assert report.has_changes is True

    by_table = {t.table: t for t in report.tables}
    assert by_table["audit_log"].status == "added"
    assert by_table["audit_log"].rows_b == 2
    assert by_table["orders"].status == "removed"
    assert by_table["orders"].rows_a == 250
    assert by_table["users"].status == "modified"
    assert by_table["users"].schema_changed is True
    assert by_table["users"].row_delta == 1


def test_subset_creates_lightweight_sqlite_branch(
    sample_sqlite_db: Path, tmp_path: Path
) -> None:
    store = BranchStore(tmp_path / ".cowdb")
    store.init(sample_sqlite_db)

    record, subset_report = store.subset("main", "lite-dev", limit=20)
    assert record.is_subset is True
    assert record.subset_limit == 20
    assert record.parent == "main"
    assert record.clone_strategy == "sqlite_subset"
    assert subset_report.tables_processed == 2
    assert subset_report.per_table_counts["users"] == (50, 20)
    assert subset_report.per_table_counts["orders"] == (250, 20)

    # Verify indexes and views were preserved on the subsetted branch
    snap_conn = sqlite3.connect(record.snapshot_file)
    objects = {
        row[0]: row[1]
        for row in snap_conn.execute(
            "SELECT name, type FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'"
        ).fetchall()
    }
    assert objects["idx_orders_user_id"] == "index"
    assert objects["pro_users"] == "view"
    snap_conn.close()

    # Diff main vs lite-dev should show exact row reductions with unchanged schemas
    diff = store.diff("main", "lite-dev")
    by_table = {t.table: t for t in diff.tables}
    assert by_table["users"].schema_changed is False
    assert by_table["users"].row_delta == -30
    assert by_table["orders"].schema_changed is False
    assert by_table["orders"].row_delta == -230


def test_subset_rejects_negative_limit(
    sample_sqlite_db: Path, tmp_path: Path
) -> None:
    store = BranchStore(tmp_path / ".cowdb")
    store.init(sample_sqlite_db)

    with pytest.raises(ValueError, match="non-negative"):
        store.subset("main", "bad", limit=-5)
