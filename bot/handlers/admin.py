"""Admin panel commands, owner commands, statistics, backup, and wizard input router."""

from __future__ import annotations

import io
import json
import logging
from typing import Any

from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, Message

from bot.context import AppContext
from bot.database.models import ALL_PERMISSIONS, JobStage, Permission
from bot.handlers.channels import _save_main_channel
from bot.handlers.common import extract_channel_ref_detailed, verify_bot_channel_admin
from bot.services.anime_matcher import parse_media_metadata
from bot.services.file_store import build_deep_link
from bot.services.system_monitor import get_system_stats
from bot.templates.file_store import render_anime_channel_saved, render_statistics_dashboard
from bot.templates.keyboards import (
    admin_main_menu_keyboard,
    admin_main_menu_text,
    anime_saved_keyboard,
    back_home_close_row,
    cancel_wizard_keyboard,
    image_settings_menu_keyboard,
)
from bot.utils.formatting import esc, make_button
from bot.utils.permissions import has_permission, is_admin, is_owner
from bot.utils.progress import format_bytes, format_duration

logger = logging.getLogger(__name__)


async def render_stats_screen(ctx: AppContext) -> tuple[str, InlineKeyboardMarkup]:
    total_users = await ctx.repos.users.count()
    anime_channels = await ctx.repos.anime_channels.count()
    stored_files = await ctx.repos.file_store.count()
    total_episodes = await ctx.repos.file_store.count_episodes()
    counts = await ctx.repos.jobs.count_by_stage()
    completed = counts.get(JobStage.COMPLETED.value, 0)
    failed = counts.get(JobStage.FAILED.value, 0)
    pending = counts.get(JobStage.QUEUED.value, 0)
    current = await ctx.repos.jobs.get_current()
    active_status = (
        f"{current['anime_name'][:22]} ({current['stage']} {current.get('progress', 0):.0f}%)"
        if current
        else "Idle"
    )
    sys_stats = get_system_stats(ctx.config.temp_dir)
    text = render_statistics_dashboard(
        total_users=total_users,
        anime_channels=anime_channels,
        stored_files=stored_files,
        total_episodes=total_episodes,
        completed_jobs=completed,
        failed_jobs=failed,
        pending_jobs=pending,
        active_job_status=active_status,
        sys_stats=sys_stats,
    )
    kb = InlineKeyboardMarkup(
        [
            [make_button("↻ Refresh Stats", callback_data="adm:stats", style="primary")],
            back_home_close_row("adm:menu"),
        ]
    )
    return text, kb


async def render_settings_screen(ctx: AppContext) -> tuple[str, InlineKeyboardMarkup]:
    s = await ctx.repos.settings.get_all()
    auto_del_min = int(s.get("auto_delete_seconds", 600)) // 60
    enabled_q = ", ".join(s.get("enabled_qualities") or [])
    text = (
        "<blockquote>❖ <b>BOT SETTINGS</b></blockquote>\n\n"
        "<blockquote>"
        f"▸ <b>Powered By :</b> {esc(s.get('powered_by', '@ToonFlix_Hindi'))}\n"
        f"▸ <b>Ongoing Anime :</b> {esc(s.get('ongoing_anime', '@ToonFlix_Hindi'))}\n"
        f"▸ <b>Owner Handle :</b> {esc(s.get('owner_username', '@Farhan_Boy_00'))}\n"
        f"▸ <b>Network Name :</b> {esc(s.get('network_name', 'ToonFlix Hindi'))}\n"
        f"▸ <b>Auto-Delete :</b> {auto_del_min} min ({s.get('auto_delete_seconds', 600)}s)\n"
        f"▸ <b>Qualities :</b> {esc(enabled_q)}\n"
        f"▸ <b>Preset / CRF :</b> {esc(s.get('encoding_preset', 'veryfast'))} / {s.get('encoding_crf', 26)}\n"
        f"▸ <b>Direct Forward :</b> {'ON' if s.get('direct_forward_if_matched', True) else 'OFF'}\n"
        f"▸ <b>Del Progress Msg :</b> {'ON' if s.get('delete_progress_after_done', True) else 'OFF'}\n"
        f"▸ <b>Keep Audio/Subs :</b> {'ON' if s.get('keep_audio_tracks', True) else 'OFF'} / {'ON' if s.get('keep_subtitle_tracks', True) else 'OFF'}"
        "</blockquote>"
    )
    kb = InlineKeyboardMarkup(
        [
            [
                make_button("✎ Powered By", callback_data="set:edit:powered_by"),
                make_button("✎ Owner Handle", callback_data="set:edit:owner_username"),
            ],
            [
                make_button("✎ Network Name", callback_data="set:edit:network_name"),
                make_button("✎ Auto-Delete", callback_data="set:edit:auto_delete_seconds"),
            ],
            [
                make_button("✎ Qualities", callback_data="set:edit:enabled_qualities"),
                make_button("✎ Preset", callback_data="set:edit:encoding_preset"),
            ],
            [
                make_button("Toggle Direct Fwd", callback_data="set:tog:direct_forward_if_matched"),
                make_button("Toggle Del Prog", callback_data="set:tog:delete_progress_after_done"),
            ],
            [
                make_button("✎ Channels URL", callback_data="set:edit:channels_url"),
                make_button("✎ Network URL", callback_data="set:edit:network_url"),
            ],
            back_home_close_row("adm:menu"),
        ]
    )
    return text, kb


