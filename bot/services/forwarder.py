"""Forwards/copies completed videos to mapped anime channels."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from pyrogram import Client
from pyrogram.errors import FloodWait, RPCError
from pyrogram.types import Message

logger = logging.getLogger(__name__)


async def forward_to_channel(
    client: Client,
    *,
    source_chat_id: int,
    source_message_id: int,
    destination_channel_id: int,
    caption: Optional[str] = None,
) -> Optional[Message]:
    """Copy a stored/completed message to the destination anime channel without forward tag."""
    for attempt in range(2):
        try:
            kwargs: dict = {
                "chat_id": int(destination_channel_id),
                "from_chat_id": int(source_chat_id),
                "message_id": int(source_message_id),
            }
            if caption is not None:
                kwargs["caption"] = caption
            return await client.copy_message(**kwargs)
        except FloodWait as fw:
            if attempt == 0:
                await asyncio.sleep(float(fw.value) + 1.0)
                continue
            raise
        except RPCError as exc:
            logger.error(
                "Failed to copy message %s/%s to %s: %s",
                source_chat_id,
                source_message_id,
                destination_channel_id,
                exc,
            )
            raise
    return None
