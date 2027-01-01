"""Tests for channel resolution (forward_origin, t.me/c links, IDs) and admin privilege checks."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from pyrogram.enums import ChatMemberStatus, ChatType, MessageOriginType

from bot.handlers.common import extract_channel_ref_detailed, verify_bot_channel_admin


async def test_extract_channel_from_forward_origin_channel() -> None:
    msg = SimpleNamespace(
        forward_origin=SimpleNamespace(
            type=MessageOriginType.CHANNEL,
            chat=SimpleNamespace(id=-1001234567890, title="Main Anime", username="main_anime"),
        ),
        text=None,
        caption=None,
    )
    client = MagicMock()
    cid, title, username, err = await extract_channel_ref_detailed(client, msg)
    assert cid == -1001234567890
    assert title == "Main Anime"
    assert username == "main_anime"
    assert err == ""


async def test_extract_channel_from_forward_origin_hidden_user_explains_why() -> None:
    msg = SimpleNamespace(
        forward_origin=SimpleNamespace(type=MessageOriginType.HIDDEN_USER),
        text=None,
        caption=None,
    )
    client = MagicMock()
    cid, _, _, err = await extract_channel_ref_detailed(client, msg)
    assert cid is None
    assert "user or hidden sender" in err.lower()


async def test_extract_channel_from_private_tme_c_link() -> None:
    msg = SimpleNamespace(
        forward_origin=None,
        text="https://t.me/c/2345678901/15",
        caption=None,
    )
    client = MagicMock()
    client.get_chat = AsyncMock(
        return_value=SimpleNamespace(id=-1002345678901, title="Private Storage", username=None)
    )
    cid, title, username, err = await extract_channel_ref_detailed(client, msg)
    assert cid == -1002345678901
    assert title == "Private Storage"
    assert username is None
    assert err == ""
    client.get_chat.assert_awaited_once_with(-1002345678901)


async def test_extract_channel_peer_id_invalid_gives_helpful_hint() -> None:
    msg = SimpleNamespace(
        forward_origin=None,
        text="-1009998887776",
        caption=None,
    )
    client = MagicMock()
    client.get_chat = AsyncMock(side_effect=ValueError("Peer id invalid: -1009998887776"))
    cid, _, _, err = await extract_channel_ref_detailed(client, msg)
    assert cid is None
    assert "FORWARD" in err


async def test_verify_bot_channel_admin_allows_supergroup_and_none_privileges() -> None:
    client = MagicMock()
    client.get_me = AsyncMock(return_value=SimpleNamespace(id=999))

    # Supergroup where can_post_messages defaults to False must still pass!
    client.get_chat = AsyncMock(return_value=SimpleNamespace(id=-100111, type=ChatType.SUPERGROUP))
    client.get_chat_member = AsyncMock(
        return_value=SimpleNamespace(
            status=ChatMemberStatus.ADMINISTRATOR,
            privileges=SimpleNamespace(can_post_messages=False, can_edit_messages=False),
        )
    )
    ok, _ = await verify_bot_channel_admin(client, -100111, require_post=True, require_edit=True)
    assert ok is True

    # Broadcast channel with can_post_messages=None (unset) should pass; False should fail.
    client.get_chat = AsyncMock(return_value=SimpleNamespace(id=-100222, type=ChatType.CHANNEL))
    client.get_chat_member = AsyncMock(
        return_value=SimpleNamespace(
            status=ChatMemberStatus.ADMINISTRATOR,
            privileges=SimpleNamespace(can_post_messages=None, can_edit_messages=True),
        )
    )
    ok_none, _ = await verify_bot_channel_admin(client, -100222, require_post=True, require_edit=True)
    assert ok_none is True

    client.get_chat_member = AsyncMock(
        return_value=SimpleNamespace(
            status=ChatMemberStatus.ADMINISTRATOR,
            privileges=SimpleNamespace(can_post_messages=False, can_edit_messages=True),
        )
    )
    ok_false, reason = await verify_bot_channel_admin(client, -100222, require_post=True, require_edit=True)
    assert ok_false is False
    assert "Post Messages" in reason