async def render_admins_screen(ctx: AppContext) -> tuple[str, InlineKeyboardMarkup]:
    admins = await ctx.repos.admins.list_all()
    lines = [
        "<blockquote>❖ <b>BOT ADMINISTRATORS</b></blockquote>\n",
        f"👑 <b>Owner :</b> <code>{ctx.config.owner_id}</code>",
    ]
    rows = []
    for a in admins:
        aid = int(a["user_id"])
        enabled = bool(a.get("enabled", True))
        st = "🟢" if enabled else "🔴"
        perms = ", ".join(a.get("permissions") or [])
        lines.append(f"{st} <code>{aid}</code> — {esc(perms)}")
        rows.append(
            [
                make_button(f"{st} {aid}", callback_data=f"admm:tog:{aid}"),
                make_button("🗑 Remove", callback_data=f"admm:rm:{aid}", style="danger"),
            ]
        )
    lines.append("\n<i>Use /addadmin USER_ID [perm1,perm2] or /deladmin USER_ID</i>")
    rows.append(back_home_close_row("adm:menu"))
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def register_admin_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("admin") & filters.private)
    async def cmd_admin(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        ctx.states.clear(uid)
        if not await is_admin(uid, ctx.config.owner_id, ctx.repos):
            await message.reply_text(
                f"<blockquote>⚠ Admin access required.\nYour Telegram ID: <code>{uid}</code></blockquote>"
            )
            return
        await message.reply_text(
            admin_main_menu_text(),
            reply_markup=admin_main_menu_keyboard(),
        )

    @app.on_message(filters.command("stats") & filters.private)
    async def cmd_stats(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.VIEW_STATISTICS):
            await message.reply_text(f"<blockquote>⚠ Permission required (<code>VIEW_STATISTICS</code>). Your ID: <code>{uid}</code></blockquote>")
            return
        text, kb = await render_stats_screen(ctx)
        await message.reply_text(text, reply_markup=kb)

    @app.on_message(filters.command("users") & filters.private)
    async def cmd_users(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.VIEW_STATISTICS):
            await message.reply_text(f"<blockquote>⚠ Permission required (<code>VIEW_STATISTICS</code>). Your ID: <code>{uid}</code></blockquote>")
            return
        total = await ctx.repos.users.count()
        active_7d = await ctx.repos.users.count_recent(7)
        await message.reply_text(
            "<blockquote>❖ <b>USER STATISTICS</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Total Users :</b> {total}\n"
            f"▸ <b>Active (7d) :</b> {active_7d}</blockquote>"
        )

    @app.on_message(filters.command("images") & filters.private)
    async def cmd_images(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_IMAGES):
            await message.reply_text(f"<blockquote>⚠ Permission required (<code>MANAGE_IMAGES</code>). Your ID: <code>{uid}</code></blockquote>")
            return
        await message.reply_text(
            "<blockquote>❖ <b>IMAGE SETTINGS</b></blockquote>\n\n"
            "<blockquote>Select an image slot to set, preview, or remove.</blockquote>",
            reply_markup=image_settings_menu_keyboard(),
        )

    @app.on_message(filters.command("settings") & filters.private)
    async def cmd_settings(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not is_owner(uid, ctx.config.owner_id):
            await message.reply_text(
                f"<blockquote>⚠ Only the bot owner can change global settings.\nYour ID: <code>{uid}</code></blockquote>"
            )
            return
        text, kb = await render_settings_screen(ctx)
        await message.reply_text(text, reply_markup=kb)

    @app.on_message(filters.command("addadmin") & filters.private)
    async def cmd_addadmin(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not is_owner(uid, ctx.config.owner_id):
            await message.reply_text("<blockquote>⚠ Owner only command.</blockquote>")
            return
        parts = message.text.split(maxsplit=2) if message.text else []
        if len(parts) < 2 or not parts[1].strip().isdigit():
            await message.reply_text(
                "Usage: <code>/addadmin USER_ID [perm1,perm2]</code>\n"
                f"Available: <code>{', '.join(ALL_PERMISSIONS)}</code>"
            )
            return
        target_id = int(parts[1].strip())
        perms = (
            [p.strip().upper() for p in parts[2].split(",") if p.strip().upper() in ALL_PERMISSIONS]
            if len(parts) >= 3
            else list(ALL_PERMISSIONS)
        )
        if not perms:
            perms = list(ALL_PERMISSIONS)
        await ctx.repos.admins.add_or_update(target_id, added_by=uid, permissions=perms)
        await ctx.repos.activity_logs.log("ADD_ADMIN", uid, f"Added {target_id}: {','.join(perms)}")
        try:
            from pyrogram.types import BotCommandScopeChat
            from bot.main import ADMIN_COMMANDS

            await ctx.client.set_bot_commands(ADMIN_COMMANDS, scope=BotCommandScopeChat(target_id))
        except Exception:
            pass
        await message.reply_text(
            f"<blockquote>✓ <b>ADMIN ADDED</b></blockquote>\n\n"
            f"<blockquote>▸ <b>User ID :</b> <code>{target_id}</code>\n"
            f"▸ <b>Permissions :</b> {esc(', '.join(perms))}</blockquote>"
        )

    @app.on_message(filters.command("deladmin") & filters.private)
    async def cmd_deladmin(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not is_owner(uid, ctx.config.owner_id):
            await message.reply_text("<blockquote>⚠ Owner only command.</blockquote>")
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2 or not parts[1].strip().isdigit():
            await message.reply_text("Usage: <code>/deladmin USER_ID</code>")
            return
        target_id = int(parts[1].strip())
        removed = await ctx.repos.admins.remove(target_id)
        if removed:
            await ctx.repos.activity_logs.log("DEL_ADMIN", uid, f"Removed {target_id}")
            try:
                from pyrogram.types import BotCommandScopeChat
                from bot.main import PUBLIC_COMMANDS

                await ctx.client.set_bot_commands(PUBLIC_COMMANDS, scope=BotCommandScopeChat(target_id))
            except Exception:
                pass
            await message.reply_text(f"<blockquote>✓ Removed admin <code>{target_id}</code>.</blockquote>")
        else:
            await message.reply_text("<blockquote>⚠ Admin not found.</blockquote>")

    @app.on_message(filters.command("admins") & filters.private)
    async def cmd_admins(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not is_owner(uid, ctx.config.owner_id):
            await message.reply_text("<blockquote>⚠ Owner only command.</blockquote>")
            return
        text, kb = await render_admins_screen(ctx)
        await message.reply_text(text, reply_markup=kb)

    @app.on_message(filters.command("backup") & filters.private)
    async def cmd_backup(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not is_owner(uid, ctx.config.owner_id):
            await message.reply_text("<blockquote>⚠ Owner only command.</blockquote>")
            return
        settings = await ctx.repos.settings.get_all()
        anime_channels = await ctx.repos.anime_channels.list_all()
        force_sub = await ctx.repos.force_sub.list_all()
        images_cursor = ctx.repos.db["image_settings"].find({})
        images = [doc async for doc in images_cursor]

        def _clean(obj: Any) -> Any:
            if isinstance(obj, dict):
                return {k: _clean(v) for k, v in obj.items() if k != "_id"}
            if isinstance(obj, list):
                return [_clean(i) for i in obj]
            if hasattr(obj, "isoformat"):
                return obj.isoformat()
            return obj

        payload = {
            "settings": _clean(settings),
            "anime_channels": _clean(anime_channels),
            "force_sub_channels": _clean(force_sub),
            "image_settings": _clean(images),
        }
        buf = io.BytesIO(json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))
        buf.name = "minar_config_backup.json"
        await message.reply_document(
            document=buf,
            caption="<blockquote>✓ <b>MINAR Configuration Backup</b>\n(No credentials or secrets included.)</blockquote>",
        )

    # Interactive wizard state router (runs in group=1 ahead of generic media handlers).
    @app.on_message(filters.private & ~filters.command(
        [
            "start", "help", "about", "latest", "channels", "admin", "upload",
            "queue", "current", "pause", "resume", "retry", "cancel",
            "set_main", "get_main", "remove_main", "set_storage", "setchannel", "listchannels",
            "delchannel", "invite", "unmapped", "clearunmapped", "genlink",
            "batch", "files", "users", "force", "images", "settings", "stats",
            "addadmin", "deladmin", "admins", "backup",
        ]
    ), group=1)
    async def on_wizard_input(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        state = ctx.states.get(uid)
        if state is None:
            return
        if not await is_admin(uid, ctx.config.owner_id, ctx.repos):
            ctx.states.clear(uid)
            return

        action = state.action
        step = state.step
        text = (message.text or "").strip()
        logger.info("Wizard input from %s: action=%s step=%s", uid, action, step)

        try:
            if action == "set_main_channel":
                cid, title, username, err = await extract_channel_ref_detailed(ctx.client, message)
                if not cid:
                    await message.reply_text(
                        f"<blockquote>❌ {esc(err)}</blockquote>",
                        reply_markup=cancel_wizard_keyboard("adm:main"),
                    )
                    return
                ok, reason = await verify_bot_channel_admin(ctx.client, cid, require_post=True, require_edit=True)
                if not ok:
                    await message.reply_text(
                        f"<blockquote>❌ <b>{esc(title)}</b> (<code>{cid}</code>)\n\n{esc(reason)}</blockquote>",
                        reply_markup=cancel_wizard_keyboard("adm:main"),
                    )
                    return
                await _save_main_channel(ctx, cid, title, username, uid)
                ctx.states.clear(uid)
                await message.reply_text(
                    f"<blockquote>✓ <b>MAIN CHANNEL SAVED</b></blockquote>\n\n"
                    f"<blockquote>▸ <b>Channel :</b> {esc(title)}\n▸ <b>ID :</b> <code>{cid}</code>\n"
                    f"▸ <b>Status :</b> Verified ✓</blockquote>",
                    reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:main")]),
                )
                return

            if action == "set_storage_channel":
                cid, title, _, err = await extract_channel_ref_detailed(ctx.client, message)
                if not cid:
                    await message.reply_text(
                        f"<blockquote>❌ {esc(err)}</blockquote>",
                        reply_markup=cancel_wizard_keyboard("adm:store"),
                    )
                    return
                ok, reason = await verify_bot_channel_admin(ctx.client, cid, require_post=True, require_edit=False)
                if not ok:
                    await message.reply_text(
                        f"<blockquote>❌ <b>{esc(title)}</b> (<code>{cid}</code>)\n\n{esc(reason)}</blockquote>",
                        reply_markup=cancel_wizard_keyboard("adm:store"),
                    )
                    return
                await ctx.repos.settings.update_many(
                    {"file_store_channel_id": cid, "file_store_channel_title": title}
                )
                await ctx.repos.activity_logs.log("SET_STORAGE_CHANNEL", uid, f"{title} ({cid})")
                ctx.states.clear(uid)
                ctx.queue_worker.notify()
                failed_list = await ctx.repos.jobs.list_by_stages([JobStage.FAILED.value], limit=5)
                rows = []
                extra_note = ""
                if failed_list:
                    extra_note = f"\n▸ <b>Failed Jobs Ready :</b> {len(failed_list)}"
                    rows.append([make_button("↻ Retry All Failed Jobs", callback_data="q:retry_all", style="success")])
                rows.append(back_home_close_row("adm:store"))
                await message.reply_text(
                    f"<blockquote>✓ <b>FILE STORE CHANNEL SAVED</b></blockquote>\n\n"
                    f"<blockquote>▸ <b>Channel :</b> {esc(title)}\n▸ <b>ID :</b> <code>{cid}</code>\n"
                    f"▸ <b>Status :</b> Verified ✓{extra_note}</blockquote>",
                    reply_markup=InlineKeyboardMarkup(rows),
                )
                return

            if action == "add_anime_channel":
                if step == "await_name":
                    if not text:
                        await message.reply_text("Please send the anime name as text.")
                        return
                    state.data["anime_name"] = text
                    state.step = "await_channel"
                    await message.reply_text(
                        "<blockquote>❖ <b>ADD ANIME CHANNEL</b></blockquote>\n\n"
                        "▸ Send Channel ID, <code>@username</code>, <code>t.me/c/...</code> link, "
                        "or <b>forward a post</b> from the channel:",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                    )
                    return
                if step == "await_channel":
                    cid, title, _, err = await extract_channel_ref_detailed(ctx.client, message)
                    if not cid:
                        await message.reply_text(
                            f"<blockquote>❌ {esc(err)}</blockquote>",
                            reply_markup=cancel_wizard_keyboard("adm:anime"),
                        )
                        return
                    ok, reason = await verify_bot_channel_admin(ctx.client, cid, require_post=True, require_edit=False)
                    if not ok:
                        await message.reply_text(
                            f"<blockquote>❌ <b>{esc(title)}</b> (<code>{cid}</code>)\n\n{esc(reason)}</blockquote>",
                            reply_markup=cancel_wizard_keyboard("adm:anime"),
                        )
                        return
                    state.data["channel_id"] = cid
                    state.data["channel_title"] = title
                    state.step = "await_aliases"
                    await message.reply_text(
                        "<blockquote>❖ <b>ADD ANIME CHANNEL</b></blockquote>\n\n"
                        "▸ Add Alternative Names (Optional, comma-separated)\n"
                        "Send <code>skip</code> to continue without aliases.",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                    )
                    return
                if step == "await_aliases":
                    aliases = (
                        []
                        if text.lower() in ("skip", "none", "-", "")
                        else [a.strip() for a in text.split(",") if a.strip()]
                    )
                    anime_name = state.data["anime_name"]
                    cid = state.data["channel_id"]
                    title = state.data["channel_title"]
                    await ctx.repos.anime_channels.add(
                        anime_name=anime_name,
                        channel_id=cid,
                        channel_title=title,
                        aliases=aliases,
                    )
                    resumed = await ctx.repos.jobs.assign_channel_to_unmapped(anime_name, cid, aliases=aliases)
                    if resumed:
                        ctx.queue_worker.notify()
                    ctx.states.clear(uid)
                    saved_text = render_anime_channel_saved(
                        anime_name=anime_name,
                        channel_title=title,
                        active=True,
                        aliases=aliases,
                    )
                    if resumed:
                        saved_text += f"\n\n<blockquote>▶ Auto-resumed <b>{resumed}</b> unmapped job(s).</blockquote>"
                    await message.reply_text(saved_text, reply_markup=anime_saved_keyboard())
                    return

            if action == "add_anime_alias":
                if "|" not in text:
                    await message.reply_text("Send in format: <code>Anime Name | New Alias</code>")
                    return
                name, alias = (p.strip() for p in text.split("|", 1))
                ok = await ctx.repos.anime_channels.add_alias(name, alias)
                ctx.states.clear(uid)
                if ok:
                    await message.reply_text(f"<blockquote>✓ Added alias <b>{esc(alias)}</b> to <b>{esc(name)}</b>.</blockquote>")
                else:
                    await message.reply_text("<blockquote>⚠ Anime channel not found.</blockquote>")
                return

            if action == "search_anime_channel":
                results = await ctx.repos.anime_channels.search(text)
                ctx.states.clear(uid)
                if not results:
                    await message.reply_text("<blockquote>ℹ No matching anime channels found.</blockquote>")
                    return
                lines = ["<blockquote>❖ <b>SEARCH RESULTS</b></blockquote>\n"]
                for r in results[:20]:
                    lines.append(f"▸ <b>{esc(r['anime_name'])}</b> → <code>{r['channel_id']}</code>")
                await message.reply_text("\n".join(lines))
                return

            if action == "del_anime_channel":
                deleted = await ctx.repos.anime_channels.delete(text)
                ctx.states.clear(uid)
                await message.reply_text(
                    f"<blockquote>{'✓ Deleted mapping.' if deleted else '⚠ Mapping not found.'}</blockquote>"
                )
                return

            if action == "map_unmapped_job":
                job_id = state.data["job_id"]
                cid, title, _, err = await extract_channel_ref_detailed(ctx.client, message)
                if not cid:
                    await message.reply_text(
                        f"<blockquote>❌ {esc(err)}</blockquote>",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                    )
                    return
                ok, reason = await verify_bot_channel_admin(ctx.client, cid, require_post=True, require_edit=False)
                if not ok:
                    await message.reply_text(
                        f"<blockquote>❌ <b>{esc(title)}</b> (<code>{cid}</code>)\n\n{esc(reason)}</blockquote>",
                        reply_markup=cancel_wizard_keyboard("adm:anime"),
                    )
                    return
                job = await ctx.repos.jobs.get(job_id)
                if not job:
                    ctx.states.clear(uid)
                    await message.reply_text("<blockquote>⚠ Job no longer exists.</blockquote>")
                    return
                await ctx.repos.anime_channels.add(
                    anime_name=job["anime_name"],
                    channel_id=cid,
                    channel_title=title,
                )
                await ctx.repos.jobs.update_stage(
                    job_id,
                    JobStage.QUEUED,
                    progress=0.0,
                    extra={"destination_channel_id": cid},
                )
                await ctx.repos.unmapped.resolve(job_id, cid)
                ctx.states.clear(uid)
                ctx.queue_worker.notify()
                await message.reply_text(
                    f"<blockquote>✓ Mapped <b>{esc(job['anime_name'])}</b> → {esc(title)} and resumed job!</blockquote>"
                )
                return

            if action == "set_image":
                image_key = state.data["image_key"]
                if message.photo:
                    await ctx.repos.images.set_image(image_key, file_id=message.photo.file_id)
                elif text.startswith(("http://", "https://")):
                    await ctx.repos.images.set_image(image_key, url=text)
                else:
                    await message.reply_text("Send a <b>photo</b> or a valid <code>https://</code> image URL.")
                    return
                ctx.states.clear(uid)
                await message.reply_text(
                    f"<blockquote>✓ Saved <b>{esc(image_key)}</b>!</blockquote>",
                    reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:images")]),
                )
                return

            if action == "add_force_sub":
                if step == "await_channel":
                    cid, title, username, err = await extract_channel_ref_detailed(ctx.client, message)
                    if not cid:
                        await message.reply_text(
                            f"<blockquote>❌ {esc(err)}</blockquote>",
                            reply_markup=cancel_wizard_keyboard("adm:fsub"),
                        )
                        return
                    state.data["channel_id"] = cid
                    state.data["name"] = title
                    if username:
                        state.data["invite_link"] = f"https://t.me/{username}"
                        await ctx.repos.force_sub.add_or_update(
                            channel_id=cid,
                            name=title,
                            invite_link=state.data["invite_link"],
                            button_label=title,
                        )
                        ctx.states.clear(uid)
                        await message.reply_text(
                            f"<blockquote>✓ Added force-sub channel <b>{esc(title)}</b>!</blockquote>",
                            reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:fsub")]),
                        )
                        return
                    state.step = "await_invite"
                    await message.reply_text("Send the channel invite link (e.g. <code>https://t.me/+xxxx</code>):")
                    return
                if step == "await_invite":
                    if not text.startswith(("http://", "https://", "t.me/")):
                        await message.reply_text("Please send a valid invite URL.")
                        return
                    link = text if text.startswith("http") else f"https://{text}"
                    await ctx.repos.force_sub.add_or_update(
                        channel_id=state.data["channel_id"],
                        name=state.data["name"],
                        invite_link=link,
                        button_label=state.data["name"],
                    )
                    ctx.states.clear(uid)
                    await message.reply_text(
                        f"<blockquote>✓ Added force-sub channel <b>{esc(state.data['name'])}</b>!</blockquote>",
                        reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:fsub")]),
                    )
                    return

            if action == "edit_setting":
                if not is_owner(uid, ctx.config.owner_id):
                    ctx.states.clear(uid)
                    return
                key = state.data["key"]
                value: Any = text
                if key == "auto_delete_seconds":
                    try:
                        value = max(30, int(text))
                    except ValueError:
                        await message.reply_text("Send duration in seconds (e.g. <code>600</code> for 10 minutes).")
                        return
                elif key == "enabled_qualities":
                    value = [q.strip().lower() for q in text.split(",") if q.strip()]
                    if not value:
                        await message.reply_text("Send comma-separated qualities (e.g. <code>480p, 720p, 1080p</code>).")
                        return
                elif key == "encoding_preset":
                    valid = {"ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"}
                    if text.lower() not in valid:
                        await message.reply_text(f"Valid presets: <code>{', '.join(sorted(valid))}</code>")
                        return
                    value = text.lower()
                await ctx.repos.settings.set(key, value)
                ctx.states.clear(uid)
                screen_text, screen_kb = await render_settings_screen(ctx)
                await message.reply_text(f"<blockquote>✓ Updated <b>{esc(key)}</b>.</blockquote>\n\n{screen_text}", reply_markup=screen_kb)
                return

            if action == "edit_template":
                tpl_key = state.data["key"]
                if not text:
                    await message.reply_text("Send the new template text.")
                    return
                await ctx.repos.settings.set(tpl_key, message.text)
                ctx.states.clear(uid)
                await message.reply_text(
                    f"<blockquote>✓ Updated template <b>{esc(tpl_key)}</b>.</blockquote>",
                    reply_markup=InlineKeyboardMarkup([back_home_close_row("adm:templates")]),
                )
                return

            if action == "file_search":
                items = await ctx.repos.file_store.search(text, limit=15)
                ctx.states.clear(uid)
                if not items:
                    await message.reply_text("<blockquote>ℹ No files found.</blockquote>")
                    return
                lines = ["<blockquote>❖ <b>FILE SEARCH RESULTS</b></blockquote>\n"]
                for f in items:
                    link = build_deep_link(ctx.bot_username, f["token"])
                    lines.append(
                        f"▸ <b>{esc(f['anime_name'][:24])}</b> S{f['season']:02d}E{f['episode']:02d} "
                        f"[{esc(f['quality'])}] ({format_bytes(f.get('file_size'))})\n"
                        f"   <code>{esc(f['token'])}</code> • {esc(link)}"
                    )
                await message.reply_text("\n".join(lines), disable_web_page_preview=True)
                return

            if action == "file_delete":
                deleted = await ctx.repos.file_store.delete(text)
                ctx.states.clear(uid)
                await message.reply_text(
                    f"<blockquote>{'✓ Deleted file token.' if deleted else '⚠ Token not found.'}</blockquote>"
                )
                return

            if action == "file_replace":
                if step == "await_token":
                    record = await ctx.repos.file_store.get_by_token(text)
                    if not record:
                        await message.reply_text("<blockquote>⚠ Token not found. Try again.</blockquote>")
                        return
                    state.data["token"] = text
                    state.data["record"] = record
                    state.step = "await_media"
                    await message.reply_text("Now send the replacement video/document:")
                    return
                if step == "await_media":
                    if not (message.video or message.document):
                        await message.reply_text("Please send a video or document.")
                        return
                    storage_id = await ctx.repos.settings.get("file_store_channel_id")
                    if not storage_id:
                        ctx.states.clear(uid)
                        await message.reply_text("<blockquote>❌ File store channel is not set.</blockquote>")
                        return
                    copied = await ctx.client.copy_message(
                        chat_id=int(storage_id), from_chat_id=message.chat.id, message_id=message.id
                    )
                    if not copied:
                        await message.reply_text(
                            f"<blockquote>❌ Failed to store replacement in channel <code>{storage_id}</code>.</blockquote>"
                        )
                        return
                    media = message.video or message.document
                    copied_media = copied.video or copied.document
                    if not copied_media:
                        await message.reply_text("<blockquote>❌ Stored message has no media payload.</blockquote>")
                        return
                    replaced = await ctx.repos.file_store.replace(
                        state.data["token"],
                        file_id=copied_media.file_id,
                        file_unique_id=copied_media.file_unique_id,
                        storage_channel_id=copied.chat.id,
                        storage_message_id=copied.id,
                        filename=getattr(media, "file_name", None) or "video.mkv",
                        file_size=int(getattr(media, "file_size", 0) or 0),
                    )
                    ctx.states.clear(uid)
                    if replaced:
                        await message.reply_text(
                            f"<blockquote>✓ Replaced file for token <code>{esc(replaced['token'])}</code>!</blockquote>"
                        )
                    return

            if action == "genlink":
                if not (message.video or message.document):
                    await message.reply_text("Send a video or document.")
                    return
                storage_id = await ctx.repos.settings.get("file_store_channel_id")
                if not storage_id:
                    ctx.states.clear(uid)
                    await message.reply_text("<blockquote>❌ Configure File Store channel first.</blockquote>")
                    return
                copied = await ctx.client.copy_message(
                    chat_id=int(storage_id), from_chat_id=message.chat.id, message_id=message.id
                )
                if not copied:
                    await message.reply_text(
                        f"<blockquote>❌ Failed to store file in channel <code>{storage_id}</code>.</blockquote>"
                    )
                    return
                media = message.video or message.document
                filename = getattr(media, "file_name", None) or f"file_{message.id}.mkv"
                parsed = parse_media_metadata(filename, message.caption or "")
                record = await ctx.file_store.register_message(
                    copied,
                    anime_name=parsed.anime_name,
                    season=parsed.season,
                    episode=parsed.episode,
                    quality=parsed.quality,
                    audio=parsed.audio,
                    filename=filename,
                )
                await ctx.post_manager.attach_quality_button(
                    anime_name=parsed.anime_name,
                    season=parsed.season,
                    episode=parsed.episode,
                    quality=parsed.quality,
                    token=record["token"],
                )
                link = build_deep_link(ctx.bot_username, record["token"])
                ctx.states.clear(uid)
                await message.reply_text(
                    f"<blockquote>✓ <b>LINK GENERATED</b></blockquote>\n\n"
                    f"<blockquote><code>{esc(link)}</code></blockquote>",
                    disable_web_page_preview=True,
                )
                return

            if action == "publish_main_post" and step == "await_edit":
                if "|" not in text:
                    await message.reply_text(
                        "Send: <code>Anime Name | Season | Episode | Audio</code>\n"
                        "Example: <code>Naruto Shippuden | 1 | 5 | Hindi [Eng Sub]</code>"
                    )
                    return
                chunks = [c.strip() for c in text.split("|")]
                if len(chunks) < 4:
                    await message.reply_text("Provide all 4 fields separated by <code>|</code>.")
                    return
                state.data["anime_name"] = chunks[0]
                state.data["season"] = int(chunks[1])
                state.data["episode"] = int(chunks[2])
                state.data["audio"] = chunks[3]
                state.step = "confirm"
                kb = InlineKeyboardMarkup(
                    [
                        [make_button("✓ Publish to Main Channel", callback_data="mp:publish", style="success")],
                        [make_button("✖ Cancel", callback_data="wiz:cancel:adm:main", style="danger")],
                    ]
                )
                await message.reply_text(
                    f"<blockquote>❖ <b>READY TO PUBLISH</b></blockquote>\n\n"
                    f"<blockquote>▸ <b>Title :</b> {esc(state.data['anime_name'])}\n"
                    f"▸ <b>Season :</b> {state.data['season']:02d}\n"
                    f"▸ <b>Episode :</b> {state.data['episode']:02d}\n"
                    f"▸ <b>Audio :</b> {esc(state.data['audio'])}</blockquote>",
                    reply_markup=kb,
                )
                return
        except Exception as exc:
            logger.warning("Wizard error for %s (%s): %s", uid, action, exc)
            await message.reply_text(f"<blockquote>❌ Error: {esc(exc)}</blockquote>")
