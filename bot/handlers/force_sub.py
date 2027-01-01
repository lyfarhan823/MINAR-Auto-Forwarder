"""Force-subscribe management command (/force)."""

from __future__ import annotations

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, Message

from bot.context import AppContext
from bot.database.models import Permission
from bot.templates.keyboards import back_home_close_row
from bot.utils.formatting import esc, make_button
from bot.utils.permissions import has_permission


async def render_force_sub_menu(ctx: AppContext) -> tuple[str, InlineKeyboardMarkup]:
    settings = await ctx.repos.settings.get_all()
    enabled = settings.get("force_sub_enabled", True)
    channels = await ctx.repos.force_sub.list_all()
    lines = [
        "<blockquote>❖ <b>FORCE SUBSCRIBE</b></blockquote>\n",
        f"<blockquote>▸ <b>Global Status :</b> {'🟢 Enabled' if enabled else '🔴 Disabled'}\n"
        f"▸ <b>Channels :</b> {len(channels)}</blockquote>",
    ]
    rows = [
        [
            make_button("▸ Add Channel", callback_data="fsub:add", style="success"),
            make_button(
                "🔴 Disable" if enabled else "🟢 Enable",
                callback_data="fsub:toggle_global",
            ),
        ]
    ]
    for ch in channels[:10]:
        st = "🟢" if ch.get("enabled", True) else "🔴"
        cid = int(ch["channel_id"])
        lines.append(f"▸ {st} <b>{esc(ch['name'])}</b> (<code>{cid}</code>)")
        rows.append(
            [
                make_button(f"{st} {ch['name'][:18]}", callback_data=f"fsub:tog:{cid}"),
                make_button("🗑 Remove", callback_data=f"fsub:rm:{cid}", style="danger"),
            ]
        )
    rows.append(back_home_close_row("adm:menu"))
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def register_force_sub_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("force") & filters.private)
    async def cmd_force(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FORCE_SUB):
            await message.reply_text(
                f"<blockquote>⚠ You do not have permission (<code>MANAGE_FORCE_SUB</code>).\n"
                f"Your ID: <code>{uid}</code></blockquote>"
            )
            return
        text, kb = await render_force_sub_menu(ctx)
        await message.reply_text(text, reply_markup=kb)
