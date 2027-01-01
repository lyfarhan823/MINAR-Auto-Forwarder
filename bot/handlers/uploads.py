"""Video upload intake, main-post photo intake, and queue management commands."""

from __future__ import annotations

import logging

from pymongo.errors import DuplicateKeyError
from pyrogram import Client, filters
from pyrogram.types import InlineKeyboardMarkup, Message

from bot.context import AppContext
from bot.database.models import JobStage, Permission, build_job_doc
from bot.services.anime_matcher import match_anime_channel, parse_media_metadata
from bot.templates.keyboards import back_home_close_row
from bot.utils.formatting import esc, make_button
from bot.utils.permissions import has_permission

logger = logging.getLogger(__name__)


async def render_queue_summary(ctx: AppContext) -> tuple[str, InlineKeyboardMarkup]:
    settings = await ctx.repos.settings.get_all()
    paused = settings.get("queue_paused", False)
    current = await ctx.repos.jobs.get_current()
    queued = await ctx.repos.jobs.list_by_stages([JobStage.QUEUED.value], limit=10)
    failed = await ctx.repos.jobs.list_by_stages([JobStage.FAILED.value], limit=5)
    unmapped_cnt = await ctx.repos.unmapped.count_unresolved()

    status_badge = "⏸ PAUSED" if paused else "▶ RUNNING"
    lines = [
        "<blockquote>❖ <b>PROCESSING QUEUE</b></blockquote>\n",
        f"<blockquote>▸ <b>State :</b> {status_badge}",
        f"▸ <b>Queued :</b> {len(queued)}  |  <b>Failed :</b> {len(failed)}  |  <b>Unmapped :</b> {unmapped_cnt}</blockquote>",
    ]
    if not settings.get("file_store_channel_id"):
        lines.append("\n<blockquote>⚠ <b>Storage Channel NOT set!</b> Set it in File Store before processing.</blockquote>")
    if current:
        lines.append(
            f"\n<blockquote>▸ <b>Active :</b> {esc(current['anime_name'])} "
            f"S{current['season']:02d}E{current['episode']:02d} [{esc(current['quality'])}]\n"
            f"▸ <b>Stage :</b> {esc(current['stage'])} ({current.get('progress', 0):.1f}%)\n"
            f"▸ <b>ID :</b> <code>{esc(current['job_id'])}</code></blockquote>"
        )
    if queued:
        q_lines = []
        for idx, j in enumerate(queued[:6], start=1):
            dest = "Mapped" if j.get("destination_channel_id") else "Unmapped"
            q_lines.append(
                f"{idx}. {esc(j['anime_name'][:24])} E{j['episode']:02d} [{esc(j['quality'])}] ({dest}) "
                f"<code>{esc(j['job_id'])}</code>"
            )
        lines.append("\n<blockquote><b>Up Next:</b>\n" + "\n".join(q_lines) + "</blockquote>")
    if failed:
        f_lines = [
            f"• <code>{esc(j['job_id'])}</code> — {esc(j['anime_name'][:20])} ({esc(str(j.get('error') or '')[:50])})"
            for j in failed[:3]
        ]
        lines.append("\n<blockquote><b>Recent Failed:</b>\n" + "\n".join(f_lines) + "</blockquote>")

    toggle_btn = (
        make_button("▶ Resume Queue", callback_data="q:resume", style="success")
        if paused
        else make_button("⏸ Pause Queue", callback_data="q:pause", style="primary")
    )
    rows = [
        [toggle_btn, make_button("↻ Refresh", callback_data="adm:queue")],
        [
            make_button("▸ Current Job", callback_data="q:current"),
            make_button("🗑 Clear Done", callback_data="q:clear_done"),
        ],
    ]
    if current:
        rows.append([make_button("✖ Cancel Active Job", callback_data=f"job:cancel:{current['job_id']}", style="danger")])
    if failed:
        rows.append(
            [
                make_button("↻ Retry All Failed", callback_data="q:retry_all", style="primary"),
                make_button("🗑 Clear Failed", callback_data="q:clear_failed", style="danger"),
            ]
        )
    if unmapped_cnt:
        rows.append([make_button(f"▸ Map Unmapped ({unmapped_cnt})", callback_data="ac:unmapped", style="primary")])
    if not settings.get("file_store_channel_id"):
        rows.append([make_button("▸ Set Storage Channel", callback_data="fsmenu:set", style="primary")])
    rows.append(back_home_close_row("adm:menu"))
    return "\n".join(lines), InlineKeyboardMarkup(rows)


