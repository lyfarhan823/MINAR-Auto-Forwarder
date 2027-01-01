"""Inline keyboard callback query router with server-side authorization checks."""

from __future__ import annotations

import logging

from pyrogram import Client
from pyrogram.errors import RPCError
from pyrogram.types import CallbackQuery, InlineKeyboardMarkup

from bot.context import AppContext
from bot.database.models import IMAGE_KEYS, JobStage, Permission
from bot.handlers.about import send_about_screen
from bot.handlers.admin import render_settings_screen, render_stats_screen
from bot.handlers.channels import render_latest_text, render_public_channels_text
from bot.handlers.common import send_or_edit_screen, verify_bot_channel_admin
from bot.handlers.force_sub import render_force_sub_menu
from bot.handlers.help import send_help_screen
from bot.handlers.start import send_welcome_screen
from bot.handlers.uploads import render_queue_summary
from bot.services.file_store import build_deep_link
from bot.services.force_sub_service import get_missing_channels, send_force_sub_gate
from bot.services.system_monitor import get_system_stats
from bot.templates.keyboards import (
    admin_main_menu_keyboard,
    admin_main_menu_text,
    anime_channels_menu_keyboard,
    back_home_close_row,
    cancel_wizard_keyboard,
    file_store_menu_keyboard,
    image_detail_keyboard,
    image_settings_menu_keyboard,
)
from bot.utils.formatting import esc, make_button
from bot.utils.permissions import has_permission, is_admin, is_owner
from bot.utils.progress import format_bytes, format_duration

logger = logging.getLogger(__name__)


