"""FFprobe inspection and FFmpeg video encoder with real progress parsing."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from bot.database.models import normalize_quality
from bot.services.progress_tracker import ProgressTracker
from bot.templates.progress import render_encoding_message

logger = logging.getLogger(__name__)

# Target output heights by quality label.
QUALITY_HEIGHTS: dict[str, int] = {
    "360p": 360,
    "480p": 480,
    "720p": 720,
    "1080p": 1080,
    "1440p": 1440,
    "2160p": 2160,
}


class EncodingError(RuntimeError):
    """Raised when FFprobe or FFmpeg fails."""


@dataclass(frozen=True, slots=True)
class MediaMetadata:
    duration: float
    width: int
    height: int
    codec: str
    file_size: int
    audio_tracks: int
    subtitle_tracks: int
    pix_fmt: str = ""

    @property
    def quality_label(self) -> str:
        if self.height >= 2000:
            return "2160p"
        if self.height >= 1350:
            return "1440p"
        if self.height >= 950:
            return "1080p"
        if self.height >= 650:
            return "720p"
        if self.height >= 420:
            return "480p"
        if self.height > 0:
            return "360p"
        return "unknown"


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


async def probe_media(file_path: Path) -> MediaMetadata:
    """Inspect a media file using ffprobe with safe argument passing."""
    if not file_path.exists():
        raise EncodingError(f"Media file does not exist: {file_path.name}")
    if shutil.which("ffprobe") is None:
        raise EncodingError("ffprobe is not installed on this host.")

    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(file_path),
    ]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="replace").strip()[:300]
        raise EncodingError(f"ffprobe failed: {err_msg or 'invalid media file'}")

    try:
        payload = json.loads(stdout.decode("utf-8", errors="replace") or "{}")
    except json.JSONDecodeError as exc:
        raise EncodingError("ffprobe returned unreadable metadata.") from exc

    fmt = payload.get("format") or {}
    streams = payload.get("streams") or []

    duration = 0.0
    try:
        duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0

    file_size = 0
    try:
        file_size = int(fmt.get("size") or file_path.stat().st_size)
    except (TypeError, ValueError, OSError):
        file_size = file_path.stat().st_size if file_path.exists() else 0

    width = 0
    height = 0
    codec = ""
    pix_fmt = ""
    audio_tracks = 0
    subtitle_tracks = 0

    for stream in streams:
        codec_type = stream.get("codec_type")
        if codec_type == "video" and height == 0:
            width = int(stream.get("width") or 0)
            height = int(stream.get("height") or 0)
            codec = str(stream.get("codec_name") or "").lower()
            pix_fmt = str(stream.get("pix_fmt") or "").lower()
            if duration <= 0:
                try:
                    duration = float(stream.get("duration") or 0.0)
                except (TypeError, ValueError):
                    pass
        elif codec_type == "audio":
            audio_tracks += 1
        elif codec_type == "subtitle":
            subtitle_tracks += 1

    return MediaMetadata(
        duration=max(0.0, duration),
        width=width,
        height=height,
        codec=codec,
        file_size=file_size,
        audio_tracks=audio_tracks,
        subtitle_tracks=subtitle_tracks,
        pix_fmt=pix_fmt,
    )


def should_skip_encoding(
    meta: MediaMetadata,
    target_quality: str,
    *,
    input_ext: str,
    direct_forward_if_matched: bool = True,
) -> bool:
    """Return True if the source file already satisfies the target quality/format."""
    if not direct_forward_if_matched:
        return False
    norm_q = normalize_quality(target_quality)
    target_h = QUALITY_HEIGHTS.get(norm_q)
    if not target_h:
        return True
    # Do not upscale smaller videos by default.
    if meta.height > 0 and meta.height < target_h:
        return True
    # Already matching height & web/Telegram-friendly codec/container.
    if meta.height > 0 and abs(meta.height - target_h) <= 40:
        if meta.codec in ("h264", "hevc", "h265") and input_ext.lower() in (".mkv", ".mp4"):
            return True
    return False


def parse_ffmpeg_progress_line(line: str, state: dict[str, str]) -> Optional[dict[str, float | int | None]]:
    """Parse key=value lines from `ffmpeg -progress pipe:1`.

    Returns a metrics dict whenever FFmpeg emits a complete `progress=continue|end` block.
    """
    stripped = (line or "").strip()
    if "=" not in stripped:
        return None
    key, value = stripped.split("=", 1)
    key = key.strip()
    value = value.strip()
    state[key] = value
    if key != "progress":
        return None

    out_time_us: Optional[int] = None
    raw_us = state.get("out_time_us") or state.get("out_time_ms")
    if raw_us and raw_us.isdigit():
        out_time_us = int(raw_us)

    total_size: Optional[int] = None
    raw_size = state.get("total_size")
    if raw_size and raw_size.isdigit():
        total_size = int(raw_size)

    return {
        "out_time_sec": (out_time_us / 1_000_000.0) if out_time_us is not None else None,
        "total_size": total_size,
        "done": 1 if value == "end" else 0,
    }


def build_ffmpeg_command(
    input_path: Path,
    output_path: Path,
    target_height: int,
    *,
    preset: str = "veryfast",
    crf: int = 26,
    keep_audio_tracks: bool = True,
    keep_subtitle_tracks: bool = True,
) -> list[str]:
    """Build a safe FFmpeg command preserving aspect ratio, audio, and subtitles."""
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostats",
        "-progress",
        "pipe:1",
        "-i",
        str(input_path),
        "-map",
        "0:v:0",
    ]
    if keep_audio_tracks:
        cmd.extend(["-map", "0:a?"])
    if keep_subtitle_tracks and output_path.suffix.lower() == ".mkv":
        cmd.extend(["-map", "0:s?"])

    # Scale down only if wider/taller; preserve aspect ratio and enforce even dimensions.
    scale_filter = f"scale=-2:'min({int(target_height)},ih)'"
    cmd.extend(
        [
            "-vf",
            scale_filter,
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            str(int(crf)),
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "copy",
        ]
    )
    if keep_subtitle_tracks and output_path.suffix.lower() == ".mkv":
        cmd.extend(["-c:s", "copy"])
    if output_path.suffix.lower() == ".mp4":
        cmd.extend(["-movflags", "+faststart"])
    cmd.append(str(output_path))
    return cmd


async def generate_thumbnail(
    video_path: Path,
    output_path: Path,
    duration: float = 0.0,
) -> Optional[Path]:
    """Extract a clean JPEG thumbnail for Telegram video uploads."""
    if shutil.which("ffmpeg") is None or not video_path.exists():
        return None
    seek = min(10.0, max(0.0, duration * 0.1)) if duration > 0 else 1.0
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{seek:.2f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        "-vf",
        "scale=320:-2",
        "-q:v",
        "4",
        str(output_path),
    ]
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=20.0)
        if proc.returncode == 0 and output_path.exists() and output_path.stat().st_size > 0:
            return output_path
    except Exception:
        logger.debug("Thumbnail extraction skipped for %s", video_path.name, exc_info=True)
    return None


async def encode_video_with_progress(
    input_path: Path,
    output_path: Path,
    meta: MediaMetadata,
    target_quality: str,
    *,
    display_filename: str,
    preset: str = "veryfast",
    crf: int = 26,
    keep_audio_tracks: bool = True,
    keep_subtitle_tracks: bool = True,
    encoded_count: int = 0,
    total_files: int = 1,
    tracker: Optional[ProgressTracker] = None,
    on_progress: Optional[Callable[[float], None]] = None,
    cancel_event: Optional[asyncio.Event] = None,
) -> Path:
    """Encode a video via FFmpeg while editing live progress from real FFmpeg metrics."""
    if shutil.which("ffmpeg") is None:
        raise EncodingError("ffmpeg is not installed on this host.")

    norm_q = normalize_quality(target_quality)
    target_height = QUALITY_HEIGHTS.get(norm_q)
    if not target_height:
        raise EncodingError(f"Unsupported encoding quality: {target_quality}")

    cmd = build_ffmpeg_command(
        input_path,
        output_path,
        target_height,
        preset=preset,
        crf=crf,
        keep_audio_tracks=keep_audio_tracks,
        keep_subtitle_tracks=keep_subtitle_tracks,
    )

    start_ts = time.monotonic()
    state: dict[str, str] = {}
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    try:
        assert proc.stdout is not None
        while True:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(), timeout=5.0)
                except asyncio.TimeoutError:
                    proc.kill()
                raise asyncio.CancelledError("Encoding cancelled by admin.")

            raw_line = await proc.stdout.readline()
            if not raw_line:
                break
            decoded = raw_line.decode("utf-8", errors="replace")
            metrics = parse_ffmpeg_progress_line(decoded, state)
            if not metrics:
                continue

            elapsed = max(0.001, time.monotonic() - start_ts)
            out_sec = metrics["out_time_sec"]
            cur_size = metrics["total_size"]
            is_done = bool(metrics["done"])

            pct = 0.0
            est_total: Optional[int] = None
            eta_sec: Optional[float] = None
            if is_done:
                pct = 100.0
                est_total = cur_size
                eta_sec = 0.0
            elif meta.duration > 0 and out_sec is not None:
                pct = max(0.0, min(99.9, (out_sec / meta.duration) * 100.0))
                if pct > 1.0:
                    if cur_size is not None and cur_size > 0:
                        est_total = int(cur_size / (pct / 100.0))
                    eta_sec = max(0.0, elapsed * ((100.0 - pct) / pct))

            speed_bps = (cur_size / elapsed) if (cur_size is not None and cur_size > 0) else None
            if on_progress:
                on_progress(pct)
            if tracker is not None:
                text = render_encoding_message(
                    filename=display_filename,
                    percentage=pct,
                    current_size_bytes=cur_size,
                    estimated_total_bytes=est_total,
                    speed_bps=speed_bps,
                    elapsed_sec=elapsed,
                    eta_sec=eta_sec,
                    encoded_count=encoded_count,
                    total_files=total_files,
                )
                await tracker.update(text, force=is_done)

        stderr_bytes = await proc.stderr.read() if proc.stderr else b""
        return_code = await proc.wait()
        if return_code != 0:
            err = stderr_bytes.decode("utf-8", errors="replace").strip()[:300]
            raise EncodingError(f"FFmpeg exited with code {return_code}: {err or 'encoding failed'}")

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise EncodingError("FFmpeg produced an empty or missing output file.")
        return output_path
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
