"""Data models for cow-db-branch."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class CloneStrategy(str, Enum):
    """Strategy used to clone a database file."""

    APFS_CLONE = "apfs_clone"
    REFLINK = "reflink"
    COPY_FALLBACK = "copy_fallback"


@dataclass(frozen=True)
class CloneResult:
    """Outcome of a single file clone operation."""

    source: str
    destination: str
    strategy: CloneStrategy
    size_bytes: int
    sha256: str
    duration_ms: float
    fallback_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["strategy"] = self.strategy.value
        return data


@dataclass
class BranchRecord:
    """Metadata for a single database branch stored in manifest.json."""

    name: str
    snapshot_file: str
    parent: str | None
    created_at: str
    sha256: str
    size_bytes: int
    clone_strategy: str
    duration_ms: float
    is_subset: bool = False
    subset_limit: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BranchRecord:
        return cls(
            name=data["name"],
            snapshot_file=data["snapshot_file"],
            parent=data.get("parent"),
            created_at=data["created_at"],
            sha256=data["sha256"],
            size_bytes=int(data["size_bytes"]),
            clone_strategy=data["clone_strategy"],
            duration_ms=float(data.get("duration_ms", 0.0)),
            is_subset=bool(data.get("is_subset", False)),
            subset_limit=data.get("subset_limit"),
        )


@dataclass
class Manifest:
    """Top-level manifest persisted at <store_dir>/manifest.json."""

    version: int
    db_path: str
    store_dir: str
    active_branch: str
    created_at: str
    branches: dict[str, BranchRecord] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "db_path": self.db_path,
            "store_dir": self.store_dir,
            "active_branch": self.active_branch,
            "created_at": self.created_at,
            "branches": {
                name: record.to_dict() for name, record in self.branches.items()
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Manifest:
        branches = {
            name: BranchRecord.from_dict(record)
            for name, record in data.get("branches", {}).items()
        }
        return cls(
            version=int(data.get("version", 1)),
            db_path=data["db_path"],
            store_dir=data["store_dir"],
            active_branch=data["active_branch"],
            created_at=data["created_at"],
            branches=branches,
        )


@dataclass(frozen=True)
class TableDiff:
    """Schema and row-count comparison for a single SQLite table."""

    table: str
    status: str  # "added" | "removed" | "modified" | "unchanged"
    schema_changed: bool
    rows_a: int | None
    rows_b: int | None
    row_delta: int | None
    sql_a: str | None = None
    sql_b: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DiffReport:
    """Full SQLite diff report between two branches."""

    branch_a: str
    branch_b: str
    path_a: str
    path_b: str
    tables: list[TableDiff]

    @property
    def has_changes(self) -> bool:
        return any(t.status != "unchanged" for t in self.tables)

    def to_dict(self) -> dict[str, Any]:
        return {
            "branch_a": self.branch_a,
            "branch_b": self.branch_b,
            "path_a": self.path_a,
            "path_b": self.path_b,
            "has_changes": self.has_changes,
            "tables": [t.to_dict() for t in self.tables],
        }


@dataclass(frozen=True)
class SubsetReport:
    """Summary of a SQLite subset operation."""

    source_branch: str
    new_branch: str
    limit: int
    tables_processed: int
    total_source_rows: int
    total_subset_rows: int
    per_table_counts: dict[str, tuple[int, int]]
    duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_branch": self.source_branch,
            "new_branch": self.new_branch,
            "limit": self.limit,
            "tables_processed": self.tables_processed,
            "total_source_rows": self.total_source_rows,
            "total_subset_rows": self.total_subset_rows,
            "per_table_counts": {
                k: {"source_rows": v[0], "subset_rows": v[1]}
                for k, v in self.per_table_counts.items()
            },
            "duration_ms": self.duration_ms,
        }
