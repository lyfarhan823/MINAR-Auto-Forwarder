"""Shared helper functions for editing/sending photo screens and verifying channel rights."""

from __future__ import annotations

import logging
from typing import Any, Optional

from pyrogram import Client
from pyrogram.enums import ChatMemberStatus
from pyrogram.errors import MessageNotModified, RPCError
from pyrogram.types import InlineKeyboardMarkup, InputMediaPhoto, Message

from bot.utils.formatting import strip_button_styles

logger = logging.getLogger(__name__)

_MAX_CAPTION_LEN = 1024


def _is_button_style_error(exc: Exception) -> bool:
    msg = str(exc).upper()
    return any(tok in msg for tok in ("BUTTON_STYLE", "STYLE_INVALID", "STYLE", "BUTTON_TYPE"))


async def send_or_edit_screen(
    client: Client,
    target: Message,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    *,
    image: Optional[str] = None,
    edit: bool = False,
) -> Optional[Message]:
    """Send a new screen or edit an existing message seamlessly (handles photo/text/caption limits)."""
    can_use_photo = bool(image) and len(text) <= _MAX_CAPTION_LEN
    target_has_photo = bool(getattr(target, "photo", None))

    if edit:
        try:
            if can_use_photo and target_has_photo:
                return await target.edit_media(
                    media=InputMediaPhoto(media=image, caption=text),
                    reply_markup=reply_markup,
                )
            if target_has_photo and not image and len(text) <= _MAX_CAPTION_LEN:
                return await target.edit_caption(caption=text, reply_markup=reply_markup)
            if not target_has_photo and not can_use_photo:
                return await target.edit_text(
                    text=text,
                    reply_markup=reply_markup,
                    disable_web_page_preview=True,
                )
            # Switching between text and photo (or caption > 1024 chars) requires replacing the message.
            try:
                await target.delete()
            except RPCError:
                pass
        except MessageNotModified:
            return target
        except RPCError as exc:
            if _is_button_style_error(exc) and reply_markup is not None:
                plain_kb = strip_button_styles(reply_markup)
                try:
                    if not target_has_photo and not can_use_photo:
                        return await target.edit_text(
                            text=text,
                            reply_markup=plain_kb,
                            disable_web_page_preview=True,
                        )
                    if target_has_photo and len(text) <= _MAX_CAPTION_LEN:
                        return await target.edit_caption(caption=text, reply_markup=plain_kb)
                except RPCError:
                    pass
                reply_markup = plain_kb
            logger.debug("edit fallback triggered: %s", exc)
            try:
                await target.delete()
            except RPCError:
                pass

    chat_id = target.chat.id
    if can_use_photo:
        try:
            return await client.send_photo(
                chat_id=chat_id,
                photo=image,
                caption=text,
                reply_markup=reply_markup,
            )
        except RPCError as exc:
            if _is_button_style_error(exc) and reply_markup is not None:
                reply_markup = strip_button_styles(reply_markup)
                try:
                    return await client.send_photo(
                        chat_id=chat_id,
                        photo=image,
                        caption=text,
                        reply_markup=reply_markup,
                    )
                except RPCError:
                    pass
            logger.warning("Photo send failed (%s); falling back to text.", exc)

    try:
        return await client.send_message(
            chat_id=chat_id,
            text=text,
            reply_markup=reply_markup,
            disable_web_page_preview=True,
        )
    except RPCError as exc:
        if _is_button_style_error(exc) and reply_markup is not None:
            return await client.send_message(
                chat_id=chat_id,
                text=text,
                reply_markup=strip_button_styles(reply_markup),
                disable_web_page_preview=True,
            )
        raise


