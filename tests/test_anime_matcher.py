"""Tests for filename/caption metadata parsing and anime channel matching."""

from __future__ import annotations

from bot.services.anime_matcher import match_anime_channel, parse_media_metadata


SAMPLE_CHANNELS = [
    {
        "anime_name": "Naruto Shippuden",
        "channel_id": -1001111111111,
        "enabled": True,
        "aliases": ["Naruto Shippūden", "Naruto S19"],
    },
    {
        "anime_name": "Apothecary Diaries",
        "channel_id": -1002222222222,
        "enabled": True,
        "aliases": ["The Apothecary Diaries", "Kusuriya no Hitorigoto"],
    },
    {
        "anime_name": "Detective Conan",
        "channel_id": -1003333333333,
        "enabled": True,
        "aliases": ["Case Closed"],
    },
    {
        "anime_name": "Paw & Palaces",
        "channel_id": -1004444444444,
        "enabled": True,
        "aliases": [],
    },
]


def test_parse_apothecary_diaries_filename() -> None:
    info = parse_media_metadata("[S01] [EP-58] Apothecary Diaries [480p] [SUB].mkv")
    assert info.season == 1
    assert info.episode == 58
    assert info.quality == "480p"
    assert info.audio == "Subbed"
    assert "Apothecary Diaries" in info.anime_name


def test_parse_unicode_group_filename() -> None:
    info = parse_media_metadata("[𝐀ɴɪᴍᴇ 𝐅ᴜʀʏ] [S-01] [EP-14] Paw & Palaces [720p] [Subbed].mp4")
    assert info.season == 1
    assert info.episode == 14
    assert info.quality == "720p"
    assert info.audio == "Subbed"
    assert "Paw & Palaces" in info.anime_name


def test_parse_subsplease_trailing_episode() -> None:
    info = parse_media_metadata("[SubsPlease] Detective Conan - 1224 (1080p) [E2273F41].mkv")
    assert info.season == 1
    assert info.episode == 1224
    assert info.quality == "1080p"
    assert "Detective Conan" in info.anime_name


def test_match_by_exact_and_alias_and_diacritics() -> None:
    res1 = match_anime_channel(
        parsed_title="The Apothecary Diaries",
        filename="[S01] [EP-58] The Apothecary Diaries [480p].mkv",
        caption="",
        channels=SAMPLE_CHANNELS,
    )
    assert res1 is not None
    assert res1.channel_doc["channel_id"] == -1002222222222

    res2 = match_anime_channel(
        parsed_title="Naruto Shippūden",
        filename="Naruto Shippūden S19 E05 720p.mkv",
        caption="",
        channels=SAMPLE_CHANNELS,
    )
    assert res2 is not None
    assert res2.channel_doc["channel_id"] == -1001111111111

    res3 = match_anime_channel(
        parsed_title="Kusuriya no Hitorigoto",
        filename="Kusuriya_no_Hitorigoto_EP12_1080p.mkv",
        caption="",
        channels=SAMPLE_CHANNELS,
    )
    assert res3 is not None
    assert res3.channel_doc["channel_id"] == -1002222222222


def test_unmapped_anime_returns_none() -> None:
    res = match_anime_channel(
        parsed_title="Completely Unknown Show",
        filename="[Group] Completely Unknown Show - 01 (720p).mkv",
        caption="",
        channels=SAMPLE_CHANNELS,
    )
    assert res is None
