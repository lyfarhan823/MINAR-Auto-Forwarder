"""/help command handler."""

from __future__ import annotations

from pyrogram import Client, filters
from pyrogram.types import Message

from bot.context import AppContext
from bot.handlers.common import send_or_edit_screen
from bot.templates.help import build_help_keyboard, render_help_caption


async def send_help_screen(ctx: AppContext, message: Message, *, edit: bool = False) -> None:
    settings = await ctx.repos.settings.get_all()
    image = await ctx.repos.images.get_media("help_image")
    caption = render_help_caption(powered_by=settings.get("powered_by", "@ToonFlix_Hindi"))
    markup = build_help_keyboard(channels_url=settings.get("channels_url", "https://t.me/ToonFlix_Hindi"))
    await send_or_edit_screen(
        ctx.client,
        message,
        caption,
        reply_markup=markup,
        image=image,
        edit=edit,
    )


def register_help_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("help") & filters.private)
    async def cmd_help(_client: Client, message: Message) -> None:
        if message.from_user:
            await ctx.repos.users.upsert(
                message.from_user.id, message.from_user.first_name, message.from_user.username
            )
        await send_help_screen(ctx, message)
