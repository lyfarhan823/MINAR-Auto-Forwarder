"""Telegram video uploader with throttled live progress and system load stats."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Callable, Optional

from pyrogram import Client
from pyrogram.errors import FloodWait
from pyrogram.types import Message

from bot.services.progress_tracker import ProgressTracker
from bot.services.system_monitor import get_system_stats
from bot.templates.progress import render_uploading_message


class UploadError(RuntimeError):
    """Raised when uploading a processed file to Telegram fails."""


async def upload_media_with_progress(
    client: Client,
    chat_id: int,
    file_path: Path,
    *,
    caption: str,
    display_filename: str,
    duration: int = 0,
    width: int = 0,
    height: int = 0,
    thumb_path: Optional[Path] = None,
    as_document: bool = False,
    encoded_count: int = 1,
    total_files: int = 1,
    powered_by: str = "@ToonFlix_Hindi",
    owner_username: str = "@Farhan_Boy_00",
    ongoing_anime: str = "@ToonFlix_Hindi",
    tracker: Optional[ProgressTracker] = None,
    on_progress: Optional[Callable[[float], None]] = None,
    cancel_event: Optional[asyncio.Event] = None,
) -> Message:
    """Upload a video/document to Telegram with live progress and server metrics."""
    if not file_path.exists():
        raise UploadError(f"Output file does not exist: {file_path.name}")

    start_ts = time.monotonic()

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
            text = render_uploading_message(
                filename=display_filename,
                uploaded_bytes=current,
                total_bytes=total,
                speed_bps=speed,
                elapsed_sec=elapsed,
                eta_sec=eta,
                encoded_count=encoded_count,
                total_files=total_files,
                sys_stats=get_system_stats(),
                powered_by=powered_by,
                owner_username=owner_username,
                ongoing_anime=ongoing_anime,
                percentage=pct,
            )
            await tracker.update(text, force=(total > 0 and current >= total))

    thumb = str(thumb_path) if (thumb_path and thumb_path.exists()) else None

    for attempt in range(2):
        try:
            if as_document:
                return await client.send_document(
                    chat_id=int(chat_id),
                    document=str(file_path),
                    caption=caption,
                    thumb=thumb,
                    file_name=display_filename,
                    force_document=True,
                    progress=_progress,
                )
            return await client.send_video(
                chat_id=int(chat_id),
                video=str(file_path),
                caption=caption,
                duration=int(duration or 0),
                width=int(width or 0),
                height=int(height or 0),
                thumb=thumb,
                file_name=display_filename,
                supports_streaming=True,
                progress=_progress,
            )
        except FloodWait as fw:
            if attempt == 0:
                await asyncio.sleep(float(fw.value) + 1.0)
                continue
            raise UploadError(f"Telegram FloodWait exceeded ({fw.value}s).") from fw
        except Exception as exc:
            if cancel_event is not None and cancel_event.is_set():
                raise asyncio.CancelledError("Upload cancelled by admin.") from exc
            raise UploadError(f"Upload failed: {exc}") from exc

    raise UploadError("Upload failed after retry.")
