"""MINAR welcome screen caption and inline buttons."""

from __future__ import annotations

from pyrogram.types import InlineKeyboardMarkup

from bot.utils.formatting import esc, format_handle, handle_to_url, make_button


def render_start_caption(
    user_name: str,
    *,
    powered_by: str = "@ToonFlix_Hindi",
    brand: str = "MINAR",
) -> str:
    safe_name = esc(user_name or "Friend")
    safe_powered = esc(format_handle(powered_by, "@ToonFlix_Hindi"))
    safe_brand = esc(brand or "MINAR")
    return (
        f"<blockquote>❖ ᴍɪɴᴀʀ • ᴠᴀᴜʟᴛ ɴᴏᴅᴇ</blockquote>\n\n"
        f"<blockquote>"
        f"◈ ᴡᴇʟᴄᴏᴍᴇ, <b>{safe_name}</b>\n\n"
        f"◈ ʜɪɢʜ-ꜱᴘᴇᴇᴅ ᴇᴘɪꜱᴏᴅᴇ &amp; ꜰᴜʟʟ-ꜱᴇᴀꜱᴏɴ\n"
        f"ᴀᴜᴛᴏ-ᴅɪꜱᴘᴀᴛᴄʜ ᴇɴɢɪɴᴇ.\n\n"
        f"◈ ꜱᴇʟᴇᴄᴛ ᴀ ᴍᴏᴅᴜʟᴇ ʙᴇʟᴏᴡ ᴛᴏ ʙʀᴏᴡꜱᴇ."
        f"</blockquote>\n\n"
        f"──────────────────\n"
        f"<blockquote>≡ ꜱᴛᴀᴛᴜꜱ : ◉ ᴏɴʟɪɴᴇ • {safe_powered}</blockquote>"
    )


def build_start_keyboard(
    *,
    channels_url: str = "https://t.me/ToonFlix_Hindi",
    network_url: str = "https://t.me/ToonFlix_Hindi",
    is_admin_user: bool = False,
) -> InlineKeyboardMarkup:
    ch_url = handle_to_url(channels_url) or "https://t.me/ToonFlix_Hindi"
    net_url = handle_to_url(network_url) or ch_url
    rows = [
        [make_button("❖ INDEX VAULT", callback_data="nav:index", style="primary")],
        [
            make_button("◈ ABOUT", callback_data="nav:about"),
            make_button("⬡ HELP", callback_data="nav:help"),
        ],
        [
            make_button("▸ CHANNELS", url=ch_url, style="success"),
            make_button("▸ NETWORK", url=net_url, style="primary"),
        ],
    ]
    if is_admin_user:
        rows.append([make_button("❖ ADMIN PANEL", callback_data="adm:menu", style="danger")])
    return InlineKeyboardMarkup(rows)
