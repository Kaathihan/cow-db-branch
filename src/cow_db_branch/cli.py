"""Command-line interface for cow-db-branch."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cow_db_branch import __version__
from cow_db_branch.report import (
    format_branch,
    format_checkout,
    format_diff,
    format_init,
    format_list,
    format_rollback,
    format_subset,
    format_sync,
)
from cow_db_branch.store import DEFAULT_STORE_DIR, BranchStore, BranchStoreError


def _add_common_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--store-dir",
        type=Path,
        default=DEFAULT_STORE_DIR,
        help="Path to the cow-db-branch metadata store (default: .cowdb)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output",
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level ArgumentParser for cow-db-branch."""
    parser = argparse.ArgumentParser(
        prog="cow-db-branch",
        description=(
            "Zero-config Copy-on-Write local database branching CLI "
            "(APFS clones on macOS, reflink CoW on Linux, transparent fallback)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # init
    p_init = subparsers.add_parser(
        "init",
        help="Register a local database and create the 'main' branch snapshot.",
    )
    p_init.add_argument(
        "--db",
        required=True,
        type=Path,
        help="Path to the local SQLite, DuckDB, or file-backed database.",
    )
    p_init.add_argument(
        "--force",
        action="store_true",
        help="Overwrite an existing cow-db-branch store if present.",
    )
    _add_common_flags(p_init)

    # branch
    p_branch = subparsers.add_parser(
        "branch",
        help="Create a new Copy-on-Write branch from an existing branch.",
    )
    p_branch.add_argument("name", help="Name of the new branch to create.")
    p_branch.add_argument(
        "--from",
        dest="from_branch",
        default="main",
        help="Source branch to clone from (default: main).",
    )
    _add_common_flags(p_branch)

    # checkout
    p_checkout = subparsers.add_parser(
        "checkout",
        help="Switch the active database file to the specified branch.",
    )
    p_checkout.add_argument("name", help="Branch name to check out.")
    _add_common_flags(p_checkout)

    # rollback
    p_rollback = subparsers.add_parser(
        "rollback",
        help="Roll back the active database file to a branch snapshot.",
    )
    p_rollback.add_argument("name", help="Branch name to roll back to.")
    _add_common_flags(p_rollback)

    # sync
    p_sync = subparsers.add_parser(
        "sync",
        help="Snapshot current active database changes into the active branch.",
    )
    _add_common_flags(p_sync)

    # list
    p_list = subparsers.add_parser(
        "list",
        help="List all branches, lineage, clone strategies, and SHA-256 checksums.",
    )
    _add_common_flags(p_list)

    # diff
    p_diff = subparsers.add_parser(
        "diff",
        help="Compare SQLite table schemas and row counts between two branches.",
    )
    p_diff.add_argument("branch_a", help="First branch name (or '@active').")
    p_diff.add_argument("branch_b", help="Second branch name (or '@active').")
    _add_common_flags(p_diff)

    # subset
    p_subset = subparsers.add_parser(
        "subset",
        help="Create a lightweight subsetted SQLite branch with a row limit per table.",
    )
    p_subset.add_argument("source_branch", help="Source SQLite branch to subset.")
    p_subset.add_argument("new_branch", help="Name of the new subsetted branch.")
    p_subset.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum rows to copy per table (default: 100).",
    )
    _add_common_flags(p_subset)

    return parser


def _emit(payload: dict[str, Any] | str, *, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, indent=2))
    else:
        print(payload)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for cow-db-branch."""
    parser = build_parser()
    args = parser.parse_args(argv)
    store = BranchStore(args.store_dir)

    try:
        if args.command == "init":
            manifest, clone_res = store.init(args.db, force=args.force)
            if args.json_output:
                _emit(
                    {"manifest": manifest.to_dict(), "clone": clone_res.to_dict()},
                    json_output=True,
                )
            else:
                _emit(format_init(manifest, clone_res), json_output=False)

        elif args.command == "branch":
            record, clone_res = store.create_branch(
                args.name, from_branch=args.from_branch
            )
            if args.json_output:
                _emit(
                    {"branch": record.to_dict(), "clone": clone_res.to_dict()},
                    json_output=True,
                )
            else:
                _emit(format_branch(record, clone_res), json_output=False)

        elif args.command == "checkout":
            manifest, record, clone_res = store.checkout(args.name)
            if args.json_output:
                _emit(
                    {
                        "active_branch": manifest.active_branch,
                        "db_path": manifest.db_path,
                        "branch": record.to_dict(),
                        "clone": clone_res.to_dict(),
                    },
                    json_output=True,
                )
            else:
                _emit(
                    format_checkout(record, clone_res, manifest.db_path),
                    json_output=False,
                )

        elif args.command == "rollback":
            manifest, record, clone_res = store.rollback(args.name)
            if args.json_output:
                _emit(
                    {
                        "active_branch": manifest.active_branch,
                        "db_path": manifest.db_path,
                        "branch": record.to_dict(),
                        "clone": clone_res.to_dict(),
                    },
                    json_output=True,
                )
            else:
                _emit(
                    format_rollback(record, clone_res, manifest.db_path),
                    json_output=False,
                )

        elif args.command == "sync":
            record, clone_res = store.sync()
            if args.json_output:
                _emit(
                    {"branch": record.to_dict(), "clone": clone_res.to_dict()},
                    json_output=True,
                )
            else:
                _emit(format_sync(record, clone_res), json_output=False)

        elif args.command == "list":
            manifest = store.list_branches()
            if args.json_output:
                _emit(manifest.to_dict(), json_output=True)
            else:
                _emit(format_list(manifest), json_output=False)

        elif args.command == "diff":
            report = store.diff(args.branch_a, args.branch_b)
            if args.json_output:
                _emit(report.to_dict(), json_output=True)
            else:
                _emit(format_diff(report), json_output=False)

        elif args.command == "subset":
            record, report = store.subset(
                args.source_branch, args.new_branch, limit=args.limit
            )
            if args.json_output:
                _emit(
                    {"branch": record.to_dict(), "subset": report.to_dict()},
                    json_output=True,
                )
            else:
                _emit(format_subset(report, record), json_output=False)

        else:
            parser.error(f"Unknown command: {args.command}")

    except (BranchStoreError, ValueError, FileNotFoundError) as exc:
        if getattr(args, "json_output", False):
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
