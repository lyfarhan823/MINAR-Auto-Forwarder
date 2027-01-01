"""HTML escaping, Unicode styling, and compatible InlineKeyboardButton builder."""

from __future__ import annotations

import html
import inspect
from typing import Any, Optional

from pyrogram.types import InlineKeyboardButton

# Exact bold-serif/bold-sans Unicode labels for quality buttons as requested.
QUALITY_BUTTON_LABELS: dict[str, str] = {
    "360p": "𝟯𝟲𝟬𝗽",
    "480p": "𝟰𝟴𝟬𝗽",
    "720p": "𝟳𝟮𝟬𝗽",
    "1080p": "𝟭𝟬𝟴𝟬𝗽",
    "1440p": "𝟭𝟰𝟰𝟬𝗽",
    "2160p": "𝟮𝟭𝟲𝟬𝗽",
    "4k": "𝟮𝟭𝟲𝟬𝗽",
}

_BOLD_DIGITS = str.maketrans("0123456789", "𝟬𝟭𝟮𝟯𝟰𝟱𝟲𝟳𝟴𝟵")
_BOLD_LOWER = str.maketrans(
    "abcdefghijklmnopqrstuvwxyz",
    "𝗮𝗯𝗰𝗱𝗲𝗳𝗴𝗵𝗶𝗷𝗸𝗹𝗺𝗻𝗼𝗽𝗾𝗿𝘀𝘁𝘂𝘃𝘄𝘅𝘆𝘇",
)

# Small-caps Unicode mapping for clean Telegram labels.
_SMALL_CAPS = str.maketrans(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ",
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘǫʀsᴛᴜᴠᴡxʏᴢ",
)

_BUTTON_STYLE_MAP: dict[str, str] = {
    "blue": "primary",
    "primary": "primary",
    "green": "success",
    "success": "success",
    "red": "danger",
    "danger": "danger",
}

# Detect once at import time whether the installed Pyrogram fork supports `style`.
_BTN_SIG = inspect.signature(InlineKeyboardButton.__init__)
SUPPORTS_BUTTON_STYLE = "style" in _BTN_SIG.parameters
SUPPORTS_CUSTOM_EMOJI = "icon_custom_emoji_id" in _BTN_SIG.parameters


def esc(value: Any) -> str:
    """Escape any dynamic text safely for Telegram HTML parse mode."""
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def to_small_caps(text: str) -> str:
    return text.translate(_SMALL_CAPS)


def format_quality_button_label(quality: str) -> str:
    """Return exact styled Unicode label (e.g. '480p' -> '𝟰𝟴𝟬𝗽')."""
    normalized = (quality or "").strip().lower()
    if normalized in QUALITY_BUTTON_LABELS:
        return QUALITY_BUTTON_LABELS[normalized]
    return normalized.translate(_BOLD_DIGITS).translate(_BOLD_LOWER) or quality


def _resolve_style_value(style: Optional[str]) -> Any:
    """Resolve style string or enum compatible with the installed Pyrogram fork."""
    if not style or not SUPPORTS_BUTTON_STYLE:
        return None
    canonical = _BUTTON_STYLE_MAP.get(style.strip().lower(), style.strip().lower())
    try:
        from pyrogram import enums  # type: ignore

        style_enum = getattr(enums, "ButtonStyle", None) or getattr(
            enums, "InlineKeyboardButtonStyle", None
        )
        if style_enum is not None:
            for attr in (canonical.upper(), canonical):
                if hasattr(style_enum, attr):
                    return getattr(style_enum, attr)
    except Exception:
        pass
    return canonical


def make_button(
    text: str,
    *,
    callback_data: Optional[str] = None,
    url: Optional[str] = None,
    style: Optional[str] = None,
    icon_custom_emoji_id: Optional[str] = None,
) -> InlineKeyboardButton:
    """Create an InlineKeyboardButton with optional colored style fallback."""
    kwargs: dict[str, Any] = {}
    if callback_data is not None:
        # Telegram enforces a 64-byte UTF-8 cap on callback_data.
        encoded = callback_data.encode("utf-8")
        if len(encoded) > 64:
            raise ValueError(f"callback_data exceeds 64 bytes: {callback_data!r}")
        kwargs["callback_data"] = callback_data
    elif url is not None:
        kwargs["url"] = url
    else:
        raise ValueError("Button must specify either callback_data or url.")

    if style and SUPPORTS_BUTTON_STYLE:
        resolved = _resolve_style_value(style)
        if resolved is not None:
            kwargs["style"] = resolved

    if icon_custom_emoji_id and SUPPORTS_CUSTOM_EMOJI:
        kwargs["icon_custom_emoji_id"] = icon_custom_emoji_id

    try:
        return InlineKeyboardButton(text, **kwargs)
    except TypeError:
        # Graceful fallback if the installed fork rejects style/emoji kwargs at runtime.
        kwargs.pop("style", None)
        kwargs.pop("icon_custom_emoji_id", None)
        return InlineKeyboardButton(text, **kwargs)


def strip_button_styles(markup: Any) -> Any:
    """Return a copy of InlineKeyboardMarkup without optional `style` attributes."""
    if markup is None or not hasattr(markup, "inline_keyboard"):
        return markup
    from pyrogram.types import InlineKeyboardMarkup

    rows = []
    for row in markup.inline_keyboard:
        clean_row = []
        for btn in row:
            kw: dict[str, Any] = {}
            if getattr(btn, "url", None):
                kw["url"] = btn.url
            elif getattr(btn, "callback_data", None) is not None:
                kw["callback_data"] = btn.callback_data
            else:
                clean_row.append(btn)
                continue
            clean_row.append(InlineKeyboardButton(btn.text, **kw))
        rows.append(clean_row)
    return InlineKeyboardMarkup(rows)


def truncate_text(text: str, limit: int = 80) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def format_handle(username_or_link: str, default: str = "") -> str:
    raw = (username_or_link or default or "").strip()
    if not raw:
        return ""
    if raw.startswith(("http://", "https://", "t.me/")):
        return raw
    return raw if raw.startswith("@") else f"@{raw}"


def handle_to_url(username_or_link: str) -> Optional[str]:
    raw = (username_or_link or "").strip()
    if not raw:
        return None
    if raw.startswith(("http://", "https://")):
        return raw
    if raw.startswith("t.me/"):
        return f"https://{raw}"
    return f"https://t.me/{raw.lstrip('@')}"
