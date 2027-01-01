"""Main channel post caption template and dynamic quality button builder."""

from __future__ import annotations

from typing import Optional

from pyrogram.types import InlineKeyboardMarkup

from bot.database.models import quality_sort_key
from bot.utils.formatting import (
    esc,
    format_handle,
    format_quality_button_label,
    make_button,
    to_small_caps,
)


def format_qualities_line(qualities: list[str], extra_note: str = "") -> str:
    if not qualities:
        base = "480ᴘ | 720ᴘ | 1080ᴘ | 4ᴋ"
    else:
        ordered = sorted(set(q.strip().lower() for q in qualities if q.strip()), key=quality_sort_key)
        base = " | ".join(
            "4ᴋ" if q in ("2160p", "4k") else to_small_caps(q) for q in ordered
        )
    if extra_note:
        return f"{base} {extra_note.strip()}"
    return base


def render_main_post_caption(
    *,
    title: str,
    season: int,
    episode: int,
    qualities: Optional[list[str]] = None,
    audio: str = "Hindi [Eng Sub]",
    powered_by: str = "@ToonFlix_Hindi",
    template: Optional[str] = None,
    quality_note: str = "",
) -> str:
    safe_title = esc(title)
    safe_season = f"{int(season):02d}"
    safe_episode = f"{int(episode):02d}"
    safe_qualities = esc(format_qualities_line(qualities or [], extra_note=quality_note))
    safe_audio = esc(audio or "Hindi [Eng Sub]")
    safe_powered = esc(format_handle(powered_by, "@ToonFlix_Hindi"))

    if template:
        try:
            return template.format(
                title=safe_title,
                season=safe_season,
                episode=safe_episode,
                qualities=safe_qualities,
                audio=safe_audio,
                powered_by=safe_powered,
            )
        except Exception:
            pass

    return (
        f"<blockquote>❖ {safe_title}</blockquote>\n"
        "──────────────────\n"
        f"▸ <b>sᴇᴀsᴏɴ</b> : {safe_season}\n"
        f"▸ <b>ᴇᴘɪsᴏᴅᴇ</b> : {safe_episode} [ᴀᴅᴅᴇᴅ]\n"
        f"▸ <b>ǫᴜᴀʟɪᴛʏ</b> : {safe_qualities}\n"
        f"▸ <b>ᴀᴜᴅɪᴏ</b> : {safe_audio}\n"
        "──────────────────\n"
        f"<blockquote>≡ ᴘᴏᴡᴇʀᴇᴅ ʙʏ {safe_powered}</blockquote>"
    )


def build_quality_buttons(
    qualities_map: dict[str, str],
    bot_username: str,
    *,
    columns: int = 2,
) -> Optional[InlineKeyboardMarkup]:
    """Build 2-per-row deep-link buttons using exact bold Unicode quality labels.

    `qualities_map` maps normalized quality strings (e.g. "480p") to file tokens.
    """
    if not qualities_map:
        return None
    username = (bot_username or "").lstrip("@").strip()
    if not username:
        return None

    ordered = sorted(qualities_map.items(), key=lambda item: quality_sort_key(item[0]))
    buttons = [
        make_button(
            format_quality_button_label(q),
            url=f"https://t.me/{username}?start={token}",
        )
        for q, token in ordered
        if token
    ]
    if not buttons:
        return None

    rows = [buttons[i : i + columns] for i in range(0, len(buttons), columns)]
    return InlineKeyboardMarkup(rows)
