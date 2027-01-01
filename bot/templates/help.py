"""MINAR help screen caption and inline buttons."""

from __future__ import annotations

from pyrogram.types import InlineKeyboardMarkup

from bot.utils.formatting import esc, format_handle, handle_to_url, make_button


def render_help_caption(*, powered_by: str = "@ToonFlix_Hindi") -> str:
    safe_powered = esc(format_handle(powered_by, "@ToonFlix_Hindi"))
    return (
        "<blockquote>⬡ ᴜꜱᴇʀ ɢᴜɪᴅᴇ • ʜᴏᴡ ᴛᴏ ᴀᴄᴄᴇꜱꜱ ꜰɪʟᴇꜱ</blockquote>\n\n"
        "<blockquote expandable>"
        f"▸ <b>sᴛᴇᴘ 01</b> : OPEN ANY ANIME POST ON\n"
        f"{safe_powered} AND TAP YOUR QUALITY.\n\n"
        "▸ <b>sᴛᴇᴘ 02</b> : IF THE VAULT GATE APPEARS,\n"
        "COMPLETE THE LISTED CHANNELS.\n\n"
        "▸ <b>sᴛᴇᴘ 03</b> : TAP ↻ TRY AGAIN — YOUR\n"
        "EPISODE OR FULL SEASON DELIVERS.\n\n"
        "▸ <b>sᴛᴇᴘ 04</b> : FORWARD FILES TO YOUR\n"
        "SAVED MESSAGES BEFORE AUTO-DELETE\n"
        "CLEARS THEM.\n\n"
        "◈ <code>/latest</code> — LATEST EPISODES\n"
        "◈ <code>/help</code> — OPEN THIS GUIDE"
        "</blockquote>\n\n"
        "──────────────────\n"
        "<blockquote>≡ NEED ASSISTANCE? JOIN OUR NETWORK.</blockquote>"
    )


def build_help_keyboard(
    *,
    channels_url: str = "https://t.me/ToonFlix_Hindi",
) -> InlineKeyboardMarkup:
    ch_url = handle_to_url(channels_url) or "https://t.me/ToonFlix_Hindi"
    return InlineKeyboardMarkup(
        [
            [
                make_button("◀ HOME", callback_data="nav:home", style="primary"),
                make_button("❖ CHANNELS", url=ch_url, style="success"),
                make_button("✖ CLOSE", callback_data="nav:close", style="danger"),
            ]
        ]
    )