async def extract_channel_ref_detailed(
    client: Client,
    message: Message,
) -> tuple[Optional[int], str, Optional[str], str]:
    """Extract (channel_id, title, username, error_reason) from a forwarded post, link, @username, or ID."""
    import re

    from pyrogram.enums import MessageOriginType

    # 1. Modern Pyrogram/Kurigram `forward_origin` (avoids deprecation warnings & handles groups cleanly).
    fwd_origin = getattr(message, "forward_origin", None)
    if fwd_origin is not None:
        origin_chat = getattr(fwd_origin, "chat", None) or getattr(fwd_origin, "sender_chat", None)
        if origin_chat is not None:
            return (
                int(origin_chat.id),
                (getattr(origin_chat, "title", None) or str(origin_chat.id)),
                getattr(origin_chat, "username", None),
                "",
            )
        origin_type = getattr(fwd_origin, "type", None)
        if origin_type in (MessageOriginType.USER, MessageOriginType.HIDDEN_USER):
            return (
                None,
                "",
                None,
                "That forwarded message came from a user or hidden sender, not a channel. "
                "Forward a post directly from the channel itself, or send the channel ID / link.",
            )
    else:
        # Legacy Pyrogram 2.0 fallback if forward_origin attribute does not exist.
        fwd_chat = getattr(message, "forward_from_chat", None)
        if fwd_chat is not None:
            return (
                int(fwd_chat.id),
                (getattr(fwd_chat, "title", None) or str(fwd_chat.id)),
                getattr(fwd_chat, "username", None),
                "",
            )

    raw = (message.text or message.caption or "").strip()
    if not raw:
        return (
            None,
            "",
            None,
            "No channel ID, username, link, or forwarded channel message found.",
        )

    token = raw.split()[0].strip()
    candidates: list[Any] = []

    # https://t.me/c/1234567890/5 -> -1001234567890
    private_link = re.match(r"^(?:https?://)?t\.me/c/(\d+)(?:/\d+)?", token, re.IGNORECASE)
    if private_link:
        candidates.append(int(f"-100{private_link.group(1)}"))
    else:
        public_link = re.match(r"^(?:https?://)?t\.me/([A-Za-z0-9_]{4,})(?:/\d+)?", token, re.IGNORECASE)
        if public_link:
            slug = public_link.group(1)
            if slug.lower() in ("joinchat", "addlist", "s"):
                return (
                    None,
                    "",
                    None,
                    "Private invite links cannot resolve a channel ID. "
                    "Add the bot as admin in the channel and forward any post from it.",
                )
            candidates.append(f"@{slug}")
        elif token.startswith("+"):
            return (
                None,
                "",
                None,
                "Private invite links cannot resolve a channel ID. "
                "Add the bot as admin in the channel and forward any post from it.",
            )
        elif token.lstrip("-").isdigit():
            num = int(token)
            candidates.append(num)
            if num > 0 and not str(num).startswith("100"):
                candidates.append(int(f"-100{num}"))
        elif token.startswith("@") and len(token) >= 4:
            candidates.append(token)
        elif re.match(r"^[A-Za-z][A-Za-z0-9_]{4,}$", token):
            candidates.append(f"@{token}")
        else:
            return (
                None,
                "",
                None,
                f"Unrecognized channel format: {token}. Send a forwarded channel post, "
                "-100... channel ID, @username, or t.me/c/... post link.",
            )

    last_err = ""
    for target in candidates:
        try:
            chat = await client.get_chat(target)
            if chat is None:
                last_err = f"Channel {target} returned empty."
                continue
            return (
                int(chat.id),
                (getattr(chat, "title", None) or str(chat.id)),
                getattr(chat, "username", None),
                "",
            )
        except Exception as exc:
            last_err = str(exc)
            logger.warning("Could not resolve channel %r: %s", target, exc)

    # Helpful actionable explanation for Telegram/MTProto PEER_ID_INVALID on fresh bot sessions.
    hint = ""
    upper = last_err.upper()
    if any(k in upper for k in ("PEER_ID_INVALID", "PEER ID INVALID", "CHANNEL_INVALID", "CHANNEL_PRIVATE")):
        hint = (
            " (Bot hasn't seen this private channel yet — add the bot as Admin, "
            "then FORWARD any post from that channel right here instead of typing the ID.)"
        )
    elif "USERNAME_NOT_OCCUPIED" in upper or "USERNAME_INVALID" in upper:
        hint = " (Check the channel @username spelling.)"
    return None, "", None, f"Could not access channel: {last_err}{hint}"


async def extract_channel_ref(client: Client, message: Message) -> tuple[Optional[int], str, Optional[str]]:
    """Backwards-compatible 3-tuple wrapper around extract_channel_ref_detailed."""
    cid, title, username, _ = await extract_channel_ref_detailed(client, message)
    return cid, title, username


async def verify_bot_channel_admin(
    client: Client,
    channel_id: int,
    *,
    require_post: bool = True,
    require_edit: bool = True,
) -> tuple[bool, str]:
    """Verify the bot is an admin in the channel/group with required permissions."""
    from pyrogram.enums import ChatType

    try:
        me = await client.get_me()
        chat = await client.get_chat(int(channel_id))
        member = await client.get_chat_member(int(channel_id), me.id)
    except Exception as exc:
        err = str(exc)
        upper = err.upper()
        extra = ""
        if any(k in upper for k in ("PEER_ID_INVALID", "PEER ID INVALID", "CHANNEL_PRIVATE", "CHANNEL_INVALID")):
            extra = " Make sure the bot is added as Administrator in that channel, then forward a message from it."
        return False, f"Cannot access channel ({err}).{extra}"

    status = getattr(member, "status", None)
    if status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
        return (
            False,
            f"Bot is not an administrator in that channel (current status: {status}). "
            "Add the bot as Admin and try again.",
        )

    chat_type = getattr(chat, "type", None) if chat is not None else None
    is_broadcast_channel = chat_type == ChatType.CHANNEL or chat_type is None

    privileges = getattr(member, "privileges", None)
    if is_broadcast_channel and privileges is not None and status != ChatMemberStatus.OWNER:
        # Use explicit `is False` check because unset/None differs from denied across Telegram types.
        if require_post and getattr(privileges, "can_post_messages", None) is False:
            return False, "Bot lacks 'Post Messages' permission in that channel."
        if require_edit and getattr(privileges, "can_edit_messages", None) is False:
            return False, "Bot lacks 'Edit Messages' permission in that channel."

    return True, "Permissions verified."
