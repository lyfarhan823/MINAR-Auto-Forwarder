"""Temporary job workspace management, safe filenames, and cleanup utilities."""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path
from typing import Iterable

logger = logging.getLogger(__name__)

_SAFE_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def sanitize_filename(filename: str, default: str = "video.mkv") -> str:
    """Strip path traversal, control chars, and invalid characters from filenames."""
    raw = (filename or "").strip()
    if not raw:
        return default
    # Only keep basename to prevent directory traversal.
    base = raw.replace("\\", "/").split("/")[-1]
    cleaned = _SAFE_NAME_RE.sub("_", base).strip(" .")
    if not cleaned:
        return default
    # Respect typical 255-byte filesystem filename limits.
    if len(cleaned.encode("utf-8")) > 200:
        stem, dot, ext = cleaned.rpartition(".")
        if dot and len(ext) <= 10:
            cleaned = stem[:160].rstrip(" .") + "." + ext
        else:
            cleaned = cleaned[:180].rstrip(" .")
    return cleaned


def ensure_job_dir(base_dir: Path, job_id: str) -> Path:
    """Create and return an isolated temporary working directory for a job."""
    if not _JOB_ID_RE.match(job_id):
        raise ValueError(f"Unsafe job_id: {job_id!r}")
    base_resolved = base_dir.resolve()
    jobs_root = base_resolved / "jobs"
    jobs_root.mkdir(parents=True, exist_ok=True)
    target = (jobs_root / job_id).resolve()
    if not str(target).startswith(str(jobs_root)):
        raise ValueError(f"Job directory escapes base path: {target}")
    target.mkdir(parents=True, exist_ok=True)
    return target


def cleanup_path(path: Path | None) -> bool:
    """Safely remove a file or directory if it exists."""
    if path is None:
        return False
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
            return True
        if path.exists() or path.is_symlink():
            path.unlink(missing_ok=True)
            return True
    except Exception:
        logger.warning("Failed to clean up path: %s", path, exc_info=True)
    return False


def cleanup_job_dir(base_dir: Path, job_id: str) -> bool:
    if not _JOB_ID_RE.match(job_id):
        return False
    target = base_dir.resolve() / "jobs" / job_id
    return cleanup_path(target)


def cleanup_stale_job_dirs(base_dir: Path, active_job_ids: Iterable[str]) -> int:
    """Remove leftover temporary job directories that do not belong to active jobs."""
    jobs_root = base_dir.resolve() / "jobs"
    if not jobs_root.exists():
        jobs_root.mkdir(parents=True, exist_ok=True)
        return 0
    active = set(active_job_ids)
    removed = 0
    for child in list(jobs_root.iterdir()):
        if child.name in active:
            continue
        if cleanup_path(child):
            removed += 1
            logger.info("Removed stale temp entry: %s", child.name)
    return removed


def get_free_disk_bytes(path: Path) -> int:
    path.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(path)
    return usage.free
