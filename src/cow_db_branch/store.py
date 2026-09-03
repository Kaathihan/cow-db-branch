"""Branch store and manifest management for cow-db-branch."""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from cow_db_branch.cow import cleanup_sqlite_sidecars, clone_file, sha256_file
from cow_db_branch.models import (
    BranchRecord,
    CloneResult,
    DiffReport,
    Manifest,
    SubsetReport,
)
from cow_db_branch.report import diff_sqlite_branches
from cow_db_branch.subset import subset_sqlite_db

MANIFEST_FILENAME = "manifest.json"
BRANCHES_DIRNAME = "branches"
DEFAULT_STORE_DIR = Path(".cowdb")
_BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


class BranchStoreError(Exception):
    """Domain error raised by BranchStore operations."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def validate_branch_name(name: str) -> str:
    """Validate a branch name against safe filesystem and CLI rules."""
    if not name or name in {".", "..", "@active"}:
        raise BranchStoreError(f"Invalid branch name: {name!r}")
    if not _BRANCH_NAME_RE.match(name):
        raise BranchStoreError(
            f"Invalid branch name {name!r}: must start with alphanumeric and "
            "contain only letters, digits, '.', '_', or '-'."
        )
    return name


class BranchStore:
    """Manages Copy-on-Write database branches and .cowdb/manifest.json."""

    def __init__(self, store_dir: Path | str = DEFAULT_STORE_DIR) -> None:
        self.store_dir = Path(store_dir).resolve()
        self.manifest_path = self.store_dir / MANIFEST_FILENAME
        self.branches_dir = self.store_dir / BRANCHES_DIRNAME

    def _save_manifest(self, manifest: Manifest) -> None:
        self.store_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = self.store_dir / f".{MANIFEST_FILENAME}.tmp"
        payload = json.dumps(manifest.to_dict(), indent=2) + "\n"
        tmp_path.write_text(payload, encoding="utf-8")
        os.replace(tmp_path, self.manifest_path)

    def load_manifest(self) -> Manifest:
        """Load manifest.json or raise BranchStoreError if not initialized."""
        if not self.manifest_path.is_file():
            raise BranchStoreError(
                f"No cow-db-branch store found at {self.store_dir}. "
                "Run 'cow-db-branch init --db <path>' first."
            )
        try:
            data = json.loads(self.manifest_path.read_text(encoding="utf-8"))
            return Manifest.from_dict(data)
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            raise BranchStoreError(
                f"Corrupted manifest at {self.manifest_path}: {exc}"
            ) from exc

    def _snapshot_path(self, branch_name: str, db_path: Path) -> Path:
        suffix = db_path.suffix or ".db"
        return self.branches_dir / f"{branch_name}{suffix}"

    def init(
        self,
        db_path: Path | str,
        *,
        force: bool = False,
        force_fallback: bool = False,
    ) -> tuple[Manifest, CloneResult]:
        """Register a local database and create the initial 'main' branch."""
        resolved_db = Path(db_path).resolve()
        if not resolved_db.is_file():
            raise BranchStoreError(f"Database file not found: {resolved_db}")

        if self.manifest_path.exists() and not force:
            raise BranchStoreError(
                f"Store already initialized at {self.store_dir}. "
                "Use --force to re-initialize."
            )

        self.branches_dir.mkdir(parents=True, exist_ok=True)
        main_snap = self._snapshot_path("main", resolved_db)
        clone_res = clone_file(resolved_db, main_snap, force_fallback=force_fallback)

        now = _utc_now_iso()
        main_record = BranchRecord(
            name="main",
            snapshot_file=str(main_snap),
            parent=None,
            created_at=now,
            sha256=clone_res.sha256,
            size_bytes=clone_res.size_bytes,
            clone_strategy=clone_res.strategy.value,
            duration_ms=clone_res.duration_ms,
        )
        manifest = Manifest(
            version=1,
            db_path=str(resolved_db),
            store_dir=str(self.store_dir),
            active_branch="main",
            created_at=now,
            branches={"main": main_record},
        )
        self._save_manifest(manifest)
        return manifest, clone_res

    def create_branch(
        self,
        name: str,
        *,
        from_branch: str = "main",
        force_fallback: bool = False,
    ) -> tuple[BranchRecord, CloneResult]:
        """Clone a new branch from an existing branch."""
        validate_branch_name(name)
        manifest = self.load_manifest()

        if name in manifest.branches:
            raise BranchStoreError(f"Branch '{name}' already exists.")
        if from_branch not in manifest.branches:
            raise BranchStoreError(
                f"Source branch '{from_branch}' does not exist."
            )

        src_record = manifest.branches[from_branch]
        src_snap = Path(src_record.snapshot_file)
        if not src_snap.is_file():
            raise BranchStoreError(
                f"Snapshot missing for branch '{from_branch}': {src_snap}"
            )

        dst_snap = self._snapshot_path(name, Path(manifest.db_path))
        clone_res = clone_file(src_snap, dst_snap, force_fallback=force_fallback)

        record = BranchRecord(
            name=name,
            snapshot_file=str(dst_snap),
            parent=from_branch,
            created_at=_utc_now_iso(),
            sha256=clone_res.sha256,
            size_bytes=clone_res.size_bytes,
            clone_strategy=clone_res.strategy.value,
            duration_ms=clone_res.duration_ms,
        )
        manifest.branches[name] = record
        self._save_manifest(manifest)
        return record, clone_res

    def _restore_snapshot_to_active(
        self,
        name: str,
        *,
        force_fallback: bool = False,
    ) -> tuple[Manifest, BranchRecord, CloneResult]:
        manifest = self.load_manifest()
        if name not in manifest.branches:
            raise BranchStoreError(f"Branch '{name}' does not exist.")

        record = manifest.branches[name]
        snap_path = Path(record.snapshot_file)
        if not snap_path.is_file():
            raise BranchStoreError(
                f"Snapshot missing for branch '{name}': {snap_path}"
            )

        db_path = Path(manifest.db_path)
        cleanup_sqlite_sidecars(db_path)
        clone_res = clone_file(snap_path, db_path, force_fallback=force_fallback)

        manifest.active_branch = name
        self._save_manifest(manifest)
        return manifest, record, clone_res

    def checkout(
        self,
        name: str,
        *,
        force_fallback: bool = False,
    ) -> tuple[Manifest, BranchRecord, CloneResult]:
        """Switch the active database file to the specified branch snapshot."""
        return self._restore_snapshot_to_active(name, force_fallback=force_fallback)

    def rollback(
        self,
        name: str,
        *,
        force_fallback: bool = False,
    ) -> tuple[Manifest, BranchRecord, CloneResult]:
        """Roll back the active database file to the specified branch snapshot."""
        return self._restore_snapshot_to_active(name, force_fallback=force_fallback)

    def sync(self, *, force_fallback: bool = False) -> tuple[BranchRecord, CloneResult]:
        """Snapshot the current active database file into the active branch."""
        manifest = self.load_manifest()
        active = manifest.active_branch
        if active not in manifest.branches:
            raise BranchStoreError(f"Active branch '{active}' not found in manifest.")

        db_path = Path(manifest.db_path)
        if not db_path.is_file():
            raise BranchStoreError(f"Active database file not found: {db_path}")

        snap_path = Path(manifest.branches[active].snapshot_file)
        clone_res = clone_file(db_path, snap_path, force_fallback=force_fallback)

        existing = manifest.branches[active]
        updated = BranchRecord(
            name=existing.name,
            snapshot_file=existing.snapshot_file,
            parent=existing.parent,
            created_at=existing.created_at,
            sha256=clone_res.sha256,
            size_bytes=clone_res.size_bytes,
            clone_strategy=clone_res.strategy.value,
            duration_ms=clone_res.duration_ms,
            is_subset=existing.is_subset,
            subset_limit=existing.subset_limit,
        )
        manifest.branches[active] = updated
        self._save_manifest(manifest)
        return updated, clone_res

    def list_branches(self) -> Manifest:
        """Return the loaded manifest with all branches."""
        return self.load_manifest()

    def resolve_branch_path(self, branch_ref: str, manifest: Manifest | None = None) -> Path:
        """Resolve a branch name (or '@active') to its file path."""
        mf = manifest or self.load_manifest()
        if branch_ref == "@active":
            db_path = Path(mf.db_path)
            if not db_path.is_file():
                raise BranchStoreError(f"Active database file not found: {db_path}")
            return db_path

        if branch_ref not in mf.branches:
            raise BranchStoreError(f"Branch '{branch_ref}' does not exist.")
        snap = Path(mf.branches[branch_ref].snapshot_file)
        if not snap.is_file():
            raise BranchStoreError(f"Snapshot missing for branch '{branch_ref}': {snap}")
        return snap

    def diff(self, branch_a: str, branch_b: str) -> DiffReport:
        """Compare SQLite table schemas and row counts between two branches."""
        manifest = self.load_manifest()
        path_a = self.resolve_branch_path(branch_a, manifest)
        path_b = self.resolve_branch_path(branch_b, manifest)
        return diff_sqlite_branches(path_a, path_b, branch_a, branch_b)

    def subset(
        self,
        source_branch: str,
        new_branch: str,
        *,
        limit: int = 100,
    ) -> tuple[BranchRecord, SubsetReport]:
        """Create a lightweight subsetted SQLite branch from an existing branch."""
        validate_branch_name(new_branch)
        manifest = self.load_manifest()

        if new_branch in manifest.branches:
            raise BranchStoreError(f"Branch '{new_branch}' already exists.")
        if source_branch not in manifest.branches:
            raise BranchStoreError(f"Source branch '{source_branch}' does not exist.")

        src_snap = Path(manifest.branches[source_branch].snapshot_file)
        if not src_snap.is_file():
            raise BranchStoreError(
                f"Snapshot missing for branch '{source_branch}': {src_snap}"
            )

        dst_snap = self._snapshot_path(new_branch, Path(manifest.db_path))
        report = subset_sqlite_db(
            src_snap,
            dst_snap,
            limit=limit,
            source_branch=source_branch,
            new_branch=new_branch,
        )

        record = BranchRecord(
            name=new_branch,
            snapshot_file=str(dst_snap),
            parent=source_branch,
            created_at=_utc_now_iso(),
            sha256=sha256_file(dst_snap),
            size_bytes=dst_snap.stat().st_size,
            clone_strategy="sqlite_subset",
            duration_ms=report.duration_ms,
            is_subset=True,
            subset_limit=limit,
        )
        manifest.branches[new_branch] = record
        self._save_manifest(manifest)
        return record, report
