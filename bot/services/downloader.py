"""Asynchronous Telegram media downloader with live progress updates."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Callable, Optional

from pyrogram import Client
from pyrogram.types import Message

from bot.services.progress_tracker import ProgressTracker
from bot.templates.progress import render_downloading_message
from bot.utils.cleanup import sanitize_filename


class DownloadError(RuntimeError):
    """Raised when downloading media from Telegram fails."""


async def download_media_with_progress(
    client: Client,
    message: Message,
    dest_dir: Path,
    *,
    filename: str,
    tracker: Optional[ProgressTracker] = None,
    on_progress: Optional[Callable[[float], None]] = None,
    cancel_event: Optional[asyncio.Event] = None,
) -> Path:
    """Download video/document from a Telegram message with throttled progress edits."""
    safe_name = sanitize_filename(filename)
    target_path = dest_dir / safe_name
    start_ts = time.monotonic()
    loop = asyncio.get_running_loop()

    async def _progress(current: int, total: int) -> None:
        if cancel_event is not None and cancel_event.is_set():
            client.stop_transmission()
            return
        elapsed = max(0.001, time.monotonic() - start_ts)
        speed = current / elapsed if current > 0 else None
        eta = ((total - current) / speed) if (speed and total > current) else (0.0 if total > 0 and current >= total else None)
        pct = (current / total * 100.0) if total > 0 else 0.0
        if on_progress:
            on_progress(pct)
        if tracker is not None:
            text = render_downloading_message(
                filename=filename,
                downloaded_bytes=current,
                total_bytes=total,
                speed_bps=speed,
                elapsed_sec=elapsed,
                eta_sec=eta,
                percentage=pct,
            )
            await tracker.update(text, force=(total > 0 and current >= total))

    def _sync_check_coro(current: int, total: int) -> None:
        # Pyrogram accepts async progress callbacks directly; keep clean reference.
        loop.create_task(_progress(current, total))

    del _sync_check_coro

    try:
        downloaded = await client.download_media(
            message,
            file_name=str(target_path),
            progress=_progress,
        )
    except Exception as exc:
        if cancel_event is not None and cancel_event.is_set():
            raise asyncio.CancelledError("Download cancelled by admin.") from exc
        raise DownloadError(f"Download failed: {exc}") from exc

    if cancel_event is not None and cancel_event.is_set():
        raise asyncio.CancelledError("Download cancelled by admin.")

    if not downloaded:
        raise DownloadError("Telegram returned no file path after download.")

    result = Path(downloaded)
    if not result.exists() or result.stat().st_size == 0:
        raise DownloadError("Downloaded file is missing or empty.")

    return result
