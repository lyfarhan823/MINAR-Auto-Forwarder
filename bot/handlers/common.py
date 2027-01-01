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


async def extract_channel_ref(client: Client, message: Message) -> tuple[Optional[int], str, Optional[str]]:
    """Extract (channel_id, title, username) from a forwarded channel message or ID/username text."""
    # Check forwarded message metadata (supports Pyrogram 2.x / Kurigram / Pyrofork).
    fwd_chat = getattr(message, "forward_from_chat", None)
    if fwd_chat is not None:
        return int(fwd_chat.id), (fwd_chat.title or str(fwd_chat.id)), getattr(fwd_chat, "username", None)

    fwd_origin = getattr(message, "forward_origin", None)
    if fwd_origin is not None:
        origin_chat = getattr(fwd_origin, "chat", None)
        if origin_chat is not None:
            return int(origin_chat.id), (origin_chat.title or str(origin_chat.id)), getattr(origin_chat, "username", None)

    raw = (message.text or "").strip()
    if not raw:
        return None, "", None

    token = raw.split()[0]
    target: Any = token
    if token.lstrip("-").isdigit():
        target = int(token)
    elif token.startswith("https://t.me/"):
        slug = token.split("https://t.me/", 1)[1].split("?", 1)[0].strip("/")
        if slug.startswith("+") or slug.startswith("joinchat/"):
            return None, "", None
        target = f"@{slug}"

    try:
        chat = await client.get_chat(target)
        return int(chat.id), (chat.title or str(chat.id)), getattr(chat, "username", None)
    except RPCError as exc:
        logger.warning("Could not resolve channel %r: %s", target, exc)
        return None, "", None


async def verify_bot_channel_admin(
    client: Client,
    channel_id: int,
    *,
    require_post: bool = True,
    require_edit: bool = True,
) -> tuple[bool, str]:
    """Verify the bot is an admin in the channel with required permissions."""
    try:
        me = await client.get_me()
        member = await client.get_chat_member(int(channel_id), me.id)
    except RPCError as exc:
        return False, f"Cannot access channel ({exc}). Add the bot as an admin first."

    status = getattr(member, "status", None)
    if status not in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
        return False, "Bot is not an administrator in that channel."

    privileges = getattr(member, "privileges", None)
    if privileges is not None and status != ChatMemberStatus.OWNER:
        if require_post and not getattr(privileges, "can_post_messages", True):
            return False, "Bot lacks 'Post Messages' permission in that channel."
        if require_edit and not getattr(privileges, "can_edit_messages", True):
            return False, "Bot lacks 'Edit Messages' permission in that channel."

    return True, "Permissions verified."
