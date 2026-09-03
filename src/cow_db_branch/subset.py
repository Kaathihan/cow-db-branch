"""Lightweight SQLite database subsetting engine."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

from cow_db_branch.models import SubsetReport


def _quote_ident(name: str) -> str:
    """Safely quote a SQLite identifier."""
    return '"' + name.replace('"', '""') + '"'


def is_sqlite_file(path: Path) -> bool:
    """Return True if `path` has the SQLite 3 file header."""
    if not path.is_file():
        return False
    try:
        with path.open("rb") as fh:
            header = fh.read(16)
        return header == b"SQLite format 3\x00"
    except OSError:
        return False


def subset_sqlite_db(
    src_db: Path,
    dst_db: Path,
    *,
    limit: int = 100,
    source_branch: str = "",
    new_branch: str = "",
) -> SubsetReport:
    """Create a lightweight subsetted SQLite database with at most `limit` rows per table.

    Preserves all table schemas, indexes, views, and triggers while copying up to
    `limit` rows per user table.
    """
    if limit < 0:
        raise ValueError(f"--limit must be non-negative, got {limit}")

    src_db = Path(src_db)
    dst_db = Path(dst_db)

    if not src_db.is_file():
        raise FileNotFoundError(f"Source database not found: {src_db}")
    if not is_sqlite_file(src_db):
        raise ValueError(f"Subsetting requires a SQLite 3 database: {src_db}")

    dst_db.parent.mkdir(parents=True, exist_ok=True)
    if dst_db.exists():
        dst_db.unlink()

    start = time.perf_counter()
    per_table_counts: dict[str, tuple[int, int]] = {}
    total_source_rows = 0
    total_subset_rows = 0

    src_conn = sqlite3.connect(f"file:{src_db.resolve()}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(dst_db))
    try:
        src_cur = src_conn.cursor()
        tables = src_cur.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL "
            "ORDER BY name"
        ).fetchall()

        secondary_objects = src_cur.execute(
            "SELECT type, name, sql FROM sqlite_master "
            "WHERE type IN ('index', 'view', 'trigger') "
            "AND name NOT LIKE 'sqlite_%' AND sql IS NOT NULL "
            "ORDER BY CASE type WHEN 'index' THEN 1 WHEN 'view' THEN 2 ELSE 3 END, name"
        ).fetchall()

        dst_cur = dst_conn.cursor()
        dst_cur.execute("PRAGMA foreign_keys = OFF;")

        # Create all user tables first
        for _, create_sql in tables:
            dst_cur.execute(create_sql)

        # Attach source DB in read-only mode to stream rows directly in SQLite
        escaped_src = str(src_db.resolve()).replace("'", "''")
        dst_cur.execute(f"ATTACH DATABASE '{escaped_src}' AS src_db;")

        for table_name, _ in tables:
            q_table = _quote_ident(table_name)
            src_count = dst_cur.execute(
                f"SELECT COUNT(*) FROM src_db.{q_table}"
            ).fetchone()[0]
            dst_cur.execute(
                f"INSERT INTO main.{q_table} "
                f"SELECT * FROM src_db.{q_table} LIMIT ?",
                (limit,),
            )
            sub_count = dst_cur.execute(
                f"SELECT COUNT(*) FROM main.{q_table}"
            ).fetchone()[0]
            per_table_counts[table_name] = (int(src_count), int(sub_count))
            total_source_rows += int(src_count)
            total_subset_rows += int(sub_count)

        dst_conn.commit()
        dst_cur.execute("DETACH DATABASE src_db;")

        # Recreate indexes, views, and triggers
        for _, _, obj_sql in secondary_objects:
            dst_cur.execute(obj_sql)

        dst_conn.commit()
    except Exception:
        dst_conn.close()
        src_conn.close()
        if dst_db.exists():
            dst_db.unlink()
        raise
    else:
        dst_conn.close()
        src_conn.close()

    duration_ms = round((time.perf_counter() - start) * 1000.0, 3)
    return SubsetReport(
        source_branch=source_branch,
        new_branch=new_branch,
        limit=limit,
        tables_processed=len(tables),
        total_source_rows=total_source_rows,
        total_subset_rows=total_subset_rows,
        per_table_counts=per_table_counts,
        duration_ms=duration_ms,
    )
