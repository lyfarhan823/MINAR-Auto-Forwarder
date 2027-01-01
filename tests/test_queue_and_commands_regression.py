"""Regression tests for stuck queue retry, PM fallback, command/callback coverage, and sorting."""

from __future__ import annotations

import pathlib
import re
from unittest.mock import AsyncMock, MagicMock

from pyrogram.errors import ChatWriteForbidden
from pyrogram.types import InlineKeyboardMarkup

from bot.config import Config
from bot.database.models import JobStage, build_job_doc
from bot.database.repositories import Repositories
from bot.services.post_manager import PostManager
from bot.services.queue import QueueWorker
from bot.utils.formatting import make_button, strip_button_styles
from tests.conftest import FakeDatabase


def _make_config() -> Config:
    return Config(
        bot_token="123456:ABCdefGhIjKlMnOpQrStUvWxYz",
        api_id=12345,
        api_hash="0123456789abcdef0123456789abcdef",
        owner_id=111,
        database_url="mongodb+srv://u:p@cluster.mongodb.net/minar",
    )


async def test_requeue_for_retry_fixes_stuck_downloading_job() -> None:
    repos = Repositories(FakeDatabase())
    job = build_job_doc(
        anime_name="Devils' Crest",
        season=1,
        episode=10,
        quality="1080p",
        audio="Subbed",
        source_chat_id=111,
        source_message_id=42,
        destination_channel_id=-100777,
        filename="Devils Crest S01E10 1080p.mkv",
        requested_by=111,
    )
    await repos.jobs.enqueue(job)
    claimed = await repos.jobs.claim_next()
    assert claimed is not None and claimed["stage"] == JobStage.DOWNLOADING.value

    # Old retry_job ignored DOWNLOADING; requeue_for_retry must recover it cleanly!
    requeued = await repos.jobs.requeue_for_retry(job["job_id"], error="temporary glitch")
    assert requeued is not None
    assert requeued["stage"] == JobStage.QUEUED.value
    assert requeued["retry_count"] == 1


async def test_queue_worker_missing_storage_channel_fails_immediately_and_notifies() -> None:
    repos = Repositories(FakeDatabase())
    await repos.settings.ensure_defaults()
    # file_store_channel_id intentionally None

    job = build_job_doc(
        anime_name="Devils' Crest",
        season=1,
        episode=10,
        quality="1080p",
        audio="Subbed",
        source_chat_id=222,
        source_message_id=10,
        destination_channel_id=-100777,
        filename="Devils Crest S01E10 1080p.mkv",
        requested_by=222,
    )
    await repos.jobs.enqueue(job)
    claimed = await repos.jobs.claim_next()
    assert claimed is not None

    client = MagicMock()
    client.send_message = AsyncMock(return_value=MagicMock(id=1))
    client.edit_message_text = AsyncMock()
    fs = MagicMock()
    pm = PostManager(client, repos, bot_username="minar_bot")
    worker = QueueWorker(client, repos, _make_config(), fs, pm)

    settings = await repos.settings.get_all()
    await worker._execute_job(claimed, settings)

    saved = await repos.jobs.get(job["job_id"])
    assert saved is not None
    assert saved["stage"] == JobStage.FAILED.value
    assert "File store channel" in (saved.get("error") or "")

    notified_chats = {call.kwargs["chat_id"] for call in client.send_message.call_args_list}
    assert 111 in notified_chats  # owner
    assert 222 in notified_chats  # requester


