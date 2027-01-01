"""File-store management commands (/genlink, /batch, /files)."""

from __future__ import annotations

from pyrogram import Client, filters
from pyrogram.types import Message

from bot.context import AppContext
from bot.database.models import Permission
from bot.services.anime_matcher import parse_media_metadata
from bot.services.file_store import build_deep_link
from bot.utils.formatting import esc
from bot.utils.permissions import has_permission
from bot.utils.progress import format_bytes


def register_file_handlers(app: Client, ctx: AppContext) -> None:
    @app.on_message(filters.command("genlink") & filters.private)
    async def cmd_genlink(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FILE_STORE):
            await message.reply_text(f"<blockquote>⚠ Permission required (<code>MANAGE_FILE_STORE</code>). Your ID: <code>{uid}</code></blockquote>")
            return
        reply = message.reply_to_message
        if not reply or not (reply.video or reply.document):
            ctx.states.set(uid, "genlink", "await_file")
            await message.reply_text(
                "<blockquote>❖ <b>GENERATE FILE LINK</b></blockquote>\n\n"
                "Send/forward a video or document (or reply to one with <code>/genlink</code>)."
            )
            return

        settings = await ctx.repos.settings.get_all()
        storage_id = settings.get("file_store_channel_id")
        if not storage_id:
            await message.reply_text("<blockquote>❌ Configure File Store channel first in Admin Panel → File Store.</blockquote>")
            return

        try:
            copied = await ctx.client.copy_message(
                chat_id=int(storage_id),
                from_chat_id=reply.chat.id,
                message_id=reply.id,
            )
            if not copied:
                raise RuntimeError("Telegram did not return a copied message.")
        except Exception as exc:
            await message.reply_text(
                f"<blockquote>❌ Failed to store file in channel <code>{storage_id}</code>: {esc(exc)}</blockquote>"
            )
            return

        media = reply.video or reply.document
        filename = getattr(media, "file_name", None) or f"file_{reply.id}.mkv"
        parsed = parse_media_metadata(filename, reply.caption or "")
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
        await message.reply_text(
            "<blockquote>✓ <b>FILE STORE LINK READY</b></blockquote>\n\n"
            f"<blockquote>▸ <b>File :</b> {esc(filename)}\n"
            f"▸ <b>Token :</b> <code>{esc(record['token'])}</code>\n"
            f"▸ <b>Link :</b> {esc(link)}</blockquote>",
            disable_web_page_preview=True,
        )

    @app.on_message(filters.command("batch") & filters.private)
    async def cmd_batch(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FILE_STORE):
            await message.reply_text(f"<blockquote>⚠ Permission required (<code>MANAGE_FILE_STORE</code>). Your ID: <code>{uid}</code></blockquote>")
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        if len(parts) < 2 or "|" not in parts[1]:
            await message.reply_text(
                "<blockquote>❖ <b>CREATE SEASON BATCH</b></blockquote>\n\n"
                "Usage:\n<code>/batch Anime Name | 1 | 1-12 | 720p</code>\n"
                "(Anime | Season | EpStart-EpEnd | Quality)"
            )
            return
        chunks = [c.strip() for c in parts[1].split("|")]
        if len(chunks) < 4:
            await message.reply_text("Usage: <code>/batch Anime Name | 1 | 1-12 | 720p</code>")
            return
        anime_name = chunks[0]
        try:
            season = int(chunks[1])
            ep_part = chunks[2]
            if "-" in ep_part:
                ep_start, ep_end = (int(x.strip()) for x in ep_part.split("-", 1))
            else:
                ep_start = ep_end = int(ep_part)
            if ep_start > ep_end:
                ep_start, ep_end = ep_end, ep_start
        except ValueError:
            await message.reply_text("<blockquote>❌ Season and episode range must be numeric.</blockquote>")
            return
        quality = chunks[3]
        files = await ctx.repos.file_store.find_for_batch(anime_name, season, ep_start, ep_end, quality)
        if not files:
            await message.reply_text(
                "<blockquote>⚠ No stored files matched that anime/season/episode range/quality.</blockquote>"
            )
            return
        batch = await ctx.repos.file_batches.create(
            anime_name=anime_name,
            season=season,
            ep_start=ep_start,
            ep_end=ep_end,
            quality=quality,
            file_tokens=[f["token"] for f in files],
            created_by=uid,
        )
        link = build_deep_link(ctx.bot_username, batch["token"])
        await message.reply_text(
            "<blockquote>✓ <b>BATCH LINK CREATED</b></blockquote>\n\n"
            f"<blockquote>▸ <b>Title :</b> {esc(batch['title'])}\n"
            f"▸ <b>Files :</b> {len(files)}\n"
            f"▸ <b>Link :</b> {esc(link)}</blockquote>",
            disable_web_page_preview=True,
        )

    @app.on_message(filters.command("files") & filters.private)
    async def cmd_files(_client: Client, message: Message) -> None:
        uid = message.from_user.id if message.from_user else 0
        if not await has_permission(uid, ctx.config.owner_id, ctx.repos, Permission.MANAGE_FILE_STORE):
            await message.reply_text(f"<blockquote>⚠ Permission required (<code>MANAGE_FILE_STORE</code>). Your ID: <code>{uid}</code></blockquote>")
            return
        parts = message.text.split(maxsplit=1) if message.text else []
        query = parts[1].strip() if len(parts) > 1 else ""
        items = await ctx.repos.file_store.search(query, limit=25)
        if not items:
            await message.reply_text("<blockquote>ℹ No matching files in the store.</blockquote>")
            return
        chunk = "<blockquote>❖ <b>FILE STORE</b></blockquote>\n"
        for f in items:
            status = "🟢" if (f.get("available", True) and not f.get("revoked")) else "🔴"
            link = build_deep_link(ctx.bot_username, f["token"])
            entry = (
                f"\n{status} <b>{esc(f['anime_name'][:24])}</b> S{f['season']:02d}E{f['episode']:02d} "
                f"[{esc(f['quality'])}] ({format_bytes(f.get('file_size'))})\n"
                f"   <code>{esc(f['token'])}</code> • {esc(link)}"
            )
            if len(chunk) + len(entry) > 3800:
                await message.reply_text(chunk, disable_web_page_preview=True)
                chunk = entry.lstrip()
            else:
                chunk += entry
        if chunk.strip():
            await message.reply_text(chunk, disable_web_page_preview=True)
