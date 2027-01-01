"""Tests for temp directory cleanup, filename sanitization, and RBAC permissions."""

from __future__ import annotations

from pathlib import Path

from bot.database.models import Permission
from bot.database.repositories import Repositories
from bot.utils.cleanup import cleanup_stale_job_dirs, ensure_job_dir, sanitize_filename
from bot.utils.permissions import has_permission, is_admin, is_owner
from tests.conftest import FakeDatabase


def test_sanitize_filename_prevents_traversal() -> None:
    cleaned = sanitize_filename("../../etc/passwd:bad*name?.mkv")
    assert "/" not in cleaned
    assert ".." not in cleaned
    assert cleaned.endswith(".mkv")


def test_stale_job_dir_cleanup_preserves_active(tmp_path: Path) -> None:
    active_dir = ensure_job_dir(tmp_path, "job_active1")
    stale_dir = ensure_job_dir(tmp_path, "job_stale2")
    (stale_dir / "temp.mkv").write_bytes(b"data")

    removed = cleanup_stale_job_dirs(tmp_path, active_job_ids=["job_active1"])
    assert removed == 1
    assert active_dir.exists()
    assert not stale_dir.exists()


async def test_owner_and_admin_rbac() -> None:
    repos = Repositories(FakeDatabase())
    owner_id = 100
    admin_id = 200
    user_id = 300

    assert is_owner(owner_id, owner_id)
    assert not is_owner(admin_id, owner_id)
    assert await is_admin(owner_id, owner_id, repos)
    assert not await is_admin(user_id, owner_id, repos)

    await repos.admins.add_or_update(
        admin_id,
        added_by=owner_id,
        permissions=[Permission.MANAGE_QUEUE.value],
    )
    assert await has_permission(admin_id, owner_id, repos, Permission.MANAGE_QUEUE)
    assert not await has_permission(admin_id, owner_id, repos, Permission.MANAGE_FORCE_SUB)

    await repos.admins.toggle_enabled(admin_id, False)
    assert not await is_admin(admin_id, owner_id, repos)
