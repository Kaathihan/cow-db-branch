# cow-db-branch

Zero-Config Copy-on-Write (CoW) Local Database Branching CLI for SQLite, DuckDB, and file-backed databases.

`cow-db-branch` brings Git-like `branch`, `checkout`, `diff`, `rollback`, and `subset` workflows to local database files with **zero runtime dependencies** (Python 3.11+ standard library only) and millisecond-scale filesystem clones.

## Features

- **Native Copy-on-Write Cloning**:
  - **macOS (APFS)**: Uses `cp -c` (`clonefile`) for instant, zero-extra-disk-block clones.
  - **Linux (Btrfs / XFS / overlayfs)**: Probes `cp --reflink=always` for true CoW reflinks.
  - **Transparent Fallback**: Automatically falls back to `shutil.copy2` when the underlying filesystem does not support CoW, and **explicitly reports** the exact strategy used (`apfs_clone`, `reflink`, or `copy_fallback`).
- **Lineage & Integrity Tracking**: Stores parent-child branch lineage, timestamps, sizes, clone strategy, and **SHA-256 checksums** in `.cowdb/manifest.json`.
- **SQLite Schema & Row Diffing**: `cow-db-branch diff <branch_a> <branch_b>` compares table schemas and row counts (including `@active` live DB comparison).
- **Lightweight Subsetting**: `cow-db-branch subset <source> <new_branch> --limit 100` creates a compact SQLite branch preserving tables, indexes, views, and triggers while capping rows per table.
- **Instant Rollback & Checkout**: Safely cleans stale SQLite `-wal`/`-shm`/`-journal` sidecars before restoring snapshots.
- **JSON Output**: Every command supports `--json` for scripting and CI pipelines.

## Architecture

```mermaid
flowchart TD
    DB["Local Database File (./app.db)"] -->|init / sync| COW["CoW Engine (cow.py)"]
    COW -->|"macOS: cp -c"| APFS["apfs_clone"]
    COW -->|"Linux: cp --reflink=always"| REFLINK["reflink"]
    COW -->|"Unsupported FS"| FALLBACK["copy_fallback (shutil.copy2)"]

    APFS --> STORE[".cowdb/branches/*.db + manifest.json"]
    REFLINK --> STORE
    FALLBACK --> STORE

    STORE -->|checkout / rollback| DB
    STORE -->|diff| DIFF["SQLite Schema & Row Diff (report.py)"]
    STORE -->|"subset --limit N"| SUB["SQLite Subsetter (subset.py)"]
    SUB --> STORE
```

## Installation

```bash
git clone https://github.com/your-org/cow-db-branch.git
cd cow-db-branch
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Quickstart

```bash
# 1. Initialize store and create 'main' branch snapshot
cow-db-branch init --db ./app.db

# 2. Create a CoW branch in milliseconds
cow-db-branch branch feat-migrations --from main

# 3. Create a lightweight subsetted SQLite branch (max 100 rows per table)
cow-db-branch subset main dev-lite --limit 100

# 4. List branches, lineage, clone strategies, and SHA-256 checksums
cow-db-branch list

# 5. Switch to a branch, or compare schemas & row counts
cow-db-branch checkout feat-migrations
cow-db-branch diff main dev-lite

# 6. Roll back the active database to 'main'
cow-db-branch rollback main
```

## CLI Reference

| Command | Description |
| --- | --- |
| `cow-db-branch init --db <path> [--store-dir .cowdb] [--force]` | Register a local database and snapshot `main` |
| `cow-db-branch branch <name> [--from main]` | Create a new CoW branch from an existing branch |
| `cow-db-branch checkout <name>` | Switch active database file to `<name>` |
| `cow-db-branch rollback <name>` | Restore active database file to `<name>` snapshot |
| `cow-db-branch sync` | Snapshot live active database changes into the active branch |
| `cow-db-branch list` | Display all branches, parent lineage, strategy, size, and SHA-256 |
| `cow-db-branch diff <branch_a> <branch_b>` | Compare SQLite table schemas and row counts (`@active` supported) |
| `cow-db-branch subset <src> <dst> --limit 100` | Create a lightweight subsetted SQLite branch |

All commands accept `--store-dir <dir>` and `--json`.

## Development & Testing

```bash
.venv/bin/pytest -v
```

## License

MIT

## Security

See [SECURITY.md](SECURITY.md) for the threat model, security controls, known limits, and private vulnerability reporting.
