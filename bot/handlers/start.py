"""/start command handler with welcome screen and secure deep-link delivery."""

from __future__ import annotations

import logging

from pyrogram import Client, filters
from pyrogram.types import Message

from bot.context import AppContext
from bot.handlers.common import send_or_edit_screen
from bot.services.force_sub_service import get_missing_channels, send_force_sub_gate
from bot.templates.start import build_start_keyboard, render_start_caption
from bot.utils.permissions import is_admin

logger = logging.getLogger(__name__)


async def send_welcome_screen(ctx: AppContext, message: Message, *, edit: bool = False, user_override=None) -> None:
    user = user_override or message.from_user
    user_id = user.id if user else message.chat.id
    user_name = (user.first_name if user else "Friend") or "Friend"

    settings = await ctx.repos.settings.get_all()
    image = await ctx.repos.images.get_media("start_image")
    admin_flag = await is_admin(user_id, ctx.config.owner_id, ctx.repos)

    caption = render_start_caption(
        user_name,
        powered_by=settings.get("powered_by", "@ToonFlix_Hindi"),
        brand=settings.get("bot_brand", "MINAR"),
    )
    markup = build_start_keyboard(
        channels_url=settings.get("channels_url", "https://t.me/ToonFlix_Hindi"),
        network_url=settings.get("network_url", "https://t.me/ToonFlix_Hindi"),
        is_admin_user=admin_flag,
    )
    await send_or_edit_screen(
        ctx.client,
        message,
        caption,
        reply_markup=markup,
        image=image,
        edit=edit,
    )


def register_start_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("start") & filters.private)
    async def cmd_start(_client: Client, message: Message) -> None:
        user = message.from_user
        if user:
            ctx.states.clear(user.id)
            await ctx.repos.users.upsert(user.id, user.first_name, user.username)

        parts = message.text.split(maxsplit=1) if message.text else []
        payload = parts[1].strip() if len(parts) > 1 else ""

        if not payload:
            await send_welcome_screen(ctx, message)
            return

        # Deep-link payload handling: batch tokens start with "b_".
        kind = "batch" if payload.startswith("b_") else "file"
        user_id = user.id if user else message.chat.id
        user_name = (user.first_name if user else "USER") or "USER"

        missing = await get_missing_channels(
            ctx.client,
            ctx.repos,
            user_id,
            owner_id=ctx.config.owner_id,
        )
        if missing:
            await send_force_sub_gate(
                ctx.client,
                ctx.repos,
                chat_id=message.chat.id,
                user_name=user_name,
                missing_channels=missing,
                token=payload,
                kind=kind,
            )
            return

        if kind == "batch":
            ok, reason = await ctx.file_store.deliver_batch(
                user_id=user_id, chat_id=message.chat.id, batch_token=payload
            )
        else:
            ok, reason = await ctx.file_store.deliver_single_file(
                user_id=user_id, chat_id=message.chat.id, token=payload
            )

        if not ok:
            await message.reply_text(reason, disable_web_page_preview=True)
