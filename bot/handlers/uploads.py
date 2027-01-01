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

    status_badge = "⏸ PAUSED" if paused else "▶ RUNNING"
    lines = [
        "<blockquote>❖ <b>PROCESSING QUEUE</b></blockquote>\n",
        f"<blockquote>▸ <b>State :</b> {status_badge}",
        f"▸ <b>Queued :</b> {len(queued)}  |  <b>Failed :</b> {len(failed)}</blockquote>",
    ]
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
                f"{idx}. {esc(j['anime_name'][:24])} E{j['episode']:02d} [{esc(j['quality'])}] ({dest})"
            )
        lines.append("\n<blockquote><b>Up Next:</b>\n" + "\n".join(q_lines) + "</blockquote>")
    if failed:
        f_lines = [
            f"• <code>{esc(j['job_id'])}</code> — {esc(j['anime_name'][:20])} ({esc(str(j.get('error') or '')[:40])})"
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
        rows.append([make_button("↻ Retry Latest Failed", callback_data=f"job:retry:{failed[0]['job_id']}", style="primary")])
    rows.append(back_home_close_row("adm:menu"))
    return "\n".join(lines), InlineKeyboardMarkup(rows)


def register_upload_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("upload") & filters.private)
    async def cmd_upload(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.PROCESS_FILES):
            return
        await message.reply_text(
            "<blockquote>❖ <b>AUTO-PROCESS UPLOAD</b></blockquote>\n\n"
            "<blockquote>Send or forward any anime video/document directly to this chat.\n"
            "MINAR will automatically parse metadata, detect the mapped anime channel, "
            "display live processing progress, encode if needed, store in your File Store "
            "channel, forward the file, and update the main channel quality buttons.</blockquote>"
        )

    @app.on_message(filters.command("queue") & filters.private)
    async def cmd_queue(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
            return
        text, kb = await render_queue_summary(ctx)
        await message.reply_text(text, reply_markup=kb)

    @app.on_message(filters.command("current") & filters.private)
    async def cmd_current(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
            return
        current = await ctx.repos.jobs.get_current()
        if not current:
            await message.reply_text("<blockquote>ℹ No job is currently processing.</blockquote>")
            return
        await message.reply_text(
            f"<blockquote>❖ <b>CURRENT JOB</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Job ID :</b> <code>{esc(current['job_id'])}</code>\n"
            f"▸ <b>Anime :</b> {esc(current['anime_name'])}\n"
            f"▸ <b>Episode :</b> S{current['season']:02d}E{current['episode']:02d} [{esc(current['quality'])}]\n"
            f"▸ <b>Stage :</b> {esc(current['stage'])}\n"
            f"▸ <b>Progress :</b> {current.get('progress', 0):.2f}%</blockquote>"
        )

    @app.on_message(filters.command("pause") & filters.private)
    async def cmd_pause(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
            return
        await ctx.repos.settings.set("queue_paused", True)
        await message.reply_text("<blockquote>⏸ Processing queue paused. Active job will finish safely.</blockquote>")

    @app.on_message(filters.command("resume") & filters.private)
    async def cmd_resume(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
            return
        await ctx.repos.settings.set("queue_paused", False)
        ctx.queue_worker.notify()
        await message.reply_text("<blockquote>▶ Processing queue resumed.</blockquote>")

    @app.on_message(filters.command("retry") & filters.private)
    async def cmd_retry(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            await message.reply_text("Usage: <code>/retry job_xxxxxxxxxxxx</code>")
            return
        job = await ctx.repos.jobs.retry_job(parts[1].strip())
        if not job:
            await message.reply_text("<blockquote>⚠ Failed/cancelled job not found.</blockquote>")
            return
        ctx.queue_worker.notify()
        await message.reply_text(f"<blockquote>↻ Re-queued job <code>{esc(job['job_id'])}</code>.</blockquote>")

    @app.on_message(filters.command("cancel") & filters.private)
    async def cmd_cancel(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_QUEUE):
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2:
            await message.reply_text("Usage: <code>/cancel job_xxxxxxxxxxxx</code>")
            return
        job_id = parts[1].strip()
        ctx.queue_worker.request_cancel(job_id)
        job = await ctx.repos.jobs.cancel_job(job_id)
        if not job:
            await message.reply_text("<blockquote>⚠ Job not found or already completed.</blockquote>")
            return
        await message.reply_text(f"<blockquote>✖ Cancelled job <code>{esc(job_id)}</code>.</blockquote>")

    # Video & video-document automatic intake for authorized admins/owner.
    # Runs in group=2 so interactive admin wizards (group=1) capture media first.
    @app.on_message((filters.video | filters.document) & filters.private, group=2)
    async def on_media_received(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if ctx.states.get(uid) is not None:
            return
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
            await message.reply_text(
                f"<blockquote>⚠ This message is already in the queue "
                f"(<code>{esc(existing['job_id'])}</code> • {esc(existing['stage'])}).</blockquote>"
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
            "</blockquote>"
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