async def _deny_if_no_perm(ctx: AppContext, message: Message, perm: Permission) -> bool:
    uid = message.from_user.id if message.from_user else 0
    if await has_permission(uid, ctx.config.owner_id, ctx.repos, perm):
        return False
    await message.reply_text(
        f"<blockquote>⚠ You do not have permission (<code>{perm.value}</code>).\n"
        f"Your ID: <code>{uid}</code></blockquote>"
    )
    return True


def register_upload_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("upload") & filters.private)
    async def cmd_upload(_client: Client, message: Message) -> None:
        if await _deny_if_no_perm(ctx, message, Permission.PROCESS_FILES):
            return
        s = await ctx.repos.settings.get_all()
        anime_cnt = await ctx.repos.anime_channels.count()
        main_ok = "✅" if s.get("main_channel_id") else "❌ Not Set"
        store_ok = "✅" if s.get("file_store_channel_id") else "❌ Not Set"
        queue_state = "⏸ Paused" if s.get("queue_paused") else "▶ Running"
        kb = InlineKeyboardMarkup(
            [
                [
                    make_button("▸ Set Main", callback_data="mc:set"),
                    make_button("▸ Set Storage", callback_data="fsmenu:set"),
                ],
                [
                    make_button("▸ Anime Channels", callback_data="adm:anime"),
                    make_button("▸ Queue", callback_data="adm:queue"),
                ],
            ]
        )
        await message.reply_text(
            "<blockquote>❖ <b>AUTO-PROCESS UPLOAD</b></blockquote>\n\n"
            "<blockquote>"
            f"▸ <b>Main Channel :</b> {main_ok}\n"
            f"▸ <b>File Store :</b> {store_ok}\n"
            f"▸ <b>Anime Mapped :</b> {anime_cnt}\n"
            f"▸ <b>Queue :</b> {queue_state}\n\n"
            "Send or forward any anime video/document directly to this chat. "
            "MINAR will automatically parse metadata, match the mapped channel, "
            "process sequentially, store, forward, and update quality buttons."
            "</blockquote>",
            reply_markup=kb,
        )

    @app.on_message(filters.command("queue") & filters.private)
    async def cmd_queue(_client: Client, message: Message) -> None:
        if await _deny_if_no_perm(ctx, message, Permission.MANAGE_QUEUE):
            return
        text, kb = await render_queue_summary(ctx)
        await message.reply_text(text, reply_markup=kb)

    @app.on_message(filters.command("current") & filters.private)
    async def cmd_current(_client: Client, message: Message) -> None:
        if await _deny_if_no_perm(ctx, message, Permission.MANAGE_QUEUE):
            return
        current = await ctx.repos.jobs.get_current()
        if not current:
            await message.reply_text(
                "<blockquote>ℹ No job is currently processing.</blockquote>",
                reply_markup=InlineKeyboardMarkup([[make_button("▸ Open Queue", callback_data="adm:queue")]]),
            )
            return
        kb = InlineKeyboardMarkup(
            [
                [
                    make_button("✖ Cancel Job", callback_data=f"job:cancel:{current['job_id']}", style="danger"),
                    make_button("↻ Refresh", callback_data="adm:queue"),
                ]
            ]
        )
        await message.reply_text(
            f"<blockquote>❖ <b>CURRENT JOB</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Job ID :</b> <code>{esc(current['job_id'])}</code>\n"
            f"▸ <b>Anime :</b> {esc(current['anime_name'])}\n"
            f"▸ <b>Episode :</b> S{current['season']:02d}E{current['episode']:02d} [{esc(current['quality'])}]\n"
            f"▸ <b>Stage :</b> {esc(current['stage'])}\n"
            f"▸ <b>Progress :</b> {current.get('progress', 0):.2f}%</blockquote>",
            reply_markup=kb,
        )

    @app.on_message(filters.command("pause") & filters.private)
    async def cmd_pause(_client: Client, message: Message) -> None:
        if await _deny_if_no_perm(ctx, message, Permission.MANAGE_QUEUE):
            return
        await ctx.repos.settings.set("queue_paused", True)
        await message.reply_text("<blockquote>⏸ Processing queue paused. Active job will finish safely.</blockquote>")

    @app.on_message(filters.command("resume") & filters.private)
    async def cmd_resume(_client: Client, message: Message) -> None:
        if await _deny_if_no_perm(ctx, message, Permission.MANAGE_QUEUE):
            return
        await ctx.repos.settings.set("queue_paused", False)
        ctx.queue_worker.notify()
        await message.reply_text("<blockquote>▶ Processing queue resumed.</blockquote>")

    @app.on_message(filters.command("retry") & filters.private)
    async def cmd_retry(_client: Client, message: Message) -> None:
        if await _deny_if_no_perm(ctx, message, Permission.MANAGE_QUEUE):
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            failed = await ctx.repos.jobs.list_by_stages(
                [JobStage.FAILED.value, JobStage.CANCELLED.value], limit=8
            )
            if not failed:
                await message.reply_text("<blockquote>ℹ No failed or cancelled jobs to retry.</blockquote>")
                return
            rows = [
                [make_button(f"↻ {j['anime_name'][:20]} E{j['episode']:02d}", callback_data=f"job:retry:{j['job_id']}", style="primary")]
                for j in failed
            ]
            rows.append([make_button("↻ Retry All Failed", callback_data="q:retry_all", style="success")])
            await message.reply_text(
                "<blockquote>❖ <b>SELECT JOB TO RETRY</b></blockquote>",
                reply_markup=InlineKeyboardMarkup(rows),
            )
            return
        job = await ctx.repos.jobs.requeue_for_retry(parts[1].strip())
        if not job:
            await message.reply_text("<blockquote>⚠ Job not found or already completed/cancelled.</blockquote>")
            return
        ctx.queue_worker.notify()
        await message.reply_text(f"<blockquote>↻ Re-queued job <code>{esc(job['job_id'])}</code>.</blockquote>")

    @app.on_message(filters.command("cancel") & filters.private)
    async def cmd_cancel(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        # Always allow /cancel without args to exit an active interactive wizard.
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2 and ctx.states.get(uid) is not None:
            ctx.states.clear(uid)
            await message.reply_text("<blockquote>✖ Active wizard cancelled.</blockquote>")
            return
        if await _deny_if_no_perm(ctx, message, Permission.MANAGE_QUEUE):
            return
        if len(parts) < 2:
            active = await ctx.repos.jobs.list_by_stages(
                [JobStage.QUEUED.value, JobStage.DOWNLOADING.value, JobStage.ENCODING.value, JobStage.UPLOADING.value],
                limit=8,
            )
            if not active:
                await message.reply_text("<blockquote>ℹ No active or queued jobs to cancel.</blockquote>")
                return
            rows = [
                [make_button(f"✖ {j['anime_name'][:18]} E{j['episode']:02d} ({j['stage']})", callback_data=f"job:cancel:{j['job_id']}", style="danger")]
                for j in active
            ]
            await message.reply_text(
                "<blockquote>❖ <b>SELECT JOB TO CANCEL</b></blockquote>",
                reply_markup=InlineKeyboardMarkup(rows),
            )
            return
        job_id = parts[1].strip()
        ctx.queue_worker.request_cancel(job_id)
        job = await ctx.repos.jobs.cancel_job(job_id)
        if not job:
            await message.reply_text("<blockquote>⚠ Job not found or already completed.</blockquote>")
            return
        await message.reply_text(f"<blockquote>✖ Cancelled job <code>{esc(job_id)}</code>.</blockquote>")

    # Actions that expect media/channel input and should pause automatic video queueing.
    _MEDIA_WIZARD_ACTIONS = {
        "set_image",
        "genlink",
        "file_replace",
        "set_main_channel",
        "set_storage_channel",
        "map_unmapped_job",
        "add_force_sub",
    }

    # Video & video-document automatic intake for authorized admins/owner.
    # Runs in group=2 so interactive admin wizards (group=1) capture media first.
    @app.on_message((filters.video | filters.document) & filters.private, group=2)
    async def on_media_received(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        state = ctx.states.get(uid)
        if state is not None:
            if state.action in _MEDIA_WIZARD_ACTIONS or (
                state.action == "add_anime_channel" and state.step == "await_channel"
            ):
                return
            # Clear stale non-media wizard state so videos aren't silently swallowed.
            ctx.states.clear(uid)
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.PROCESS_FILES):
            return

        media = message.video or message.document
        if media is None:
            return
        filename = media.file_name or f"video_{message.id}.mkv"
        # Skip non-video documents silently unless they have a video mime/extension.
        mime = (getattr(media, "mime_type", "") or "").lower()
        video_exts = (".mkv", ".mp4", ".avi", ".mov", ".webm", ".m4v", ".ts", ".flv")
        if message.document and not (mime.startswith("video/") or filename.lower().endswith(video_exts)):
            return

        existing = await ctx.repos.jobs.find_by_source(message.chat.id, message.id)
        if existing:
            kb = InlineKeyboardMarkup(
                [
                    [
                        make_button("↻ Retry", callback_data=f"job:retry:{existing['job_id']}", style="primary"),
                        make_button("✖ Cancel", callback_data=f"job:cancel:{existing['job_id']}", style="danger"),
                    ]
                ]
            )
            await message.reply_text(
                f"<blockquote>⚠ This message is already in the queue "
                f"(<code>{esc(existing['job_id'])}</code> • {esc(existing['stage'])}).</blockquote>",
                reply_markup=kb,
            )
            return

        caption = message.caption or ""
        parsed = parse_media_metadata(filename, caption)
        channels = await ctx.repos.anime_channels.list_all(enabled_only=True)
        aliases = await ctx.repos.anime_channels.list_aliases()
        match = match_anime_channel(
            parsed_title=parsed.anime_name,
            filename=filename,
            caption=caption,
            channels=channels,
            aliases=aliases,
        )

        dest_channel_id = int(match.channel_doc["channel_id"]) if match else None
        resolved_name = match.channel_doc["anime_name"] if match else parsed.anime_name

        job_doc = build_job_doc(
            anime_name=resolved_name,
            season=parsed.season,
            episode=parsed.episode,
            quality=parsed.quality,
            audio=parsed.audio,
            source_chat_id=message.chat.id,
            source_message_id=message.id,
            destination_channel_id=dest_channel_id,
            filename=filename,
            file_size=int(getattr(media, "file_size", 0) or 0),
            requested_by=uid,
            caption=caption,
            file_id=media.file_id,
            media_type="video" if message.video else "document",
        )

        try:
            await ctx.repos.jobs.enqueue(job_doc)
        except DuplicateKeyError:
            await message.reply_text("<blockquote>⚠ Duplicate job skipped.</blockquote>")
            return

        if not match:
            await ctx.repos.unmapped.add(
                job_id=job_doc["job_id"],
                anime_name=parsed.anime_name,
                filename=filename,
                season=parsed.season,
                episode=parsed.episode,
                quality=parsed.quality,
            )
            kb = InlineKeyboardMarkup(
                [
                    [make_button("▸ Map Anime Channel", callback_data=f"unmap:pick:{job_doc['job_id']}", style="primary")],
                    [make_button("✖ Cancel Job", callback_data=f"job:cancel:{job_doc['job_id']}", style="danger")],
                ]
            )
            await message.reply_text(
                "<blockquote>⚠ <b>ANIME NOT MAPPED</b></blockquote>\n\n"
                "<blockquote>"
                f"▸ <b>Detected :</b> {esc(parsed.anime_name)}\n"
                f"▸ <b>Season / Ep :</b> S{parsed.season:02d} E{parsed.episode:02d}\n"
                f"▸ <b>Quality :</b> {esc(parsed.quality)}\n"
                f"▸ <b>Job ID :</b> <code>{esc(job_doc['job_id'])}</code>\n\n"
                "No reliable channel match was found. Job placed in the unmapped queue."
                "</blockquote>",
                reply_markup=kb,
            )
            return

        storage_id = await ctx.repos.settings.get("file_store_channel_id")
        warn_line = ""
        kb_rows = [
            [
                make_button("▸ Queue", callback_data="adm:queue"),
                make_button("✖ Cancel", callback_data=f"job:cancel:{job_doc['job_id']}", style="danger"),
            ]
        ]
        if not storage_id:
            warn_line = "\n\n⚠ <b>Note:</b> File Store channel is not set yet! Set it now so this job can run."
            kb_rows.insert(0, [make_button("▸ Set Storage Channel", callback_data="fsmenu:set", style="primary")])

        ctx.queue_worker.notify()
        await message.reply_text(
            "<blockquote>✓ <b>ADDED TO PROCESSING QUEUE</b></blockquote>\n\n"
            "<blockquote>"
            f"▸ <b>Anime :</b> {esc(resolved_name)}\n"
            f"▸ <b>Channel :</b> {esc(match.channel_doc.get('channel_title', dest_channel_id))}\n"
            f"▸ <b>Season / Ep :</b> S{parsed.season:02d} E{parsed.episode:02d}\n"
            f"▸ <b>Quality :</b> {esc(parsed.quality)}\n"
            f"▸ <b>Audio :</b> {esc(parsed.audio)}\n"
            f"▸ <b>Job ID :</b> <code>{esc(job_doc['job_id'])}</code>"
            f"{warn_line}"
            "</blockquote>",
            reply_markup=InlineKeyboardMarkup(kb_rows),
        )

    # Photo intake in private chat for creating Main Channel posts (only when no wizard is active).
    @app.on_message(filters.photo & filters.private, group=2)
    async def on_main_post_photo(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if ctx.states.get(uid) is not None:
            return
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_POSTS):
            return
        if not message.photo:
            return
        caption = (message.caption or "").strip()
        if not caption:
            return

        parsed = parse_media_metadata("", caption)
        first_line = caption.splitlines()[0].lstrip("❖▸◈ ").strip() or parsed.anime_name
        ctx.states.set(
            uid,
            "publish_main_post",
            "confirm",
            data={
                "photo_file_id": message.photo.file_id,
                "anime_name": first_line,
                "season": parsed.season,
                "episode": parsed.episode,
                "audio": parsed.audio,
            },
        )
        kb = InlineKeyboardMarkup(
            [
                [make_button("✓ Publish to Main Channel", callback_data="mp:publish", style="success")],
                [
                    make_button("✎ Edit Details", callback_data="mp:edit", style="primary"),
                    make_button("✖ Cancel", callback_data="wiz:cancel:adm:main", style="danger"),
                ],
            ]
        )
        await message.reply_text(
            "<blockquote>❖ <b>MAIN POST TEMPLATE DETECTED</b></blockquote>\n\n"
            "<blockquote>"
            f"▸ <b>Title :</b> {esc(first_line)}\n"
            f"▸ <b>Season :</b> {parsed.season:02d}\n"
            f"▸ <b>Episode :</b> {parsed.episode:02d}\n"
            f"▸ <b>Audio :</b> {esc(parsed.audio)}"
            "</blockquote>",
            reply_markup=kb,
        )
