"""File delivery, auto-delete warning, files cleared, force-sub, and stats templates."""

from __future__ import annotations

from typing import Optional

from pyrogram.types import InlineKeyboardMarkup

from bot.services.system_monitor import SystemStats
from bot.utils.formatting import esc, make_button
from bot.utils.progress import format_bytes, format_duration


def render_auto_delete_warning(delete_seconds: int) -> str:
    minutes = max(1, round(delete_seconds / 60)) if delete_seconds >= 60 else None
    duration_text = f"{minutes} MINUTES" if minutes else f"{delete_seconds} SECONDS"
    return (
        "<blockquote>⚠ <b>ᴄᴏᴘʏʀɪɢʜᴛ sʜɪᴇʟᴅ • ᴀᴜᴛᴏ-ᴄʟᴇᴀɴ</b></blockquote>\n\n"
        "<blockquote>"
        "◈ YOUR FILES WILL BE AUTO-DELETED IN\n"
        f"<b>{duration_text}.</b>\n\n"
        "◈ FORWARD THEM TO <b>SAVED MESSAGES</b>\n"
        "TO KEEP PERMANENT ACCESS."
        "</blockquote>"
    )


def render_files_cleared_message() -> str:
    return (
        "<blockquote>⌛ <b>𝗙𝗜𝗟𝗘𝗦 𝗖𝗟𝗘𝗔𝗥𝗘𝗗</b></blockquote>\n\n"
        "<blockquote>"
        "◈ PREVIOUS FILES WERE REMOVED FOR\n"
        "COPYRIGHT SAFETY.\n\n"
        "◈ TAP <b>↻ GET FILES AGAIN</b> BELOW TO\n"
        "RE-FETCH INSTANTLY."
        "</blockquote>"
    )


def build_files_cleared_keyboard(token: str, kind: str = "file") -> InlineKeyboardMarkup:
    prefix = "b" if kind == "batch" else "f"
    return InlineKeyboardMarkup(
        [
            [
                make_button(
                    "↻ GET FILES AGAIN",
                    callback_data=f"re:{prefix}:{token}",
                    style="primary",
                ),
                make_button(
                    "✖ CLOSE",
                    callback_data="nav:close",
                    style="danger",
                ),
            ]
        ]
    )


def render_force_sub_message(user_name: str) -> str:
    safe_name = esc(user_name or "USER")
    return (
        f"<blockquote>» ʜᴇʏ <b>{safe_name}</b> ×</blockquote>\n\n"
        "<blockquote>"
        "<b>YOUR FILE IS READY ‼️</b>\n\n"
        "LOOKS LIKE YOU HAVEN'T SUBSCRIBED\n"
        "TO OUR CHANNELS YET.\n\n"
        "SUBSCRIBE NOW TO GET YOUR FILES."
        "</blockquote>"
    )


def build_force_sub_keyboard(
    missing_channels: list[dict],
    token: str,
    kind: str = "file",
) -> InlineKeyboardMarkup:
    prefix = "b" if kind == "batch" else "f"
    rows = []
    for ch in missing_channels:
        label = ch.get("button_label") or ch.get("name") or "Channel"
        link = ch.get("invite_link") or ""
        if link:
            rows.append([make_button(f"▸ {label}", url=link)])
    rows.append(
        [
            make_button(
                "♻ JOINED CLICK HERE",
                callback_data=f"fs:{prefix}:{token}",
                style="success",
            )
        ]
    )
    return InlineKeyboardMarkup(rows)


def render_anime_channel_saved(
    *,
    anime_name: str,
    channel_title: str,
    active: bool = True,
    aliases: Optional[list[str]] = None,
) -> str:
    status = "Active" if active else "Disabled"
    alias_line = f"\n▸ <b>Aliases :</b> {esc(', '.join(aliases))}" if aliases else ""
    return (
        "<blockquote>✓ <b>ANIME CHANNEL SAVED</b></blockquote>\n\n"
        "<blockquote>"
        f"▸ <b>Anime :</b> {esc(anime_name)}\n"
        f"▸ <b>Channel :</b> {esc(channel_title)}\n"
        f"▸ <b>Status :</b> {status}"
        f"{alias_line}"
        "</blockquote>"
    )


def render_statistics_dashboard(
    *,
    total_users: int,
    anime_channels: int,
    stored_files: int,
    total_episodes: int,
    completed_jobs: int,
    failed_jobs: int,
    pending_jobs: int,
    active_job_status: str,
    sys_stats: SystemStats,
) -> str:
    return (
        "<blockquote>❖ <b>MINAR • SYSTEM STATISTICS</b></blockquote>\n\n"
        "<blockquote>"
        f"▸ <b>Total Users :</b> {total_users}\n"
        f"▸ <b>Anime Channels :</b> {anime_channels}\n"
        f"▸ <b>Stored Files :</b> {stored_files}\n"
        f"▸ <b>Total Episodes :</b> {total_episodes}\n"
        f"▸ <b>Completed Jobs :</b> {completed_jobs}\n"
        f"▸ <b>Failed Jobs :</b> {failed_jobs}\n"
        f"▸ <b>Pending Jobs :</b> {pending_jobs}\n"
        f"▸ <b>Active Job :</b> {esc(active_job_status)}"
        "</blockquote>\n\n"
        "<blockquote>"
        f"▸ <b>RAM :</b> {format_bytes(sys_stats.ram_used)} / {format_bytes(sys_stats.ram_total)} ({sys_stats.ram_percent:.1f}%)\n"
        f"▸ <b>CPU :</b> {sys_stats.cpu_percent:.1f}%\n"
        f"▸ <b>Disk :</b> {format_bytes(sys_stats.disk_used)} / {format_bytes(sys_stats.disk_total)}\n"
        f"▸ <b>Uptime :</b> {format_duration(sys_stats.uptime_seconds)}"
        "</blockquote>"
    )
