"""SQLite diffing and human-readable / JSON report formatting."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from cow_db_branch.models import (
    BranchRecord,
    CloneResult,
    DiffReport,
    Manifest,
    SubsetReport,
    TableDiff,
)
from cow_db_branch.subset import is_sqlite_file


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _normalize_sql(sql: str | None) -> str:
    if not sql:
        return ""
    return " ".join(sql.split()).strip()


def _inspect_sqlite(path: Path) -> dict[str, tuple[str, int]]:
    """Return {table_name: (normalized_sql, row_count)} for a SQLite DB."""
    if not is_sqlite_file(path):
        raise ValueError(f"Diffing requires a SQLite 3 database: {path}")

    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name"
        ).fetchall()
        info: dict[str, tuple[str, int]] = {}
        for name, sql in rows:
            count = cur.execute(
                f"SELECT COUNT(*) FROM {_quote_ident(name)}"
            ).fetchone()[0]
            info[name] = (_normalize_sql(sql), int(count))
        return info
    finally:
        conn.close()


def diff_sqlite_branches(
    path_a: Path,
    path_b: Path,
    branch_a: str,
    branch_b: str,
) -> DiffReport:
    """Compare table schemas and row counts between two SQLite databases."""
    info_a = _inspect_sqlite(Path(path_a))
    info_b = _inspect_sqlite(Path(path_b))

    all_tables = sorted(set(info_a.keys()) | set(info_b.keys()))
    diffs: list[TableDiff] = []

    for table in all_tables:
        in_a = table in info_a
        in_b = table in info_b

        if not in_a and in_b:
            sql_b, rows_b = info_b[table]
            diffs.append(
                TableDiff(
                    table=table,
                    status="added",
                    schema_changed=True,
                    rows_a=None,
                    rows_b=rows_b,
                    row_delta=rows_b,
                    sql_a=None,
                    sql_b=sql_b,
                )
            )
        elif in_a and not in_b:
            sql_a, rows_a = info_a[table]
            diffs.append(
                TableDiff(
                    table=table,
                    status="removed",
                    schema_changed=True,
                    rows_a=rows_a,
                    rows_b=None,
                    row_delta=-rows_a,
                    sql_a=sql_a,
                    sql_b=None,
                )
            )
        else:
            sql_a, rows_a = info_a[table]
            sql_b, rows_b = info_b[table]
            schema_changed = sql_a != sql_b
            delta = rows_b - rows_a
            status = "modified" if (schema_changed or delta != 0) else "unchanged"
            diffs.append(
                TableDiff(
                    table=table,
                    status=status,
                    schema_changed=schema_changed,
                    rows_a=rows_a,
                    rows_b=rows_b,
                    row_delta=delta,
                    sql_a=sql_a,
                    sql_b=sql_b,
                )
            )

    return DiffReport(
        branch_a=branch_a,
        branch_b=branch_b,
        path_a=str(path_a),
        path_b=str(path_b),
        tables=diffs,
    )


def _format_bytes(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{int(value)} B" if unit == "B" else f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{num_bytes} B"


def _strategy_badge(strategy: str, fallback_reason: str | None = None) -> str:
    if fallback_reason and strategy == "copy_fallback":
        return f"{strategy} ({fallback_reason})"
    return strategy


def format_init(manifest: Manifest, clone_result: CloneResult) -> str:
    lines = [
        f"Initialized cow-db-branch store at {manifest.store_dir}",
        f"  Database : {manifest.db_path}",
        f"  Branch   : {manifest.active_branch} (active)",
        f"  Strategy : {_strategy_badge(clone_result.strategy.value, clone_result.fallback_reason)}",
        f"  Size     : {_format_bytes(clone_result.size_bytes)}",
        f"  SHA-256  : {clone_result.sha256}",
        f"  Time     : {clone_result.duration_ms:.2f} ms",
    ]
    return "\n".join(lines)


def format_branch(record: BranchRecord, clone_result: CloneResult) -> str:
    lines = [
        f"Created branch '{record.name}' from '{record.parent}'",
        f"  Strategy : {_strategy_badge(clone_result.strategy.value, clone_result.fallback_reason)}",
        f"  Size     : {_format_bytes(record.size_bytes)}",
        f"  SHA-256  : {record.sha256}",
        f"  Time     : {clone_result.duration_ms:.2f} ms",
    ]
    return "\n".join(lines)


def format_checkout(record: BranchRecord, clone_result: CloneResult, db_path: str) -> str:
    lines = [
        f"Switched to branch '{record.name}' -> {db_path}",
        f"  Strategy : {_strategy_badge(clone_result.strategy.value, clone_result.fallback_reason)}",
        f"  SHA-256  : {record.sha256}",
        f"  Time     : {clone_result.duration_ms:.2f} ms",
    ]
    return "\n".join(lines)


def format_rollback(record: BranchRecord, clone_result: CloneResult, db_path: str) -> str:
    lines = [
        f"Rolled back '{db_path}' to branch '{record.name}'",
        f"  Strategy : {_strategy_badge(clone_result.strategy.value, clone_result.fallback_reason)}",
        f"  SHA-256  : {record.sha256}",
        f"  Time     : {clone_result.duration_ms:.2f} ms",
    ]
    return "\n".join(lines)


def format_sync(record: BranchRecord, clone_result: CloneResult) -> str:
    lines = [
        f"Synced active database into branch '{record.name}'",
        f"  Strategy : {_strategy_badge(clone_result.strategy.value, clone_result.fallback_reason)}",
        f"  Size     : {_format_bytes(record.size_bytes)}",
        f"  SHA-256  : {record.sha256}",
        f"  Time     : {clone_result.duration_ms:.2f} ms",
    ]
    return "\n".join(lines)


def format_list(manifest: Manifest) -> str:
    if not manifest.branches:
        return "No branches found."

    header = f"Branches for {manifest.db_path} (store: {manifest.store_dir}):"
    rows: list[str] = [header]
    col_w = max(len(name) for name in manifest.branches) + 2

    for name, rec in manifest.branches.items():
        marker = "*" if name == manifest.active_branch else " "
        parent = rec.parent or "-"
        subset_tag = f" [subset<={rec.subset_limit}]" if rec.is_subset else ""
        rows.append(
            f"  {marker} {name:<{col_w}} parent={parent:<12} "
            f"strategy={rec.clone_strategy:<13} size={_format_bytes(rec.size_bytes):<10} "
            f"sha256={rec.sha256[:12]}{subset_tag}"
        )
    return "\n".join(rows)


def format_diff(report: DiffReport) -> str:
    lines = [
        f"Diff: {report.branch_a} -> {report.branch_b}",
    ]
    if not report.tables:
        lines.append("  (no user tables found)")
        return "\n".join(lines)

    name_w = max(len(t.table) for t in report.tables) + 2
    lines.append(
        f"  {'TABLE':<{name_w}} {'STATUS':<10} {'SCHEMA':<9} "
        f"{'ROWS_A':>8} {'ROWS_B':>8} {'DELTA':>8}"
    )
    lines.append("  " + "-" * (name_w + 47))

    for t in report.tables:
        ra = "-" if t.rows_a is None else str(t.rows_a)
        rb = "-" if t.rows_b is None else str(t.rows_b)
        if t.row_delta is None:
            delta_s = "-"
        elif t.row_delta > 0:
            delta_s = f"+{t.row_delta}"
        else:
            delta_s = str(t.row_delta)
        schema_s = "changed" if t.schema_changed else "same"
        lines.append(
            f"  {t.table:<{name_w}} {t.status:<10} {schema_s:<9} "
            f"{ra:>8} {rb:>8} {delta_s:>8}"
        )
    return "\n".join(lines)


def format_subset(report: SubsetReport, record: BranchRecord) -> str:
    lines = [
        f"Created subset branch '{report.new_branch}' from '{report.source_branch}' (limit={report.limit})",
        f"  Tables   : {report.tables_processed}",
        f"  Rows     : {report.total_subset_rows} / {report.total_source_rows}",
        f"  Size     : {_format_bytes(record.size_bytes)}",
        f"  SHA-256  : {record.sha256}",
        f"  Time     : {report.duration_ms:.2f} ms",
    ]
    for tbl, (src_c, sub_c) in report.per_table_counts.items():
        lines.append(f"    - {tbl}: {sub_c} / {src_c} rows")
    return "\n".join(lines)
