# Security Policy — cow-db-branch

## What needs protecting

`cow-db-branch` creates local Copy-on-Write (APFS `clonefile`, Linux `cp --reflink=always`, or `shutil.copy2` fallback) branches of SQLite, DuckDB, and file-backed databases, and supports `checkout`, `diff`, `rollback`, and `subset`.

- **Assets at risk:** Local database files (`.db`, `.sqlite`, `.duckdb`), WAL/journal consistency, branch metadata store, and subsetted data exports.
- **Threat actors & vectors:** Path traversal in branch names or database paths overwriting unintended files on `checkout`/`rollback`; SQLite WAL/SHM partial-copy corruption; SQL injection in `subset` or `diff` table/column identifiers.

## Security controls

| Control | How it works | Framework mapping |
|---|---|---|
| Branch & path validation (`store.py`, `cow.py`) | Validates branch names and resolves paths safely before cloning or rolling back database files. | OWASP A01 (Path Traversal) |
| Explicit CoW strategy reporting (`cow.py`) | Reports exact clone mechanism (`apfs_clone`, `reflink`, `copy_fallback`) without silently misrepresenting isolation. | OWASP A08, A09 |
| Safe subprocess invocation (no `shell=True`) | Invokes `cp` with argument lists rather than shell interpolation. | OWASP A03 (Command Injection) |
| Zero external runtime dependencies | Python 3.11+ standard library only. | OWASP A06, SLSA |
| CI/CD & supply-chain hardening | SHA-pinned GitHub Actions, `permissions: {}` default-deny, `persist-credentials: false`, CodeQL (`security-extended`), and Dependabot 7-day cooldown. | SLSA, OWASP A05 / A06 |

## Secrets & credentials handling

`cow-db-branch` requires no credentials. If source databases contain PII or secrets, cloned branches inherit that data verbatim unless subsetted/sanitized.

## Known limits

- Cloning an actively written database without quiescing/checkpointing WAL files can produce an inconsistent snapshot.
- Database files and branches are not encrypted at rest by `cow-db-branch`.
- Intended for local development/testing workflows, not multi-tenant production databases.

## Reporting a vulnerability

Please report security vulnerabilities privately via GitHub Security Advisories rather than opening a public issue:

- **Private advisory:** https://github.com/Kaathihan/cow-db-branch/security/advisories/new