def register_callback_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_callback_query()
    async def on_callback(_client: Client, query: CallbackQuery) -> None:
        data = query.data or ""
        user = query.from_user
        uid = user.id if user else 0
        user_name = (user.first_name if user else "USER") or "USER"
        msg = query.message

        try:
            # --- Public navigation ---
            if data == "nav:close":
                await query.answer()
                if msg:
                    try:
                        await msg.delete()
                    except RPCError:
                        pass
                return

            if data == "nav:home":
                await query.answer()
                if msg:
                    await send_welcome_screen(ctx, msg, edit=True, user_override=user)
                return

            if data == "nav:help":
                await query.answer()
                if msg:
                    await send_help_screen(ctx, msg, edit=True)
                return

            if data == "nav:about":
                await query.answer()
                if msg:
                    await send_about_screen(ctx, msg, edit=True)
                return

            if data == "nav:index":
                await query.answer()
                if msg:
                    text, kb = await render_latest_text(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "nav:channels":
                await query.answer()
                if msg:
                    text, kb = await render_public_channels_text(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            # --- Force Subscribe recheck & Get Files Again ---
            if data.startswith("fs:") or data.startswith("re:"):
                parts = data.split(":", 2)
                if len(parts) != 3:
                    await query.answer("Invalid button.", show_alert=True)
                    return
                action_type, kind_code, token = parts
                kind = "batch" if kind_code == "b" else "file"

                missing = await get_missing_channels(
                    ctx.client, ctx.repos, uid, owner_id=ctx.config.owner_id
                )
                if missing:
                    if action_type == "fs":
                        await query.answer("Please join all required channels first!", show_alert=True)
                    else:
                        await query.answer()
                        if msg:
                            await send_force_sub_gate(
                                ctx.client,
                                ctx.repos,
                                chat_id=msg.chat.id,
                                user_name=user_name,
                                missing_channels=missing,
                                token=token,
                                kind=kind,
                            )
                    return

                await query.answer("Fetching your files...")
                if msg:
                    try:
                        await msg.delete()
                    except RPCError:
                        pass
                    if kind == "batch":
                        ok, reason = await ctx.file_store.deliver_batch(
                            user_id=uid, chat_id=msg.chat.id, batch_token=token
                        )
                    else:
                        ok, reason = await ctx.file_store.deliver_single_file(
                            user_id=uid, chat_id=msg.chat.id, token=token
                        )
                    if not ok:
                        await ctx.client.send_message(msg.chat.id, reason)
                return

            # --- Everything below requires admin/owner authorization ---
            if not await is_admin(uid, ctx.config.owner_id, ctx.repos):
                await query.answer("Unauthorized.", show_alert=True)
                return

            if data.startswith("wiz:cancel:"):
                back_cb = data.split("wiz:cancel:", 1)[1]
                ctx.states.clear(uid)
                await query.answer("Cancelled.")
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        admin_main_menu_text(),
                        reply_markup=admin_main_menu_keyboard(),
                        edit=True,
                    )
                return

            if data == "adm:menu":
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        admin_main_menu_text(),
                        reply_markup=admin_main_menu_keyboard(),
                        edit=True,
                    )
                return

            if data == "adm:main":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_CHANNELS):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                s = await ctx.repos.settings.get_all()
                cid = s.get("main_channel_id")
                title = s.get("main_channel_title") or "Not Set"
                text = (
                    "<blockquote>❖ <b>MAIN CHANNEL SETTINGS</b></blockquote>\n\n"
                    f"<blockquote>▸ <b>Current :</b> {esc(title)}\n"
                    f"▸ <b>ID :</b> <code>{esc(cid or 'None')}</code></blockquote>"
                )
                kb = InlineKeyboardMarkup(
                    [
                        [
                            make_button("▸ Set / Change", callback_data="mc:set", style="primary"),
                            make_button("✓ Test Perms", callback_data="mc:test"),
                        ],
                        [make_button("🗑 Remove Main", callback_data="mc:rm", style="danger")],
                        back_home_close_row("adm:menu"),
                    ]
                )
                if msg:
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "mc:set":
                ctx.states.set(uid, "set_main_channel", "await_channel")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "<blockquote>❖ <b>SET MAIN CHANNEL</b></blockquote>\n\n"
                        "Send the numeric <code>channel_id</code>, <code>@username</code>, "
                        "or forward any message from the main channel.",
                        reply_markup=cancel_wizard_keyboard("adm:main"),
                        edit=True,
                    )
                return

            if data == "mc:test":
                cid = await ctx.repos.settings.get("main_channel_id")
                if not cid:
                    await query.answer("No main channel set.", show_alert=True)
                    return
                ok, reason = await verify_bot_channel_admin(ctx.client, int(cid), require_post=True, require_edit=True)
                await query.answer(reason, show_alert=True)
                return

            if data == "mc:rm":
                await ctx.repos.settings.update_many({"main_channel_id": None, "main_channel_title": None})
                await query.answer("Main channel removed.", show_alert=True)
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, admin_main_menu_text(), reply_markup=admin_main_menu_keyboard(), edit=True
                    )
                return

            if data == "adm:anime":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_CHANNELS):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                cnt = await ctx.repos.anime_channels.count()
                unm = await ctx.repos.unmapped.count_unresolved()
                text = (
                    "<blockquote>❖ <b>ANIME CHANNELS</b></blockquote>\n\n"
                    f"<blockquote>▸ <b>Mapped Channels :</b> {cnt}\n"
                    f"▸ <b>Unmapped Jobs :</b> {unm}</blockquote>"
                )
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, text, reply_markup=anime_channels_menu_keyboard(), edit=True
                    )
                return

            if data == "ac:add":
                ctx.states.set(uid, "add_anime_channel", "await_name")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "<blockquote>❖ <b>ADD ANIME CHANNEL</b></blockquote>\n\n▸ Send Anime Name:",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                        edit=True,
                    )
                return

            if data == "ac:list":
                await query.answer()
                items = await ctx.repos.anime_channels.list_all()
                lines = ["<blockquote>❖ <b>SAVED ANIME CHANNELS</b></blockquote>\n"]
                if not items:
                    lines.append("<i>None yet.</i>")
                for doc in items[:30]:
                    st = "🟢" if doc.get("enabled", True) else "🔴"
                    lines.append(f"{st} <b>{esc(doc['anime_name'])}</b> → <code>{doc['channel_id']}</code>")
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "\n".join(lines),
                        reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:anime")]),
                        edit=True,
                    )
                return

            if data == "ac:search":
                ctx.states.set(uid, "search_anime_channel", "await_query")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "Send anime name to search:", reply_markup=cancel_wizard_keyboard("adm:anime"), edit=True
                    )
                return

            if data == "ac:alias":
                ctx.states.set(uid, "add_anime_alias", "await_alias")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "Send in format: <code>Anime Name | New Alias</code>",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                        edit=True,
                    )
                return

            if data == "ac:del":
                ctx.states.set(uid, "del_anime_channel", "await_name")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "Send exact anime name to remove:", reply_markup=cancel_wizard_keyboard("adm:anime"), edit=True
                    )
                return

            if data == "ac:unmapped":
                await query.answer()
                items = await ctx.repos.unmapped.list_unresolved()
                lines = ["<blockquote>❖ <b>UNMAPPED ANIME JOBS</b></blockquote>\n"]
                rows = []
                if not items:
                    lines.append("<i>No unmapped jobs pending.</i>")
                for item in items[:10]:
                    jid = item["job_id"]
                    lines.append(f"▸ <b>{esc(item['anime_name'])}</b> E{item['episode']:02d} [{esc(item['quality'])}]")
                    rows.append([make_button(f"Map {item['anime_name'][:20]}", callback_data=f"unmap:pick:{jid}")])
                rows.append(back_home_close_row("adm:anime"))
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "\n".join(lines), reply_markup=InlineKeyboardMarkup(rows), edit=True
                    )
                return

            if data.startswith("unmap:pick:"):
                jid = data.split("unmap:pick:", 1)[1]
                ctx.states.set(uid, "map_unmapped_job", "await_channel", data={"job_id": jid})
                await query.answer()
                if msg:
                    await ctx.client.send_message(
                        msg.chat.id,
                        "Forward any message from the destination anime channel or send its numeric ID:",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                    )
                return

            if data == "adm:store":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FILE_STORE):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "<blockquote>❖ <b>FILE STORE SETTINGS</b></blockquote>",
                        reply_markup=file_store_menu_keyboard(),
                        edit=True,
                    )
                return

            if data == "fsmenu:set":
                ctx.states.set(uid, "set_storage_channel", "await_channel")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "<blockquote>❖ <b>SET STORAGE CHANNEL</b></blockquote>\n\n"
                        "Forward any message from your private storage channel or send its numeric ID.",
                        reply_markup=cancel_wizard_keyboard("adm:store"),
                        edit=True,
                    )
                return

            if data == "fsmenu:view":
                s = await ctx.repos.settings.get_all()
                await query.answer()
                text = (
                    "<blockquote>❖ <b>STORAGE CHANNEL</b></blockquote>\n\n"
                    f"<blockquote>▸ <b>Title :</b> {esc(s.get('file_store_channel_title') or 'Not Set')}\n"
                    f"▸ <b>ID :</b> <code>{esc(s.get('file_store_channel_id') or 'None')}</code></blockquote>"
                )
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        text,
                        reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:store")]),
                        edit=True,
                    )
                return

            if data == "fsmenu:search":
                ctx.states.set(uid, "file_search", "await_query")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "Send anime name, filename, or token to search:", reply_markup=cancel_wizard_keyboard("adm:store"), edit=True
                    )
                return

            if data == "fsmenu:list":
                await query.answer()
                items = await ctx.repos.file_store.list_recent(10)
                lines = ["<blockquote>❖ <b>RECENT STORED FILES</b></blockquote>\n"]
                if not items:
                    lines.append("<i>No stored files yet.</i>")
                for f in items:
                    link = build_deep_link(ctx.bot_username, f["token"])
                    lines.append(
                        f"▸ <b>{esc(f['anime_name'][:22])}</b> E{f['episode']:02d} [{esc(f['quality'])}] "
                        f"({format_bytes(f.get('file_size'))})\n   <code>{esc(f['token'])}</code> • {esc(link)}"
                    )
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "\n".join(lines),
                        reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:store")]),
                        edit=True,
                    )
                return

            if data == "fsmenu:genlink":
                ctx.states.set(uid, "genlink", "await_file")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "Send or forward a video/document to store and generate a link:", reply_markup=cancel_wizard_keyboard("adm:store"), edit=True
                    )
                return

            if data == "fsmenu:replace":
                ctx.states.set(uid, "file_replace", "await_token")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "Send the file token to replace:", reply_markup=cancel_wizard_keyboard("adm:store"), edit=True
                    )
                return

            if data == "fsmenu:delete":
                ctx.states.set(uid, "file_delete", "await_token")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client, msg, "Send the file token to delete:", reply_markup=cancel_wizard_keyboard("adm:store"), edit=True
                    )
                return

            if data == "fsmenu:autodel":
                ctx.states.set(uid, "edit_setting", "await_value", data={"key": "auto_delete_seconds"})
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "Send auto-delete duration in <b>seconds</b> (default: <code>600</code> = 10 minutes):",
                        reply_markup=cancel_wizard_keyboard("adm:store"),
                        edit=True,
                    )
                return

            if data == "fsmenu:batches":
                await query.answer()
                batches = await ctx.repos.file_batches.list_recent(10)
                lines = ["<blockquote>❖ <b>RECENT BATCHES</b></blockquote>\n"]
                if not batches:
                    lines.append("<i>None yet. Use /batch Anime | Season | 1-12 | 720p</i>")
                for b in batches:
                    link = build_deep_link(ctx.bot_username, b["token"])
                    lines.append(f"▸ <b>{esc(b['title'])}</b>\n   {esc(link)}")
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "\n".join(lines),
                        reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:store")]),
                        edit=True,
                    )
                return

            if data == "adm:queue":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    text, kb = await render_queue_summary(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "q:pause":
                await ctx.repos.settings.set("queue_paused", True)
                await query.answer("Queue paused.")
                if msg:
                    text, kb = await render_queue_summary(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "q:resume":
                await ctx.repos.settings.set("queue_paused", False)
                ctx.queue_worker.notify()
                await query.answer("Queue resumed.")
                if msg:
                    text, kb = await render_queue_summary(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "q:current":
                cur = await ctx.repos.jobs.get_current()
                if not cur:
                    await query.answer("No active job.", show_alert=True)
                    return
                await query.answer(
                    f"{cur['anime_name']} E{cur['episode']:02d} • {cur['stage']} ({cur.get('progress', 0):.0f}%)",
                    show_alert=True,
                )
                return

            if data == "q:clear_done":
                count = await ctx.repos.jobs.clear_completed()
                await query.answer(f"Cleared {count} completed job(s).", show_alert=True)
                if msg:
                    text, kb = await render_queue_summary(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data.startswith("job:retry:"):
                jid = data.split("job:retry:", 1)[1]
                job = await ctx.repos.jobs.retry_job(jid)
                if not job:
                    await query.answer("Job cannot be retried.", show_alert=True)
                    return
                ctx.queue_worker.notify()
                await query.answer("Job re-queued!", show_alert=True)
                return

            if data.startswith("job:cancel:"):
                jid = data.split("job:cancel:", 1)[1]
                ctx.queue_worker.request_cancel(jid)
                await ctx.repos.jobs.cancel_job(jid)
                await query.answer("Job cancelled.", show_alert=True)
                return

            if data == "adm:fsub":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FORCE_SUB):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    text, kb = await render_force_sub_menu(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "fsub:add":
                ctx.states.set(uid, "add_force_sub", "await_channel")
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "Forward a message from the force-subscribe channel or send its numeric ID:",
                        reply_markup=cancel_wizard_keyboard("adm:fsub"),
                        edit=True,
                    )
                return

            if data == "fsub:toggle_global":
                cur = bool(await ctx.repos.settings.get("force_sub_enabled", True))
                await ctx.repos.settings.set("force_sub_enabled", not cur)
                await query.answer(f"Force-sub {'disabled' if cur else 'enabled'}.")
                if msg:
                    text, kb = await render_force_sub_menu(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data.startswith("fsub:tog:"):
                cid = int(data.split("fsub:tog:", 1)[1])
                all_ch = await ctx.repos.force_sub.list_all()
                cur_ch = next((c for c in all_ch if int(c["channel_id"]) == cid), None)
                if cur_ch:
                    await ctx.repos.force_sub.toggle(cid, not cur_ch.get("enabled", True))
                await query.answer("Toggled.")
                if msg:
                    text, kb = await render_force_sub_menu(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data.startswith("fsub:rm:"):
                cid = int(data.split("fsub:rm:", 1)[1])
                await ctx.repos.force_sub.remove(cid)
                await query.answer("Channel removed.")
                if msg:
                    text, kb = await render_force_sub_menu(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "adm:images":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_IMAGES):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "<blockquote>❖ <b>IMAGE SETTINGS</b></blockquote>\n\nSelect an image slot:",
                        reply_markup=image_settings_menu_keyboard(),
                        edit=True,
                    )
                return

            if data.startswith("img:menu:"):
                key = data.split("img:menu:", 1)[1]
                if key not in IMAGE_KEYS:
                    await query.answer("Invalid key.", show_alert=True)
                    return
                await query.answer()
                media = await ctx.repos.images.get_media(key)
                status = "Configured ✓" if media else "Not Set"
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        f"<blockquote>❖ <b>{esc(key.upper())}</b></blockquote>\n\n▸ Status: {status}",
                        reply_markup=image_detail_keyboard(key),
                        edit=True,
                    )
                return

            if data.startswith("img:set:"):
                key = data.split("img:set:", 1)[1]
                ctx.states.set(uid, "set_image", "await_media", data={"image_key": key})
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        f"Send a <b>photo</b> or image URL for <code>{esc(key)}</code>:",
                        reply_markup=cancel_wizard_keyboard("adm:images"),
                        edit=True,
                    )
                return

            if data.startswith("img:prev:"):
                key = data.split("img:prev:", 1)[1]
                media = await ctx.repos.images.get_media(key)
                if not media:
                    await query.answer("No image set for this slot.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    await ctx.client.send_photo(
                        msg.chat.id, photo=media, caption=f"Preview: <code>{esc(key)}</code>"
                    )
                return

            if data.startswith("img:rm:"):
                key = data.split("img:rm:", 1)[1]
                await ctx.repos.images.remove(key)
                await query.answer("Image removed.", show_alert=True)
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        f"<blockquote>❖ <b>{esc(key.upper())}</b></blockquote>\n\n▸ Status: Not Set",
                        reply_markup=image_detail_keyboard(key),
                        edit=True,
                    )
                return

            if data == "adm:templates":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_POSTS):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                kb = InlineKeyboardMarkup(
                    [
                        [make_button("✎ Main Post Template", callback_data="tpl:edit:main_post_template")],
                        [make_button("✎ File Caption Template", callback_data="tpl:edit:file_caption_template")],
                        back_home_close_row("adm:menu"),
                    ]
                )
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "<blockquote>❖ <b>POST TEMPLATES</b></blockquote>\n\n"
                        "Placeholders for Main Post: <code>{title}</code> <code>{season}</code> "
                        "<code>{episode}</code> <code>{qualities}</code> <code>{audio}</code> <code>{powered_by}</code>\n\n"
                        "Placeholders for File Caption: <code>{filename}</code> <code>{anime}</code> "
                        "<code>{season}</code> <code>{episode}</code> <code>{quality}</code> <code>{audio}</code>",
                        reply_markup=kb,
                        edit=True,
                    )
                return

            if data.startswith("tpl:edit:"):
                key = data.split("tpl:edit:", 1)[1]
                ctx.states.set(uid, "edit_template", "await_text", data={"key": key})
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        f"Send the new HTML template for <code>{esc(key)}</code>:",
                        reply_markup=cancel_wizard_keyboard("adm:templates"),
                        edit=True,
                    )
                return

            if data == "adm:admins":
                if not is_owner(uid, ctx.config.owner_id):
                    await query.answer("Owner only.", show_alert=True)
                    return
                await query.answer()
                admins = await ctx.repos.admins.list_all()
                lines = [
                    "<blockquote>❖ <b>ADMIN MANAGEMENT</b></blockquote>\n",
                    f"👑 <b>Owner :</b> <code>{ctx.config.owner_id}</code>",
                ]
                for a in admins:
                    st = "🟢" if a.get("enabled", True) else "🔴"
                    lines.append(f"{st} <code>{a['user_id']}</code>")
                lines.append("\n<i>Use /addadmin USER_ID or /deladmin USER_ID</i>")
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "\n".join(lines),
                        reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:menu")]),
                        edit=True,
                    )
                return

            if data == "adm:settings":
                if not is_owner(uid, ctx.config.owner_id):
                    await query.answer("Owner only.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    text, kb = await render_settings_screen(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data.startswith("set:edit:"):
                if not is_owner(uid, ctx.config.owner_id):
                    await query.answer("Owner only.", show_alert=True)
                    return
                key = data.split("set:edit:", 1)[1]
                ctx.states.set(uid, "edit_setting", "await_value", data={"key": key})
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        f"Send the new value for <code>{esc(key)}</code>:",
                        reply_markup=cancel_wizard_keyboard("adm:settings"),
                        edit=True,
                    )
                return

            if data.startswith("set:tog:"):
                if not is_owner(uid, ctx.config.owner_id):
                    await query.answer("Owner only.", show_alert=True)
                    return
                key = data.split("set:tog:", 1)[1]
                cur = bool(await ctx.repos.settings.get(key, True))
                await ctx.repos.settings.set(key, not cur)
                await query.answer(f"{key} -> {'OFF' if cur else 'ON'}")
                if msg:
                    text, kb = await render_settings_screen(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "adm:stats":
                if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.VIEW_STATISTICS):
                    await query.answer("Missing permission.", show_alert=True)
                    return
                await query.answer()
                if msg:
                    text, kb = await render_stats_screen(ctx)
                    await send_or_edit_screen(ctx.client, msg, text, reply_markup=kb, edit=True)
                return

            if data == "adm:sys":
                await query.answer()
                st = get_system_stats(ctx.config.temp_dir)
                pending_del = await ctx.repos.scheduled_deletions.count_pending()
                text = (
                    "<blockquote>❖ <b>SYSTEM STATUS</b></blockquote>\n\n"
                    f"<blockquote>"
                    f"▸ <b>RAM :</b> {format_bytes(st.ram_used)} / {format_bytes(st.ram_total)} ({st.ram_percent:.1f}%)\n"
                    f"▸ <b>CPU :</b> {st.cpu_percent:.1f}%\n"
                    f"▸ <b>Disk :</b> {format_bytes(st.disk_used)} / {format_bytes(st.disk_total)} ({format_bytes(st.disk_free)} free)\n"
                    f"▸ <b>Uptime :</b> {format_duration(st.uptime_seconds)}\n"
                    f"▸ <b>Pending Auto-Deletes :</b> {pending_del}"
                    f"</blockquote>"
                )
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        text,
                        reply_markup=InlineKeyboardMarkup(
                            [[make_button("↻ Refresh", callback_data="adm:sys")], back_home_close_row("adm:menu")]
                        ),
                        edit=True,
                    )
                return

            if data == "mp:publish":
                state = ctx.states.get(uid)
                if not state or state.action != "publish_main_post":
                    await query.answer("Session expired. Send the photo again.", show_alert=True)
                    return
                await query.answer("Publishing...")
                try:
                    sent, _ = await ctx.post_manager.publish_main_post(
                        anime_name=state.data["anime_name"],
                        season=int(state.data["season"]),
                        episode=int(state.data["episode"]),
                        audio=state.data["audio"],
                        photo_file_id=state.data["photo_file_id"],
                    )
                    ctx.states.clear(uid)
                    if msg:
                        await send_or_edit_screen(
                            ctx.client,
                            msg,
                            f"<blockquote>✓ <b>MAIN POST PUBLISHED</b></blockquote>\n\n"
                            f"<blockquote>▸ <b>Message ID :</b> <code>{sent.id}</code>\n"
                            "Quality buttons will attach automatically as videos finish processing!</blockquote>",
                            reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:main")]),
                            edit=True,
                        )
                except Exception as exc:
                    await query.answer(str(exc)[:180], show_alert=True)
                return

            if data == "mp:edit":
                state = ctx.states.get(uid)
                if not state or state.action != "publish_main_post":
                    await query.answer("Session expired.", show_alert=True)
                    return
                state.step = "await_edit"
                await query.answer()
                if msg:
                    await send_or_edit_screen(
                        ctx.client,
                        msg,
                        "Send: <code>Anime Name | Season | Episode | Audio</code>\n"
                        "Example: <code>Naruto Shippuden | 1 | 5 | Hindi [Eng Sub]</code>",
                        reply_markup=cancel_wizard_keyboard("adm:main"),
                        edit=True,
                    )
                return

            await query.answer()
        except Exception:
            logger.exception("Callback error for data=%r", data)
            try:
                await query.answer("An error occurred.", show_alert=True)
            except Exception:
                pass
