"""Server-side owner and admin RBAC permission checks."""

from __future__ import annotations

from typing import Optional

from bot.database.models import Permission
from bot.database.repositories import Repositories


def is_owner(user_id: Optional[int], owner_id: int) -> bool:
    return user_id is not None and int(user_id) == int(owner_id)


async def is_admin(
    user_id: Optional[int],
    owner_id: int,
    repos: Repositories,
) -> bool:
    if user_id is None:
        return False
    if is_owner(user_id, owner_id):
        return True
    admin_doc = await repos.admins.get(int(user_id))
    return bool(admin_doc and admin_doc.get("enabled", True))


async def has_permission(
    user_id: Optional[int],
    owner_id: int,
    repos: Repositories,
    permission: str | Permission,
) -> bool:
    if user_id is None:
        return False
    if is_owner(user_id, owner_id):
        return True
    admin_doc = await repos.admins.get(int(user_id))
    if not admin_doc or not admin_doc.get("enabled", True):
        return False
    perm_name = permission.value if isinstance(permission, Permission) else str(permission)
    perms = set(admin_doc.get("permissions") or [])
    return perm_name in perms or "ALL" in perms


async def get_user_permissions(
    user_id: Optional[int],
    owner_id: int,
    repos: Repositories,
) -> set[str]:
    if user_id is None:
        return set()
    if is_owner(user_id, owner_id):
        return {p.value for p in Permission}
    admin_doc = await repos.admins.get(int(user_id))
    if not admin_doc or not admin_doc.get("enabled", True):
        return set()
    return set(admin_doc.get("permissions") or [])
