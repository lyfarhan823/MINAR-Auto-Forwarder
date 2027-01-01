"""Persistent Telegram file-store registration, link generation, and delivery."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import timedelta
from typing import Any, Optional

from pyrogram import Client
from pyrogram.errors import FloodWait, RPCError
from pyrogram.types import Message

from bot.database.models import utc_now
from bot.database.repositories import Repositories
from bot.templates.file_store import render_auto_delete_warning
from bot.utils.formatting import esc

logger = logging.getLogger(__name__)


def build_deep_link(bot_username: str, token: str) -> str:
    username = (bot_username or "").lstrip("@").strip()
    return f"https://t.me/{username}?start={token}"


def extract_media_ids(message: Message) -> tuple[str, str, int, str, str]:
    """Return (file_id, file_unique_id, file_size, filename, media_type)."""
    if message.video:
        m = message.video
        return (
            m.file_id,
            m.file_unique_id,
            int(m.file_size or 0),
            m.file_name or f"video_{message.id}.mp4",
            "video",
        )
    if message.document:
        m = message.document
        return (
            m.file_id,
            m.file_unique_id,
            int(m.file_size or 0),
            m.file_name or f"file_{message.id}.mkv",
            "document",
        )
    raise ValueError("Message does not contain a video or document.")


class FileStoreService:
    """Handles storing, looking up, replacing, revoking, and delivering stored files."""

    def __init__(self, client: Client, repos: Repositories) -> None:
        self.client = client
        self.repos = repos

    async def register_message(
        self,
        storage_message: Message,
        *,
        anime_name: str,
        season: int,
        episode: int,
        quality: str,
        audio: str,
        filename: Optional[str] = None,
        main_post_id: Optional[str] = None,
        token: Optional[str] = None,
    ) -> dict[str, Any]:
        file_id, unique_id, file_size, auto_name, media_type = extract_media_ids(storage_message)
        return await self.repos.file_store.add(
            file_id=file_id,
            file_unique_id=unique_id,
            storage_channel_id=storage_message.chat.id,
            storage_message_id=storage_message.id,
            anime_name=anime_name,
            season=season,
            episode=episode,
            quality=quality,
            audio=audio,
            filename=filename or auto_name,
            file_size=file_size,
            main_post_id=main_post_id,
            media_type=media_type,
            token=token,
        )

    async def deliver_single_file(
        self,
        *,
        user_id: int,
        chat_id: int,
        token: str,
    ) -> tuple[bool, str]:
        """Deliver a stored file to a user and schedule auto-deletion."""
        record = await self.repos.file_store.get_by_token(token)
        if not record or record.get("revoked") or not record.get("available", True):
            return False, (
                "<blockquote>⚠ <b>FILE UNAVAILABLE</b></blockquote>\n\n"
                "<blockquote>This file has been removed or its link was revoked.</blockquote>"
            )

        settings = await self.repos.settings.get_all()
        delete_seconds = int(settings.get("auto_delete_seconds", 600))
        caption_template = settings.get("file_caption_template") or "{filename}"
        filename = record.get("filename") or "episode.mkv"
        caption = self._render_caption(caption_template, record, filename)

        sent_msg = await self._send_stored_record(chat_id, record, caption)
        if sent_msg is None:
            return False, (
                "<blockquote>⚠ <b>FILE UNAVAILABLE</b></blockquote>\n\n"
                "<blockquote>The stored source message could not be retrieved. "
                "Please contact an admin.</blockquote>"
            )

        warning_msg = await self.client.send_message(
            chat_id=chat_id,
            text=render_auto_delete_warning(delete_seconds),
            disable_web_page_preview=True,
        )

        await self.repos.file_store.increment_downloads(token)
        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        expires_at = utc_now() + timedelta(seconds=delete_seconds)
        msg_ids = [sent_msg.id, warning_msg.id]
        await self.repos.delivery_sessions.create(
            session_id=session_id,
            user_id=user_id,
            chat_id=chat_id,
            token=token,
            kind="file",
            delivered_message_ids=[sent_msg.id],
            warning_message_id=warning_msg.id,
            expires_at=expires_at,
        )
        await self.repos.scheduled_deletions.schedule(
            session_id=session_id,
            chat_id=chat_id,
            message_ids=msg_ids,
            token=token,
            kind="file",
            delete_at=expires_at,
        )
        return True, "delivered"

    async def deliver_batch(
        self,
        *,
        user_id: int,
        chat_id: int,
        batch_token: str,
    ) -> tuple[bool, str]:
        """Deliver all files in a season batch sequentially with progress & auto-delete."""
        batch = await self.repos.file_batches.get_by_token(batch_token)
        if not batch or not batch.get("available", True):
            return False, (
                "<blockquote>⚠ <b>BATCH UNAVAILABLE</b></blockquote>\n\n"
                "<blockquote>This batch link is no longer available.</blockquote>"
            )

        tokens: list[str] = list(batch.get("file_tokens") or [])
        if not tokens:
            return False, "<blockquote>⚠ This batch has no files.</blockquote>"

        settings = await self.repos.settings.get_all()
        delete_seconds = int(settings.get("auto_delete_seconds", 600))
        caption_template = settings.get("file_caption_template") or "{filename}"

        status_msg = await self.client.send_message(
            chat_id=chat_id,
            text=(
                f"<blockquote>❖ <b>DISPATCHING BATCH</b></blockquote>\n\n"
                f"<blockquote>▸ {esc(batch.get('title', 'Batch'))}\n"
                f"▸ Delivering <b>0 / {len(tokens)}</b> files...</blockquote>"
            ),
        )

        delivered_ids: list[int] = []
        for idx, file_token in enumerate(tokens, start=1):
            record = await self.repos.file_store.get_by_token(file_token)
            if not record or record.get("revoked") or not record.get("available", True):
                continue
            caption = self._render_caption(
                caption_template, record, record.get("filename") or "episode.mkv"
            )
            sent = await self._send_stored_record(chat_id, record, caption)
            if sent:
                delivered_ids.append(sent.id)
                await self.repos.file_store.increment_downloads(file_token)
            try:
                await self.client.edit_message_text(
                    chat_id=chat_id,
                    message_id=status_msg.id,
                    text=(
                        f"<blockquote>❖ <b>DISPATCHING BATCH</b></blockquote>\n\n"
                        f"<blockquote>▸ {esc(batch.get('title', 'Batch'))}\n"
                        f"▸ Delivered <b>{idx} / {len(tokens)}</b> files...</blockquote>"
                    ),
                )
            except RPCError:
                pass
            await asyncio.sleep(0.8)

        try:
            await self.client.delete_messages(chat_id=chat_id, message_ids=status_msg.id)
        except RPCError:
            pass

        if not delivered_ids:
            return False, (
                "<blockquote>⚠ <b>BATCH UNAVAILABLE</b></blockquote>\n\n"
                "<blockquote>None of the stored files in this batch could be retrieved.</blockquote>"
            )

        warning_msg = await self.client.send_message(
            chat_id=chat_id,
            text=render_auto_delete_warning(delete_seconds),
            disable_web_page_preview=True,
        )

        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        expires_at = utc_now() + timedelta(seconds=delete_seconds)
        await self.repos.delivery_sessions.create(
            session_id=session_id,
            user_id=user_id,
            chat_id=chat_id,
            token=batch_token,
            kind="batch",
            delivered_message_ids=delivered_ids,
            warning_message_id=warning_msg.id,
            expires_at=expires_at,
        )
        await self.repos.scheduled_deletions.schedule(
            session_id=session_id,
            chat_id=chat_id,
            message_ids=[*delivered_ids, warning_msg.id],
            token=batch_token,
            kind="batch",
            delete_at=expires_at,
        )
        return True, "delivered"

    async def _send_stored_record(
        self,
        chat_id: int,
        record: dict[str, Any],
        caption: str,
    ) -> Optional[Message]:
        storage_chat = record.get("storage_channel_id")
        storage_msg_id = record.get("storage_message_id")
        for attempt in range(2):
            try:
                if storage_chat and storage_msg_id:
                    return await self.client.copy_message(
                        chat_id=chat_id,
                        from_chat_id=int(storage_chat),
                        message_id=int(storage_msg_id),
                        caption=caption,
                    )
                if record.get("media_type") == "document":
                    return await self.client.send_document(
                        chat_id=chat_id,
                        document=record["file_id"],
                        caption=caption,
                    )
                return await self.client.send_video(
                    chat_id=chat_id,
                    video=record["file_id"],
                    caption=caption,
                    supports_streaming=True,
                )
            except FloodWait as fw:
                if attempt == 0:
                    await asyncio.sleep(float(fw.value) + 1.0)
                    continue
                return None
            except RPCError as exc:
                logger.warning(
                    "Storage copy failed for token %s: %s", record.get("token"), exc
                )
                return None
        return None

    @staticmethod
    def _render_caption(template: str, record: dict[str, Any], filename: str) -> str:
        try:
            rendered = template.format(
                filename=esc(filename),
                anime=esc(record.get("anime_name", "")),
                season=f"{int(record.get('season', 1)):02d}",
                episode=f"{int(record.get('episode', 1)):02d}",
                quality=esc(record.get("quality", "")),
                audio=esc(record.get("audio", "")),
            )
            return rendered
        except Exception:
            return f"<code>{esc(filename)}</code>"
