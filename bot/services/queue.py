"""Persistent sequential processing queue worker with atomic claim and recovery."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Any, Optional

from pyrogram import Client
from pyrogram.errors import RPCError

from bot.config import Config
from bot.database.models import JobStage
from bot.database.repositories import Repositories
from bot.services.downloader import download_media_with_progress
from bot.services.encoder import (
    QUALITY_HEIGHTS,
    encode_video_with_progress,
    generate_thumbnail,
    probe_media,
    should_skip_encoding,
)
from bot.services.file_store import FileStoreService, build_deep_link
from bot.services.forwarder import forward_to_channel
from bot.services.post_manager import PostManager
from bot.services.progress_tracker import ProgressTracker
from bot.services.uploader import upload_media_with_progress
from bot.templates.progress import (
    build_failed_keyboard,
    render_failed_message,
    render_stage_message,
)
from bot.utils.cleanup import (
    cleanup_job_dir,
    cleanup_stale_job_dirs,
    ensure_job_dir,
    get_free_disk_bytes,
    sanitize_filename,
)
from bot.utils.formatting import esc
from bot.utils.logging import redact_string

logger = logging.getLogger(__name__)


class QueueWorker:
    """Runs queued video jobs strictly sequentially by default to protect server resources."""

    def __init__(
        self,
        client: Client,
        repos: Repositories,
        config: Config,
        file_store_service: FileStoreService,
        post_manager: PostManager,
        *,
        poll_interval: float = 3.0,
    ) -> None:
        self.client = client
        self.repos = repos
        self.config = config
        self.file_store = file_store_service
        self.post_manager = post_manager
        self.poll_interval = poll_interval
        self._task: Optional[asyncio.Task[None]] = None
        self._stop_event = asyncio.Event()
        self._wake_event = asyncio.Event()
        self._active_job_id: Optional[str] = None
        self._cancel_events: dict[str, asyncio.Event] = {}

    @property
    def active_job_id(self) -> Optional[str]:
        return self._active_job_id

    def notify(self) -> None:
        self._wake_event.set()

    def request_cancel(self, job_id: str) -> None:
        ev = self._cancel_events.get(job_id)
        if ev is not None:
            ev.set()

    async def start(self) -> None:
        recovered = await self.repos.jobs.reset_active_to_queued()
        if recovered:
            logger.info("Recovered %d interrupted job(s) back to QUEUED.", recovered)
        removed = cleanup_stale_job_dirs(self.config.temp_dir, active_job_ids=())
        if removed:
            logger.info("Cleaned %d stale temporary job directory(ies) at startup.", removed)

        if self._task is not None and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run_loop(), name="minar-queue-worker")
        logger.info("Sequential queue worker started.")

    async def stop(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._active_job_id:
            self.request_cancel(self._active_job_id)
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        await self.repos.jobs.reset_active_to_queued()
        logger.info("Queue worker stopped gracefully.")

    async def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                settings = await self.repos.settings.get_all()
                if settings.get("queue_paused", False):
                    await self._wait_or_wake()
                    continue

                job = await self.repos.jobs.claim_next()
                if not job:
                    await self._wait_or_wake()
                    continue

                await self._execute_job(job, settings)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Unhandled error inside queue worker loop.")
                await asyncio.sleep(self.poll_interval)

    async def _wait_or_wake(self) -> None:
        self._wake_event.clear()
        try:
            await asyncio.wait_for(self._wake_event.wait(), timeout=self.poll_interval)
        except asyncio.TimeoutError:
            pass

    async def _execute_job(self, job: dict[str, Any], settings: dict[str, Any]) -> None:
        job_id: str = job["job_id"]
        self._active_job_id = job_id
        cancel_event = asyncio.Event()
        self._cancel_events[job_id] = cancel_event

        filename = job.get("filename") or "video.mkv"
        anime_name = job.get("anime_name") or "Unknown Anime"
        season = int(job.get("season", 1))
        episode = int(job.get("episode", 1))
        quality = str(job.get("quality", "720p"))
        audio = str(job.get("audio", "Subbed"))
        dest_channel_id = int(job["destination_channel_id"])
        storage_channel_id = settings.get("file_store_channel_id")
        powered_by = settings.get("powered_by", "@ToonFlix_Hindi")
        owner_username = settings.get("owner_username", "@Farhan_Boy_00")
        ongoing_anime = settings.get("ongoing_anime", "@ToonFlix_Hindi")
        interval = float(settings.get("progress_edit_interval", 4.0))
        min_free_mb = int(settings.get("min_free_disk_mb", 512))
        max_retries = int(settings.get("max_retries", 2))

        tracker = ProgressTracker(
            self.client,
            chat_id=dest_channel_id,
            interval=interval,
            existing_message_id=job.get("progress_message_id"),
        )
        current_stage = JobStage.DOWNLOADING
        job_dir: Optional[Path] = None

        try:
            if not storage_channel_id:
                raise RuntimeError(
                    "File store channel is not configured. Set it in Admin Panel → File Store."
                )

            free_bytes = get_free_disk_bytes(self.config.temp_dir)
            if free_bytes < min_free_mb * 1024 * 1024:
                raise RuntimeError(
                    f"Insufficient temporary disk space ({free_bytes // (1024 * 1024)} MB free, "
                    f"need {min_free_mb} MB)."
                )

            job_dir = ensure_job_dir(self.config.temp_dir, job_id)

            await tracker.start(
                render_stage_message(filename=filename, status="📥 Downloading", detail="Starting download...")
            )
            await self.repos.jobs.update_stage(
                job_id,
                JobStage.DOWNLOADING,
                progress=0.0,
                extra={
                    "progress_chat_id": dest_channel_id,
                    "progress_message_id": tracker.message_id,
                },
            )

            source_msg = await self.client.get_messages(
                chat_id=int(job["source_chat_id"]),
                message_ids=int(job["source_message_id"]),
            )
            if not source_msg or source_msg.empty:
                raise RuntimeError("Source video message no longer exists or is inaccessible.")

            downloaded_path = await download_media_with_progress(
                self.client,
                source_msg,
                job_dir,
                filename=filename,
                tracker=tracker,
                cancel_event=cancel_event,
            )

            if cancel_event.is_set():
                raise asyncio.CancelledError()

            # Inspect media using ffprobe.
            meta = await probe_media(downloaded_path)
            target_qualities: list[str] = list(job.get("target_qualities") or [quality])
            enabled_set = {q.lower() for q in (settings.get("enabled_qualities") or target_qualities)}
            # Keep requested quality if enabled, or fallback to job's own quality.
            run_qualities = [q for q in target_qualities if q.lower() in enabled_set] or [quality]

            result_tokens: list[str] = []
            total_files = len(run_qualities)
            encoded_count = 0

            for target_q in run_qualities:
                if cancel_event.is_set():
                    raise asyncio.CancelledError()

                current_stage = JobStage.ENCODING
                await self.repos.jobs.update_stage(job_id, JobStage.ENCODING, progress=0.0)

                skip_enc = should_skip_encoding(
                    meta,
                    target_q,
                    input_ext=downloaded_path.suffix,
                    direct_forward_if_matched=bool(settings.get("direct_forward_if_matched", True)),
                )
                out_ext = ".mkv" if downloaded_by_ext(downloaded_path) == ".mkv" else downloaded_path.suffix or ".mp4"
                out_name = sanitize_filename(
                    f"[{anime_name}] [S-{season:02d}] [EP-{episode:02d}] [{target_q}] [{audio}]{out_ext}"
                )
                if skip_enc or target_q not in QUALITY_HEIGHTS:
                    output_path = downloaded_path
                    out_name = sanitize_filename(filename)
                    out_meta = meta
                    await tracker.update(
                        render_stage_message(
                            filename=out_name,
                            status="Direct Forwarding",
                            detail=f"Source already matches {target_q}; skipping unnecessary re-encode.",
                        ),
                        force=True,
                    )
                else:
                    output_path = job_dir / f"enc_{target_q}_{out_name}"
                    output_path = await encode_video_with_progress(
                        downloaded_path,
                        output_path,
                        meta,
                        target_q,
                        display_filename=out_name,
                        preset=str(settings.get("encoding_preset", "veryfast")),
                        crf=int(settings.get("encoding_crf", 26)),
                        keep_audio_tracks=bool(settings.get("keep_audio_tracks", True)),
                        keep_subtitle_tracks=bool(settings.get("keep_subtitle_tracks", True)),
                        encoded_count=encoded_count,
                        total_files=total_files,
                        tracker=tracker,
                        cancel_event=cancel_event,
                    )
                    out_meta = await probe_media(output_path)

                encoded_count += 1
                thumb_path = await generate_thumbnail(
                    output_path, job_dir / f"thumb_{target_q}.jpg", duration=out_meta.duration
                )

                # Uploading to private file-store channel.
                current_stage = JobStage.UPLOADING
                await self.repos.jobs.update_stage(job_id, JobStage.UPLOADING, progress=0.0)

                caption_template = settings.get("file_caption_template") or "{filename}"
                try:
                    file_caption = caption_template.format(
                        filename=esc(out_name),
                        anime=esc(anime_name),
                        season=f"{season:02d}",
                        episode=f"{episode:02d}",
                        quality=esc(target_q),
                        audio=esc(audio),
                    )
                except Exception:
                    file_caption = f"<code>{esc(out_name)}</code>"

                stored_msg = await upload_media_with_progress(
                    self.client,
                    chat_id=int(storage_channel_id),
                    file_path=output_path,
                    caption=file_caption,
                    display_filename=out_name,
                    duration=int(out_meta.duration),
                    width=out_meta.width,
                    height=out_meta.height,
                    thumb_path=thumb_path,
                    as_document=(output_path.suffix.lower() == ".mkv"),
                    encoded_count=encoded_count,
                    total_files=total_files,
                    powered_by=powered_by,
                    owner_username=owner_username,
                    ongoing_anime=ongoing_anime,
                    tracker=tracker,
                    cancel_event=cancel_event,
                )

                # Register in MongoDB file_store.
                current_stage = JobStage.STORING
                await self.repos.jobs.update_stage(job_id, JobStage.STORING, progress=95.0)
                record = await self.file_store.register_message(
                    stored_msg,
                    anime_name=anime_name,
                    season=season,
                    episode=episode,
                    quality=target_q,
                    audio=audio,
                    filename=out_name,
                )
                result_tokens.append(record["token"])

                # Forward to mapped anime channel.
                current_stage = JobStage.FORWARDING
                await self.repos.jobs.update_stage(job_id, JobStage.FORWARDING, progress=98.0)
                await forward_to_channel(
                    self.client,
                    source_chat_id=stored_msg.chat.id,
                    source_message_id=stored_msg.id,
                    destination_channel_id=dest_channel_id,
                    caption=file_caption,
                )

                # Update corresponding main channel post quality button.
                linked, _ = await self.post_manager.attach_quality_button(
                    anime_name=anime_name,
                    season=season,
                    episode=episode,
                    quality=target_q,
                    token=record["token"],
                )
                if not linked:
                    link = build_deep_link(self.post_manager.bot_username, record["token"])
                    await self._notify_owner(
                        "<blockquote>ℹ <b>MAIN POST NOT LINKED</b></blockquote>\n\n"
                        f"<blockquote>▸ <b>Anime :</b> {esc(anime_name)}\n"
                        f"▸ <b>Episode :</b> S{season:02d} E{episode:02d} [{esc(target_q)}]\n"
                        f"▸ <b>Link :</b> {esc(link)}\n\n"
                        "No matching main channel post was found. Send a photo banner to publish one "
                        "and automatically attach quality buttons.</blockquote>"
                    )

                # Delete encoded output file right after upload (keep source only if more qualities remain).
                if output_path != downloaded_path:
                    try:
                        output_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                if thumb_path and thumb_path.exists():
                    try:
                        thumb_path.unlink(missing_ok=True)
                    except OSError:
                        pass

            if settings.get("delete_progress_after_done", True):
                await tracker.delete()
            else:
                await tracker.update(
                    render_stage_message(
                        filename=filename,
                        status="✅ Completed",
                        detail=f"Stored & forwarded {len(result_tokens)} quality file(s).",
                    ),
                    force=True,
                )

            await self.repos.jobs.update_stage(
                job_id,
                JobStage.COMPLETED,
                progress=100.0,
                extra={"result_tokens": result_tokens},
            )
            await self.repos.activity_logs.log(
                "JOB_COMPLETED",
                int(job.get("requested_by", self.config.owner_id)),
                f"{anime_name} S{season:02d}E{episode:02d} [{', '.join(run_qualities)}]",
            )
        except asyncio.CancelledError:
            if self._stop_event.is_set():
                # Graceful shutdown: re-queue so it resumes cleanly after restart.
                await self.repos.jobs.update_stage(job_id, JobStage.QUEUED, progress=0.0)
            else:
                await self.repos.jobs.update_stage(
                    job_id, JobStage.CANCELLED, error="Cancelled by admin."
                )
                await tracker.update(
                    render_stage_message(filename=filename, status="✖ Cancelled", detail="Stopped by admin."),
                    force=True,
                )
            if self._stop_event.is_set():
                raise
        except Exception as exc:
            safe_reason = redact_string(str(exc), self.config.masked_secrets)
            logger.error("Job %s failed at %s: %s", job_id, current_stage.value, safe_reason)
            retries = int(job.get("retry_count", 0))
            if retries < max_retries and current_stage in (JobStage.DOWNLOADING, JobStage.UPLOADING):
                await self.repos.jobs.retry_job(job_id)
                logger.info("Scheduled bounded auto-retry %d/%d for %s.", retries + 1, max_retries, job_id)
                return

            await self.repos.jobs.update_stage(
                job_id, JobStage.FAILED, error=safe_reason[:500]
            )
            fail_text = render_failed_message(
                anime_name=anime_name,
                episode=episode,
                quality=quality,
                stage=current_stage.value.title(),
                reason=safe_reason,
                job_id=job_id,
            )
            fail_kb = build_failed_keyboard(job_id)
            await tracker.update(fail_text, reply_markup=fail_kb, force=True)
            await self._notify_owner(fail_text, reply_markup=fail_kb)
        finally:
            self._cancel_events.pop(job_id, None)
            self._active_job_id = None
            if job_dir is not None:
                cleanup_job_dir(self.config.temp_dir, job_id)

    async def _notify_owner(self, text: str, reply_markup: Any = None) -> None:
        try:
            await self.client.send_message(
                chat_id=self.config.owner_id,
                text=text,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        except RPCError as exc:
            logger.warning("Could not notify owner: %s", exc)


def downloaded_by_ext(path: Path) -> str:
    return (path.suffix or "").lower()
