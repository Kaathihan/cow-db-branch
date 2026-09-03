"""Copy-on-Write file cloning engine with transparent fallback."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

from cow_db_branch.models import CloneResult, CloneStrategy

_CHUNK_SIZE = 1024 * 1024  # 1 MiB


def sha256_file(path: Path) -> str:
    """Compute the SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def cleanup_sqlite_sidecars(db_path: Path) -> list[Path]:
    """Remove stale SQLite WAL/SHM/journal sidecars next to db_path."""
    removed: list[Path] = []
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(f"{db_path}{suffix}")
        if sidecar.exists():
            sidecar.unlink()
            removed.append(sidecar)
    return removed


def _run_cp(args: list[str]) -> tuple[bool, str | None]:
    """Run a `cp` command and return (success, error_message)."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return False, str(exc)

    if proc.returncode == 0:
        return True, None
    err = (proc.stderr or proc.stdout or f"cp exited with code {proc.returncode}").strip()
    return False, err


def clone_file(
    src: Path,
    dst: Path,
    *,
    force_fallback: bool = False,
) -> CloneResult:
    """Clone `src` to `dst` using native Copy-on-Write when available.

    - macOS: `cp -c` (APFS clonefile)
    - Linux: `cp --reflink=always` probe for true CoW, falling back to
      `shutil.copy2` (equivalent to `cp --reflink=auto` fallback) when the
      underlying filesystem does not support reflinks.
    - Other OS or unsupported FS: transparent `shutil.copy2` fallback.
    """
    src = Path(src)
    dst = Path(dst)

    if not src.is_file():
        raise FileNotFoundError(f"Source database file not found: {src}")

    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()

    start = time.perf_counter()
    strategy = CloneStrategy.COPY_FALLBACK
    fallback_reason: str | None = None

    if force_fallback:
        fallback_reason = "forced fallback"
        shutil.copy2(src, dst)
    elif sys.platform == "darwin":
        ok, err = _run_cp(["cp", "-c", str(src), str(dst)])
        if ok:
            strategy = CloneStrategy.APFS_CLONE
        else:
            if dst.exists():
                dst.unlink()
            fallback_reason = f"APFS clone unavailable ({err})"
            shutil.copy2(src, dst)
    elif sys.platform.startswith("linux"):
        # Probe with --reflink=always so we can accurately report whether
        # CoW reflink was actually used vs transparent copy fallback.
        ok, err = _run_cp(["cp", "--reflink=always", str(src), str(dst)])
        if ok:
            strategy = CloneStrategy.REFLINK
        else:
            if dst.exists():
                dst.unlink()
            fallback_reason = f"reflink unavailable ({err})"
            shutil.copy2(src, dst)
    else:
        fallback_reason = f"CoW not natively supported on platform {sys.platform}"
        shutil.copy2(src, dst)

    duration_ms = round((time.perf_counter() - start) * 1000.0, 3)
    size_bytes = dst.stat().st_size
    checksum = sha256_file(dst)

    return CloneResult(
        source=str(src),
        destination=str(dst),
        strategy=strategy,
        size_bytes=size_bytes,
        sha256=checksum,
        duration_ms=duration_ms,
        fallback_reason=fallback_reason,
    )
