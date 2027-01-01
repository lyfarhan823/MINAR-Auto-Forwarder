"""MINAR about screen caption and inline buttons."""

from __future__ import annotations

from pyrogram.types import InlineKeyboardMarkup

from bot.utils.formatting import esc, format_handle, make_button


def render_about_caption(
    *,
    network_name: str = "ToonFlix Hindi",
    owner_username: str = "@Farhan_Boy_00",
    brand: str = "MINAR",
) -> str:
    safe_network = esc(network_name or "ToonFlix Hindi")
    safe_owner = esc(format_handle(owner_username, "@Farhan_Boy_00"))
    safe_brand = esc(brand or "MINAR")
    return (
        f"<blockquote>◈ sʏsᴛᴇᴍ ɪɴᴛᴇʟ • <b>{safe_brand}</b></blockquote>\n\n"
        "<blockquote>"
        f"▸ <b>ɴᴇᴛᴡᴏʀᴋ</b> : {safe_network}\n"
        "▸ <b>ᴄᴏʀᴇ</b> : Python 3 • Asyncio\n"
        "▸ <b>ᴅᴇʟɪᴠᴇʀʏ</b> : Telegram File Store\n"
        "▸ <b>ǫᴜᴀʟɪᴛɪᴇs</b> : 480p • 720p • 1080p • 4K\n"
        "▸ <b>ᴅᴀᴛᴀʙᴀꜱᴇ</b> : MongoDB\n"
        f"▸ <b>ᴏᴡɴᴇʀ</b> : {safe_owner}"
        "</blockquote>\n\n"
        "──────────────────\n"
        "<blockquote>≡ BUILT FOR AUTOMATIC ANIME DELIVERY.</blockquote>"
    )


def build_about_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("◀ HOME", callback_data="nav:home", style="primary"),
                make_button("⬡ HELP", callback_data="nav:help", style="success"),
                make_button("✖ CLOSE", callback_data="nav:close", style="danger"),
            ]
        ]
    )
