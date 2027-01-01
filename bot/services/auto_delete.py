"""Persistent auto-delete background worker with restart recovery."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from pyrogram import Client
from pyrogram.errors import FloodWait, RPCError

from bot.database.repositories import Repositories
from bot.templates.file_store import (
    build_files_cleared_keyboard,
    render_files_cleared_message,
)

logger = logging.getLogger(__name__)


class AutoDeleteWorker:
    """Polls MongoDB `scheduled_deletions` and cleans up expired delivered messages."""

    def __init__(self, client: Client, repos: Repositories, *, poll_interval: float = 10.0) -> None:
        self.client = client
        self.repos = repos
        self.poll_interval = poll_interval
        self._task: Optional[asyncio.Task[None]] = None
        self._stop_event = asyncio.Event()

    def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="minar-auto-delete")
        logger.info("Auto-delete worker started.")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("Auto-delete worker stopped.")

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                due_items = await self.repos.scheduled_deletions.claim_due()
                for item in due_items:
                    await self._process_item(item)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Error inside auto-delete polling loop.")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_interval)
            except asyncio.TimeoutError:
                pass

    async def _process_item(self, item: dict) -> None:
        chat_id = int(item["chat_id"])
        message_ids = [int(m) for m in item.get("message_ids") or [] if m]
        session_id = item.get("session_id", "")
        token = item.get("token", "")
        kind = item.get("kind", "file")

        deleted_ok = True
        if message_ids:
            try:
                await self.client.delete_messages(chat_id=chat_id, message_ids=message_ids)
            except FloodWait as fw:
                await asyncio.sleep(float(fw.value) + 1.0)
                try:
                    await self.client.delete_messages(chat_id=chat_id, message_ids=message_ids)
                except RPCError:
                    deleted_ok = False
            except RPCError as exc:
                logger.debug("Could not delete expired messages in %s: %s", chat_id, exc)
                deleted_ok = False

        if session_id:
            await self.repos.delivery_sessions.mark_cleared(session_id)

        # Post the "FILES CLEARED" card with "GET FILES AGAIN" so user can re-fetch cleanly.
        if token:
            try:
                await self.client.send_message(
                    chat_id=chat_id,
                    text=render_files_cleared_message(),
                    reply_markup=build_files_cleared_keyboard(token, kind=kind),
                    disable_web_page_preview=True,
                )
            except RPCError as exc:
                logger.debug("Could not send files-cleared notice to %s: %s", chat_id, exc)

        await self.repos.scheduled_deletions.mark_done(
            item["_id"], status="DONE" if deleted_ok else "PARTIAL"
        )
