"""Force-subscription membership verification and join-gate sender."""

from __future__ import annotations

import logging
from typing import Any

from pyrogram import Client
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import RPCError, UserNotParticipant

from bot.database.repositories import Repositories
from bot.templates.file_store import build_force_sub_keyboard, render_force_sub_message

logger = logging.getLogger(__name__)

_SUBSCRIBED_STATUSES = {
    ChatMemberStatus.OWNER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.RESTRICTED,
}


async def get_missing_channels(
    client: Client,
    repos: Repositories,
    user_id: int,
    *,
    owner_id: int,
) -> list[dict[str, Any]]:
    """Return enabled force-subscribe channels the user has not joined yet."""
    if int(user_id) == int(owner_id):
        return []
    settings = await repos.settings.get_all()
    if not settings.get("force_sub_enabled", True):
        return []

    channels = await repos.force_sub.list_all(enabled_only=True)
    if not channels:
        return []

    missing: list[dict[str, Any]] = []
    for ch in channels:
        cid = int(ch["channel_id"])
        try:
            member = await client.get_chat_member(cid, int(user_id))
            status = getattr(member, "status", None)
            if status not in _SUBSCRIBED_STATUSES:
                missing.append(ch)
        except UserNotParticipant:
            missing.append(ch)
        except RPCError as exc:
            logger.warning(
                "Force-sub check failed for user %s in channel %s: %s",
                user_id,
                cid,
                exc,
            )
            missing.append(ch)
    return missing


async def send_force_sub_gate(
    client: Client,
    repos: Repositories,
    *,
    chat_id: int,
    user_name: str,
    missing_channels: list[dict[str, Any]],
    token: str,
    kind: str = "file",
) -> None:
    caption = render_force_sub_message(user_name)
    markup = build_force_sub_keyboard(missing_channels, token, kind=kind)
    image = await repos.images.get_media("force_sub_image")
    if image:
        await client.send_photo(
            chat_id=chat_id,
            photo=image,
            caption=caption,
            reply_markup=markup,
        )
    else:
        await client.send_message(
            chat_id=chat_id,
            text=caption,
            reply_markup=markup,
            disable_web_page_preview=True,
        )
