"""Pyrogram Client factory with safe defaults for Render containers."""

from __future__ import annotations

import logging
from pathlib import Path

from pyrogram import Client, utils as pyrogram_utils
from pyrogram.enums import ParseMode

from bot.config import Config

logger = logging.getLogger(__name__)


def _patch_channel_id_limits() -> None:
    """Ensure newer supergroup/channel IDs (-1002... / -1003...) are accepted."""
    try:
        if hasattr(pyrogram_utils, "MIN_CHANNEL_ID"):
            if pyrogram_utils.MIN_CHANNEL_ID > -1009999999999:
                pyrogram_utils.MIN_CHANNEL_ID = -1009999999999
    except Exception:  # pragma: no cover - defensive across forks
        logger.debug("Skipping MIN_CHANNEL_ID patch", exc_info=True)


def create_client(config: Config) -> Client:
    """Create a Pyrogram bot client using in-memory session storage.

    Using an in-memory session prevents SQLite session lock errors on ephemeral
    container platforms such as Render while authenticating instantly with BOT_TOKEN.
    """
    _patch_channel_id_limits()

    workdir: Path = config.temp_dir / "client"
    workdir.mkdir(parents=True, exist_ok=True)

    return Client(
        name="minar_bot",
        api_id=config.api_id,
        api_hash=config.api_hash,
        bot_token=config.bot_token,
        in_memory=True,
        workdir=str(workdir),
        parse_mode=ParseMode.HTML,
        workers=8,
        sleep_threshold=30,
        max_concurrent_transmissions=2,
    )
