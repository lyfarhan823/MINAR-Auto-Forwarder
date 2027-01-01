"""Live processing progress HTML templates matching MINAR design specs."""

from __future__ import annotations

from typing import Optional

from pyrogram.types import InlineKeyboardMarkup

from bot.services.system_monitor import SystemStats
from bot.utils.formatting import esc, format_handle, make_button
from bot.utils.progress import (
    build_progress_bar,
    format_bytes,
    format_duration,
    format_percentage,
    format_speed,
)


def _footer_block(
    *,
    powered_by: str = "@ToonFlix_Hindi",
    owner_username: str = "@Farhan_Boy_00",
    ongoing_anime: str = "@ToonFlix_Hindi",
) -> str:
    return (
        f"<blockquote>"
        f"<b>Powered By</b> {esc(format_handle(powered_by, '@ToonFlix_Hindi'))}\n"
        f"<b>Owner:</b> {esc(format_handle(owner_username, '@Farhan_Boy_00'))}\n"
        f"<b>Ongoing Anime:</b> {esc(format_handle(ongoing_anime, '@ToonFlix_Hindi'))}"
        f"</blockquote>"
    )


def render_downloading_message(
    *,
    filename: str,
    downloaded_bytes: int,
    total_bytes: int,
    speed_bps: Optional[float],
    elapsed_sec: float,
    eta_sec: Optional[float],
    percentage: Optional[float] = None,
) -> str:
    if percentage is None:
        percentage = (downloaded_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0
    bar = build_progress_bar(percentage)
    pct_str = format_percentage(percentage)
    cur_str = format_bytes(downloaded_bytes)
    tot_str = format_bytes(total_bytes) if total_bytes > 0 else "N/A"
    return (
        f"<blockquote>‣ <b>Anime Name :</b> <i>{esc(filename)}</i></blockquote>\n\n"
        f"<blockquote>‣ <b>Status :</b> <i>📥 Downloading</i>\n\n"
        f"<code>{bar}</code> <b>{pct_str}</b></blockquote>\n\n"
        f"<blockquote>"
        f"‣ <b>Downloaded :</b> {cur_str} / {tot_str}\n"
        f"‣ <b>Speed :</b> {format_speed(speed_bps)}\n"
        f"‣ <b>Elapsed :</b> {format_duration(elapsed_sec)}\n"
        f"‣ <b>Remaining :</b> {format_duration(eta_sec)}"
        f"</blockquote>"
    )


def render_encoding_message(
    *,
    filename: str,
    percentage: float,
    current_size_bytes: Optional[int],
    estimated_total_bytes: Optional[int],
    speed_bps: Optional[float],
    elapsed_sec: float,
    eta_sec: Optional[float],
    encoded_count: int,
    total_files: int,
) -> str:
    bar = build_progress_bar(percentage)
    pct_str = format_percentage(percentage)
    cur_str = format_bytes(current_size_bytes) if current_size_bytes is not None else "N/A"
    if estimated_total_bytes is not None and estimated_total_bytes > 0:
        size_line = f"{cur_str} out of ~ {format_bytes(estimated_total_bytes)}"
    else:
        size_line = f"{cur_str} out of ~ N/A"
    return (
        f"<blockquote>‣ <b>Anime Name :</b> <i>{esc(filename)}</i></blockquote>\n\n"
        f"<blockquote>‣ <b>Status :</b> <i>Encoding</i>\n"
        f"<code>{bar}</code> <b>{pct_str}</b></blockquote>\n\n"
        f"<blockquote>"
        f"   ‣ <b>Size :</b> {size_line}\n"
        f"   ‣ <b>Speed :</b> {format_speed(speed_bps)}\n"
        f"   ‣ <b>Time Took :</b> {format_duration(elapsed_sec, verbose=True)}\n"
        f"   ‣ <b>Time Left :</b> {format_duration(eta_sec)}"
        f"</blockquote>\n\n"
        f"<blockquote>‣ <b>File(s) Encoded:</b> {encoded_count} / {total_files}</blockquote>"
    )


def render_uploading_message(
    *,
    filename: str,
    uploaded_bytes: int,
    total_bytes: int,
    speed_bps: Optional[float],
    elapsed_sec: float,
    eta_sec: Optional[float],
    encoded_count: int,
    total_files: int,
    sys_stats: SystemStats,
    powered_by: str = "@ToonFlix_Hindi",
    owner_username: str = "@Farhan_Boy_00",
    ongoing_anime: str = "@ToonFlix_Hindi",
    percentage: Optional[float] = None,
) -> str:
    if percentage is None:
        percentage = (uploaded_bytes / total_bytes * 100.0) if total_bytes > 0 else 0.0
    bar = build_progress_bar(percentage)
    pct_str = format_percentage(percentage)
    cur_str = format_bytes(uploaded_bytes)
    tot_str = format_bytes(total_bytes) if total_bytes > 0 else "N/A"
    return (
        f"<blockquote>‣ <b>Anime Name :</b> <i>{esc(filename)}</i></blockquote>\n\n"
        f"<blockquote>‣ <b>Status :</b> <i>Uploading</i>\n"
        f"<code>{bar}</code> <b>{pct_str}</b></blockquote>\n\n"
        f"<blockquote>"
        f"‣ <b>Uploaded :</b> {cur_str} / {tot_str}\n"
        f"‣ <b>Speed :</b> {format_speed(speed_bps)}\n"
        f"‣ <b>Elapsed :</b> {format_duration(elapsed_sec)}\n"
        f"‣ <b>Remaining :</b> {format_duration(eta_sec)}"
        f"</blockquote>\n\n"
        f"<blockquote>‣ <b>Encoded File(s):</b> {encoded_count} / {total_files}</blockquote>\n\n"
        f"<blockquote>"
        f"‣ <b>System Load :</b> 🧠 ʀᴀᴍ: {format_bytes(sys_stats.ram_used)} / "
        f"{format_bytes(sys_stats.ram_total)} ({sys_stats.ram_percent:.1f}%)\n"
        f"💻 ᴄᴘᴜ: {sys_stats.cpu_percent:.1f}%\n"
        f"💾 ᴅɪsᴋ: {format_bytes(sys_stats.disk_free)} free"
        f"</blockquote>\n\n"
        + _footer_block(
            powered_by=powered_by,
            owner_username=owner_username,
            ongoing_anime=ongoing_anime,
        )
    )


def render_stage_message(
    *,
    filename: str,
    status: str,
    detail: str = "",
) -> str:
    extra = f"\n▸ {esc(detail)}" if detail else ""
    return (
        f"<blockquote>‣ <b>Anime Name :</b> <i>{esc(filename)}</i></blockquote>\n\n"
        f"<blockquote>‣ <b>Status :</b> <i>{esc(status)}</i>{extra}</blockquote>"
    )


def render_failed_message(
    *,
    anime_name: str,
    episode: int,
    quality: str,
    stage: str,
    reason: str,
    job_id: Optional[str] = None,
) -> str:
    job_line = f"\n▸ <b>Job ID :</b> <code>{esc(job_id)}</code>" if job_id else ""
    return (
        "<blockquote>❌ <b>PROCESSING FAILED</b></blockquote>\n\n"
        "<blockquote>"
        f"▸ <b>Anime :</b> {esc(anime_name)}\n"
        f"▸ <b>Episode :</b> {episode:02d}\n"
        f"▸ <b>Quality :</b> {esc(quality)}\n"
        f"▸ <b>Stage :</b> {esc(stage)}\n"
        f"▸ <b>Reason :</b> {esc(reason[:280])}"
        f"{job_line}"
        "</blockquote>"
    )


def build_failed_keyboard(job_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("↻ RETRY", callback_data=f"job:retry:{job_id}", style="primary"),
                make_button("✖ CANCEL", callback_data=f"job:cancel:{job_id}", style="danger"),
            ]
        ]
    )
