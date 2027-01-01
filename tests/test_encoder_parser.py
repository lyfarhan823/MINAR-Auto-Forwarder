"""Tests for FFmpeg progress parsing, skip-encoding logic, and command building."""

from __future__ import annotations

from pathlib import Path

from bot.services.encoder import (
    MediaMetadata,
    build_ffmpeg_command,
    parse_ffmpeg_progress_line,
    should_skip_encoding,
)


def test_parse_ffmpeg_progress_block() -> None:
    state: dict[str, str] = {}
    assert parse_ffmpeg_progress_line("out_time_us=12500000\n", state) is None
    assert parse_ffmpeg_progress_line("total_size=1048576\n", state) is None
    parsed = parse_ffmpeg_progress_line("progress=continue\n", state)
    assert parsed is not None
    assert parsed["out_time_sec"] == 12.5
    assert parsed["total_size"] == 1048576
    assert parsed["done"] == 0


def test_should_skip_encoding_no_upscale_or_matched() -> None:
    meta_720 = MediaMetadata(
        duration=1400.0,
        width=1280,
        height=720,
        codec="h264",
        file_size=100_000_000,
        audio_tracks=1,
        subtitle_tracks=1,
    )
    assert should_skip_encoding(meta_720, "720p", input_ext=".mkv", direct_forward_if_matched=True)
    # Must not upscale 720p source to 1080p.
    assert should_skip_encoding(meta_720, "1080p", input_ext=".mkv", direct_forward_if_matched=True)
    # Downscaling 720p -> 480p should encode.
    assert not should_skip_encoding(meta_720, "480p", input_ext=".mkv", direct_forward_if_matched=True)


def test_build_ffmpeg_command_safe_list_and_streams() -> None:
    cmd = build_ffmpeg_command(
        Path("/tmp/in.mkv"),
        Path("/tmp/out.mkv"),
        480,
        preset="veryfast",
        crf=26,
        keep_audio_tracks=True,
        keep_subtitle_tracks=True,
    )
    assert cmd[0] == "ffmpeg"
    assert "-progress" in cmd
    assert "0:a?" in cmd
    assert "0:s?" in cmd
    assert "scale=-2:'min(480,ih)'" in cmd
