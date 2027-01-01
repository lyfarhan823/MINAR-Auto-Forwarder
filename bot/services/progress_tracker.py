"""Throttled single-message live progress editor respecting Telegram flood limits."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from pyrogram import Client
from pyrogram.errors import FloodWait, MessageIdInvalid, MessageNotModified, RPCError
from pyrogram.types import InlineKeyboardMarkup, Message

logger = logging.getLogger(__name__)


class ProgressTracker:
    """Sends one progress message per job and edits it cleanly at controlled intervals."""

    def __init__(
        self,
        client: Client,
        chat_id: int,
        *,
        interval: float = 4.0,
        existing_message_id: Optional[int] = None,
    ) -> None:
        self.client = client
        self.chat_id = int(chat_id)
        self.interval = max(3.0, float(interval))
        self.message_id: Optional[int] = existing_message_id
        self._last_edit_ts: float = 0.0
        self._last_text: str = ""
        self._lock = asyncio.Lock()

    async def start(self, text: str, reply_markup: Optional[InlineKeyboardMarkup] = None) -> Optional[Message]:
        async with self._lock:
            if self.message_id is not None:
                await self._edit_locked(text, reply_markup=reply_markup, force=True)
                return None
            try:
                msg = await self.client.send_message(
                    chat_id=self.chat_id,
                    text=text,
                    reply_markup=reply_markup,
                    disable_web_page_preview=True,
                )
                self.message_id = msg.id
                self._last_text = text
                self._last_edit_ts = time.monotonic()
                return msg
            except FloodWait as fw:
                await asyncio.sleep(float(fw.value) + 1.0)
                msg = await self.client.send_message(
                    chat_id=self.chat_id,
                    text=text,
                    reply_markup=reply_markup,
                    disable_web_page_preview=True,
                )
                self.message_id = msg.id
                self._last_text = text
                self._last_edit_ts = time.monotonic()
                return msg
            except RPCError as exc:
                logger.warning("Failed to send initial progress message to %s: %s", self.chat_id, exc)
                return None

    async def update(
        self,
        text: str,
        *,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
        force: bool = False,
    ) -> None:
        async with self._lock:
            await self._edit_locked(text, reply_markup=reply_markup, force=force)

    async def _edit_locked(
        self,
        text: str,
        *,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
        force: bool = False,
    ) -> None:
        now = time.monotonic()
        if not force and (now - self._last_edit_ts) < self.interval:
            return
        if text == self._last_text and reply_markup is None:
            return
        if self.message_id is None:
            await self._send_fallback(text, reply_markup=reply_markup)
            return
        try:
            await self.client.edit_message_text(
                chat_id=self.chat_id,
                message_id=self.message_id,
                text=text,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
            self._last_text = text
            self._last_edit_ts = time.monotonic()
        except MessageNotModified:
            self._last_edit_ts = time.monotonic()
        except FloodWait as fw:
            logger.debug("FloodWait during progress edit: sleeping %.1fs", float(fw.value))
            self._last_edit_ts = time.monotonic() + float(fw.value)
        except MessageIdInvalid:
            self.message_id = None
            await self._send_fallback(text, reply_markup=reply_markup)
        except RPCError as exc:
            if reply_markup is not None and "STYLE" in str(exc).upper():
                from bot.utils.formatting import strip_button_styles

                try:
                    await self.client.edit_message_text(
                        chat_id=self.chat_id,
                        message_id=self.message_id,
                        text=text,
                        reply_markup=strip_button_styles(reply_markup),
                        disable_web_page_preview=True,
                    )
                    self._last_text = text
                    self._last_edit_ts = time.monotonic()
                    return
                except RPCError:
                    pass
            logger.debug("Progress edit ignored (%s): %s", self.chat_id, exc)

    async def _send_fallback(
        self,
        text: str,
        *,
        reply_markup: Optional[InlineKeyboardMarkup] = None,
    ) -> None:
        try:
            msg = await self.client.send_message(
                chat_id=self.chat_id,
                text=text,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
            self.message_id = msg.id
            self._last_text = text
            self._last_edit_ts = time.monotonic()
        except RPCError as exc:
            if reply_markup is not None and "STYLE" in str(exc).upper():
                from bot.utils.formatting import strip_button_styles

                try:
                    msg = await self.client.send_message(
                        chat_id=self.chat_id,
                        text=text,
                        reply_markup=strip_button_styles(reply_markup),
                        disable_web_page_preview=True,
                    )
                    self.message_id = msg.id
                    self._last_text = text
                    self._last_edit_ts = time.monotonic()
                except RPCError:
                    pass

    async def delete(self) -> None:
        if self.message_id is None:
            return
        try:
            await self.client.delete_messages(chat_id=self.chat_id, message_ids=self.message_id)
            self.message_id = None
        except RPCError:
            pass