async def test_queue_worker_falls_back_to_pm_when_channel_not_writable() -> None:
    repos = Repositories(FakeDatabase())
    await repos.settings.ensure_defaults()
    await repos.settings.set("file_store_channel_id", -100999)

    job = build_job_doc(
        anime_name="Test Anime",
        season=1,
        episode=1,
        quality="720p",
        audio="Subbed",
        source_chat_id=222,
        source_message_id=11,
        destination_channel_id=-100777,
        filename="test.mkv",
        requested_by=222,
    )
    await repos.jobs.enqueue(job)
    claimed = await repos.jobs.claim_next()
    assert claimed is not None

    async def fake_send_message(chat_id, **kwargs):
        if chat_id == -100777:
            raise ChatWriteForbidden()
        return MagicMock(id=50)

    client = MagicMock()
    client.send_message = AsyncMock(side_effect=fake_send_message)
    client.edit_message_text = AsyncMock()
    client.get_messages = AsyncMock(return_value=None)
    fs = MagicMock()
    pm = PostManager(client, repos, bot_username="minar_bot")
    worker = QueueWorker(client, repos, _make_config(), fs, pm)

    settings = await repos.settings.get_all()
    await worker._execute_job(claimed, settings)

    saved = await repos.jobs.get(job["job_id"])
    assert saved is not None
    assert saved["stage"] == JobStage.FAILED.value
    # Progress fell back to requester PM (222) rather than crashing silently!
    assert saved["progress_chat_id"] == 222


async def test_assign_channel_auto_resumes_unmapped_jobs() -> None:
    repos = Repositories(FakeDatabase())
    job = build_job_doc(
        anime_name="Devils' Crest",
        season=1,
        episode=10,
        quality="1080p",
        audio="Subbed",
        source_chat_id=111,
        source_message_id=99,
        destination_channel_id=None,
        filename="Devils Crest.mkv",
    )
    await repos.jobs.enqueue(job)
    resumed = await repos.jobs.assign_channel_to_unmapped("Devils' Crest", -100888)
    assert resumed == 1
    claimed = await repos.jobs.claim_next()
    assert claimed is not None
    assert claimed["destination_channel_id"] == -100888


def test_all_commands_callbacks_and_wizard_actions_are_wired() -> None:
    main_txt = pathlib.Path("bot/main.py").read_text()
    menu_cmds = set(re.findall(r'BotCommand\("([^"]+)"', main_txt))
    handler_cmds = set()
    for p in pathlib.Path("bot/handlers").glob("*.py"):
        for m in re.findall(r'filters\.command\("([^"]+)"\)', p.read_text()):
            handler_cmds.add(m)
    assert menu_cmds == handler_cmds

    cb_txt = pathlib.Path("bot/handlers/callbacks.py").read_text()
    exact = set(re.findall(r'data == "([^"]+)"', cb_txt))
    prefixes = set(re.findall(r'data\.startswith\("([^"]+)"\)', cb_txt))
    for p in pathlib.Path("bot").rglob("*.py"):
        for m in re.findall(r'callback_data=f?"([^"]+)"', p.read_text()):
            base = m.split("{")[0]
            assert m in exact or any(base.startswith(pr) or pr.startswith(base) for pr in prefixes), (
                f"Unhandled callback_data {m!r} in {p}"
            )
            # Worst-case static length check
            if "{" not in m:
                assert len(m.encode("utf-8")) <= 64

    adm_txt = pathlib.Path("bot/handlers/admin.py").read_text()
    handled_actions = set(re.findall(r'action == "([^"]+)"', adm_txt))
    set_actions = set()
    for p in pathlib.Path("bot/handlers").glob("*.py"):
        for m in re.findall(r'states\.set\([^,]+,\s*"([^"]+)"', p.read_text()):
            set_actions.add(m)
    assert set_actions <= handled_actions


def test_strip_button_styles_removes_style() -> None:
    kb = InlineKeyboardMarkup(
        [
            [
                make_button("Blue", callback_data="a", style="primary"),
                make_button("Link", url="https://t.me/test", style="success"),
            ]
        ]
    )
    plain = strip_button_styles(kb)
    assert plain.inline_keyboard[0][0].text == "Blue"
    assert plain.inline_keyboard[0][0].callback_data == "a"
    assert plain.inline_keyboard[0][1].url == "https://t.me/test"
