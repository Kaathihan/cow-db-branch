"""End-to-end CLI tests for cow-db-branch."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from cow_db_branch.cli import main


def test_cli_end_to_end_workflow(
    sample_sqlite_db: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store_dir = tmp_path / ".cowdb"
    s = str(store_dir)

    # init
    assert main(["init", "--db", str(sample_sqlite_db), "--store-dir", s, "--json"]) == 0
    init_out = json.loads(capsys.readouterr().out)
    assert init_out["manifest"]["active_branch"] == "main"
    assert init_out["clone"]["strategy"] in {"apfs_clone", "reflink", "copy_fallback"}

    # branch
    assert main(["branch", "staging", "--from", "main", "--store-dir", s, "--json"]) == 0
    branch_out = json.loads(capsys.readouterr().out)
    assert branch_out["branch"]["name"] == "staging"
    assert branch_out["branch"]["parent"] == "main"

    # subset
    assert (
        main(["subset", "main", "mini", "--limit", "10", "--store-dir", s, "--json"])
        == 0
    )
    subset_out = json.loads(capsys.readouterr().out)
    assert subset_out["subset"]["total_subset_rows"] == 20

    # list (human-readable)
    assert main(["list", "--store-dir", s]) == 0
    list_out = capsys.readouterr().out
    assert "* main" in list_out
    assert "staging" in list_out
    assert "mini" in list_out
    assert "[subset<=10]" in list_out

    # diff
    assert main(["diff", "main", "mini", "--store-dir", s, "--json"]) == 0
    diff_out = json.loads(capsys.readouterr().out)
    assert diff_out["has_changes"] is True

    # checkout mini & verify active DB has 10 users
    assert main(["checkout", "mini", "--store-dir", s]) == 0
    capsys.readouterr()
    conn = sqlite3.connect(str(sample_sqlite_db))
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 10
    conn.close()

    # rollback main & verify active DB has 50 users again
    assert main(["rollback", "main", "--store-dir", s]) == 0
    capsys.readouterr()
    conn = sqlite3.connect(str(sample_sqlite_db))
    assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 50
    conn.close()


def test_cli_error_returns_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = main(["list", "--store-dir", str(tmp_path / "missing-store")])
    assert rc == 1
    err = capsys.readouterr().err
    assert "Error:" in err
