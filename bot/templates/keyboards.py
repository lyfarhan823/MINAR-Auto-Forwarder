"""Reusable inline keyboards for MINAR Admin Panel and navigation."""

from __future__ import annotations

from pyrogram.types import InlineKeyboardMarkup

from bot.utils.formatting import make_button


def admin_main_menu_text() -> str:
    return (
        "<blockquote>❖ <b>MINAR • ADMIN CONTROL</b></blockquote>\n"
        "──────────────────────\n"
        "<blockquote>"
        "◈ MAIN CHANNEL\n"
        "◈ ANIME CHANNELS\n"
        "◈ FILE STORE\n"
        "◈ PROCESSING QUEUE\n"
        "◈ FORCE SUBSCRIBE\n"
        "◈ IMAGE SETTINGS\n"
        "◈ POST TEMPLATES\n"
        "◈ ADMIN MANAGEMENT\n"
        "◈ BOT SETTINGS\n"
        "◈ STATISTICS\n"
        "◈ SYSTEM STATUS"
        "</blockquote>"
    )


def admin_main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("▸ Main Channel", callback_data="adm:main"),
                make_button("▸ Anime Channels", callback_data="adm:anime"),
            ],
            [
                make_button("▸ File Store", callback_data="adm:store"),
                make_button("▸ Queue", callback_data="adm:queue"),
            ],
            [
                make_button("▸ Force Subscribe", callback_data="adm:fsub"),
                make_button("▸ Images", callback_data="adm:images"),
            ],
            [
                make_button("▸ Templates", callback_data="adm:templates"),
                make_button("▸ Admins", callback_data="adm:admins"),
            ],
            [
                make_button("▸ Settings", callback_data="adm:settings"),
                make_button("▸ Statistics", callback_data="adm:stats"),
            ],
            [
                make_button("▸ System Status", callback_data="adm:sys"),
                make_button("✖ Close", callback_data="nav:close", style="danger"),
            ],
        ]
    )


def back_home_close_row(back_cb: str = "adm:menu") -> list:
    return [
        make_button("◀ Back", callback_data=back_cb),
        make_button("⌂ Home", callback_data="nav:home"),
        make_button("✖ Close", callback_data="nav:close", style="danger"),
    ]


def cancel_wizard_keyboard(back_cb: str = "adm:menu") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("✖ Cancel", callback_data=f"wiz:cancel:{back_cb}", style="danger"),
            ]
        ]
    )


def anime_channels_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("▸ Add Anime Channel", callback_data="ac:add"),
                make_button("▸ List Channels", callback_data="ac:list"),
            ],
            [
                make_button("▸ Search Channel", callback_data="ac:search"),
                make_button("▸ Unmapped Jobs", callback_data="ac:unmapped"),
            ],
            [
                make_button("▸ Add Alias", callback_data="ac:alias"),
                make_button("▸ Delete Mapping", callback_data="ac:del"),
            ],
            back_home_close_row("adm:menu"),
        ]
    )


def anime_saved_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("▸ Add Another", callback_data="ac:add", style="success"),
                make_button("◀ Back", callback_data="adm:anime"),
            ]
        ]
    )


def file_store_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("▸ Set Storage Channel", callback_data="fsmenu:set"),
                make_button("▸ View Storage Channel", callback_data="fsmenu:view"),
            ],
            [
                make_button("▸ Change Storage Channel", callback_data="fsmenu:set"),
                make_button("✓ Test Storage Perms", callback_data="fsmenu:test"),
            ],
            [
                make_button("▸ File Search", callback_data="fsmenu:search"),
                make_button("▸ Stored Files", callback_data="fsmenu:list"),
            ],
            [
                make_button("▸ Generate Link", callback_data="fsmenu:genlink"),
                make_button("▸ Replace File", callback_data="fsmenu:replace"),
            ],
            [
                make_button("▸ Delete File", callback_data="fsmenu:delete"),
                make_button("▸ Auto Delete Time", callback_data="fsmenu:autodel"),
            ],
            [make_button("▸ Batches", callback_data="fsmenu:batches")],
            back_home_close_row("adm:menu"),
        ]
    )


def image_settings_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                make_button("▸ Start Image", callback_data="img:menu:start_image"),
                make_button("▸ Help Image", callback_data="img:menu:help_image"),
            ],
            [
                make_button("▸ About Image", callback_data="img:menu:about_image"),
                make_button("▸ Force Sub Image", callback_data="img:menu:force_sub_image"),
            ],
            [make_button("▸ Main Post Image", callback_data="img:menu:main_post_image")],
            back_home_close_row("adm:menu"),
        ]
    )


def image_detail_keyboard(image_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [make_button("▸ Set Image", callback_data=f"img:set:{image_key}", style="primary")],
            [make_button("▸ Preview Image", callback_data=f"img:prev:{image_key}")],
            [make_button("▸ Remove Image", callback_data=f"img:rm:{image_key}", style="danger")],
            back_home_close_row("adm:images"),
        ]
    )
