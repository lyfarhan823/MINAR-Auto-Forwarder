"""/about command handler."""

from __future__ import annotations

from pyrogram import Client, filters
from pyrogram.types import Message

from bot.context import AppContext
from bot.handlers.common import send_or_edit_screen
from bot.templates.about import build_about_keyboard, render_about_caption


async def send_about_screen(ctx: AppContext, message: Message, *, edit: bool = False) -> None:
    settings = await ctx.repos.settings.get_all()
    image = await ctx.repos.images.get_media("about_image")
    caption = render_about_caption(
        network_name=settings.get("network_name", "ToonFlix Hindi"),
        owner_username=settings.get("owner_username", "@Farhan_Boy_00"),
        brand=settings.get("bot_brand", "MINAR"),
    )
    markup = build_about_keyboard()
    await send_or_edit_screen(
        ctx.client,
        message,
        caption,
        reply_markup=markup,
        image=image,
        edit=edit,
    )


def register_about_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("about") & filters.private)
    async def cmd_about(_client: Client, message: Message) -> None:
        if message.from_user:
            await ctx.repos.users.upsert(
                message.from_user.id, message.from_user.first_name, message.from_user.username
            )
        await send_about_screen(ctx, message)
