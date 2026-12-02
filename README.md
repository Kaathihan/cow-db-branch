# cow-db-branch

[![CI](https://github.com/Kaathihan/cow-db-branch/actions/workflows/ci.yml/badge.svg)](https://github.com/Kaathihan/cow-db-branch/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Kaathihan/cow-db-branch/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kaathihan/cow-db-branch/actions/workflows/codeql.yml)

Copy-on-Write (CoW) local database branching CLI for SQLite, DuckDB, and file-backed databases. Python 3.11+, zero runtime dependencies.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="cow-db-branch terminal preview" src="assets/hero-dark.svg" width="880">
</picture>

`cow-db-branch` uses APFS `cp -c` (`apfs_clone`) on macOS, `cp --reflink=always` (`reflink`) on Linux Btrfs/XFS/overlayfs, or `shutil.copy2` (`copy_fallback`) when CoW is unavailable, and records the strategy used, branch lineage, and SHA-256 checksums in `.cowdb/manifest.json`. On `checkout` and `rollback`, it cleans stale `-wal`, `-shm`, and `-journal` sidecars before restoring the snapshot.

## How it works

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

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Usage

```bash
cow-db-branch init --db ./app.db
cow-db-branch branch feat-migrations --from main
cow-db-branch subset main dev-lite --limit 100
cow-db-branch list
cow-db-branch checkout feat-migrations
cow-db-branch diff main dev-lite
cow-db-branch rollback main
```

All commands accept `--store-dir <dir>` (default `.cowdb`) and `--json`:

- `init --db <path> [--force]` registers a database and snapshots `main`
- `branch <name> [--from main]` creates a CoW branch
- `checkout <name>` switches the active database to `<name>`
- `rollback <name>` restores the active database to `<name>`
- `sync` snapshots live changes into the active branch
- `list` prints branches, parent lineage, strategy, size, and SHA-256
- `diff <branch_a> <branch_b>` compares SQLite schemas and row counts (`@active` supported)
- `subset <src> <dst> --limit 100` creates a compact SQLite branch preserving schema, indexes, views, and triggers

## Examples

Run [`examples/demo.sh`](examples/demo.sh) (or [`examples/demo.ps1`](examples/demo.ps1) on Windows). See [`examples/sample-session.md`](examples/sample-session.md) for sample output.

## Tests

```bash
.venv/bin/pytest -q
```

13 tests covering CoW cloning, manifest lineage, sidecar cleanup, SQLite diffing, subsetting, and CLI output.

## Security

See [SECURITY.md](SECURITY.md) for the threat model, controls, known limits, and vulnerability reporting.
