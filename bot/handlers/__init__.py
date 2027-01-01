"""Register all Telegram message and callback handlers on the Pyrogram client."""

from __future__ import annotations

from pyrogram import Client

from bot.context import AppContext
from bot.handlers.about import register_about_handlers
from bot.handlers.admin import register_admin_handlers
from bot.handlers.callbacks import register_callback_handlers
from bot.handlers.channels import register_channel_handlers
from bot.handlers.files import register_file_handlers
from bot.handlers.force_sub import register_force_sub_handlers
from bot.handlers.help import register_help_handlers
from bot.handlers.start import register_start_handlers
from bot.handlers.uploads import register_upload_handlers


def register_all_handlers(app: Client, ctx: AppContext) -> None:
    register_start_handlers(app, ctx)
    register_help_handlers(app, ctx)
    register_about_handlers(app, ctx)
    register_channel_handlers(app, ctx)
    register_upload_handlers(app, ctx)
    register_file_handlers(app, ctx)
    register_force_sub_handlers(app, ctx)
    register_admin_handlers(app, ctx)
    register_callback_handlers(app, ctx)
