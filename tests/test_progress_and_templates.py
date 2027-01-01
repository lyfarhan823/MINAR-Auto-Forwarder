"""Tests for 12-segment progress bars, HTML templates, and Unicode quality buttons."""

from __future__ import annotations

from bot.services.system_monitor import SystemStats
from bot.templates.about import render_about_caption
from bot.templates.file_store import (
    build_files_cleared_keyboard,
    build_force_sub_keyboard,
    render_auto_delete_warning,
    render_files_cleared_message,
    render_force_sub_message,
)
from bot.templates.help import render_help_caption
from bot.templates.main_post import build_quality_buttons, render_main_post_caption
from bot.templates.progress import (
    render_downloading_message,
    render_encoding_message,
    render_uploading_message,
)
from bot.templates.start import render_start_caption
from bot.utils.progress import build_progress_bar, format_percentage


def test_twelve_segment_progress_bars() -> None:
    assert build_progress_bar(0.0) == "[□□□□□□□□□□□□]"
    assert build_progress_bar(25.0) == "[■■■□□□□□□□□□]"
    assert build_progress_bar(50.0) == "[■■■■■■□□□□□□]"
    assert build_progress_bar(75.0) == "[■■■■■■■■■□□□]"
    assert build_progress_bar(100.0) == "[■■■■■■■■■■■■]"
    assert format_percentage(100.0) == "100.0%"
    assert format_percentage(81.88) == "81.88%"


def test_html_escaping_in_progress_templates() -> None:
    dl = render_downloading_message(
        filename="<Test> & Anime [1080p].mkv",
        downloaded_bytes=25 * 1024 * 1024,
        total_bytes=50 * 1024 * 1024,
        speed_bps=2.5 * 1024 * 1024,
        elapsed_sec=10,
        eta_sec=10,
    )
    assert "&lt;Test&gt; &amp; Anime" in dl
    assert "[■■■■■■□□□□□□]" in dl

    enc = render_encoding_message(
        filename="Ep1.mkv",
        percentage=81.88,
        current_size_bytes=25 * 1024 * 1024,
        estimated_total_bytes=None,
        speed_bps=280_000,
        elapsed_sec=91,
        eta_sec=None,
        encoded_count=0,
        total_files=4,
    )
    assert "N/A" in enc
    assert "0 / 4" in enc

    stats = SystemStats(
        ram_used=5_800_000_000,
        ram_total=15_610_000_000,
        ram_percent=37.1,
        cpu_percent=65.5,
        disk_used=10_000_000_000,
        disk_total=50_000_000_000,
        disk_free=40_000_000_000,
        uptime_seconds=120.0,
    )
    up = render_uploading_message(
        filename="Ep1.mp4",
        uploaded_bytes=100,
        total_bytes=100,
        speed_bps=50.0,
        elapsed_sec=2.0,
        eta_sec=0.0,
        encoded_count=1,
        total_files=4,
        sys_stats=stats,
    )
    assert "@ToonFlix_Hindi" in up
    assert "@Farhan_Boy_00" in up
    assert "37.1%" in up


def test_branding_and_screen_templates() -> None:
    start = render_start_caption("Farhan")
    assert "ᴍɪɴᴀʀ • ᴠᴀᴜʟᴛ ɴᴏᴅᴇ" in start
    assert "Anime Fury" not in start

    help_txt = render_help_caption()
    assert "expandable" in help_txt
    assert "@ToonFlix_Hindi" in help_txt

    about = render_about_caption()
    assert "MINAR" in about
    assert "@Farhan_Boy_00" in about

    warn = render_auto_delete_warning(600)
    assert "10 MINUTES" in warn

    cleared = render_files_cleared_message()
    assert "𝗙𝗜𝗟𝗘𝗦 𝗖𝗟𝗘𝗔𝗥𝗘𝗗" in cleared

    cleared_kb = build_files_cleared_keyboard("abc123")
    assert cleared_kb.inline_keyboard[0][0].text == "↻ GET FILES AGAIN"
    assert cleared_kb.inline_keyboard[0][1].text == "✖ CLOSE"

    fs_msg = render_force_sub_message("Alex")
    assert "Alex" in fs_msg
    fs_kb = build_force_sub_keyboard(
        [{"name": "Ch 1", "invite_link": "https://t.me/test"}],
        token="tok123",
    )
    assert fs_kb.inline_keyboard[-1][0].text == "♻ JOINED CLICK HERE"


def test_main_post_and_unicode_quality_buttons() -> None:
    caption = render_main_post_caption(
        title="The Fledgling Demon Lord's Starter Shop",
        season=1,
        episode=1,
        qualities=["480p", "720p", "1080p", "2160p"],
        audio="Hindi [Eng Sub]",
        powered_by="@ToonFlix_Hindi",
    )
    assert "<blockquote>❖ The Fledgling Demon Lord&#x27;s Starter Shop</blockquote>" in caption
    assert "@ToonFlix_Hindi" in caption

    kb = build_quality_buttons(
        {"1080p": "tok1080", "480p": "tok480", "720p": "tok720", "2160p": "tok2160"},
        bot_username="minar_bot",
    )
    assert kb is not None
    assert len(kb.inline_keyboard) == 2
    assert [b.text for b in kb.inline_keyboard[0]] == ["𝟰𝟴𝟬𝗽", "𝟳𝟮𝟬𝗽"]
    assert [b.text for b in kb.inline_keyboard[1]] == ["𝟭𝟬𝟴𝟬𝗽", "𝟮𝟭𝟲𝟬𝗽"]
    assert kb.inline_keyboard[0][0].url == "https://t.me/minar_bot?start=tok480"
