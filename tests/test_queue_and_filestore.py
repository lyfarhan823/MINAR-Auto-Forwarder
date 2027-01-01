"""Tests for persistent queue lifecycle, recovery, file store, and auto-delete scheduling."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock

from bot.database.models import JobStage, build_job_doc, utc_now
from bot.database.repositories import Repositories
from bot.services.auto_delete import AutoDeleteWorker
from bot.services.file_store import FileStoreService
from tests.conftest import FakeDatabase


async def test_queue_atomic_claim_and_restart_recovery() -> None:
    repos = Repositories(FakeDatabase())

    unmapped = build_job_doc(
        anime_name="Mystery Show",
        season=1,
        episode=1,
        quality="720p",
        audio="Subbed",
        source_chat_id=10,
        source_message_id=1,
        destination_channel_id=None,
        filename="mystery.mkv",
    )
    mapped = build_job_doc(
        anime_name="Naruto Shippuden",
        season=1,
        episode=2,
        quality="480p",
        audio="Hindi",
        source_chat_id=10,
        source_message_id=2,
        destination_channel_id=-100111,
        filename="naruto.mkv",
    )
    await repos.jobs.enqueue(unmapped)
    await repos.jobs.enqueue(mapped)

    # Only the mapped job should be claimed.
    claimed = await repos.jobs.claim_next()
    assert claimed is not None
    assert claimed["job_id"] == mapped["job_id"]
    assert claimed["stage"] == JobStage.DOWNLOADING.value

    # Simulate restart recovery: active job returns to QUEUED.
    recovered = await repos.jobs.reset_active_to_queued()
    assert recovered == 1
    reloaded = await repos.jobs.get(mapped["job_id"])
    assert reloaded is not None and reloaded["stage"] == JobStage.QUEUED.value


async def test_file_store_delivery_batch_and_auto_delete_worker() -> None:
    repos = Repositories(FakeDatabase())
    await repos.settings.ensure_defaults()

    rec1 = await repos.file_store.add(
        file_id="fid1",
        file_unique_id="uid1",
        storage_channel_id=-100555,
        storage_message_id=101,
        anime_name="Naruto Shippuden",
        season=1,
        episode=1,
        quality="720p",
        audio="Hindi",
        filename="ep1.mkv",
        file_size=50_000_000,
    )
    rec2 = await repos.file_store.add(
        file_id="fid2",
        file_unique_id="uid2",
        storage_channel_id=-100555,
        storage_message_id=102,
        anime_name="Naruto Shippuden",
        season=1,
        episode=2,
        quality="720p",
        audio="Hindi",
        filename="ep2.mkv",
        file_size=52_000_000,
    )
    batch = await repos.file_batches.create(
        anime_name="Naruto Shippuden",
        season=1,
        ep_start=1,
        ep_end=2,
        quality="720p",
        file_tokens=[rec1["token"], rec2["token"]],
        created_by=123,
    )

    client = MagicMock()
    client.copy_message = AsyncMock(side_effect=[MagicMock(id=201), MagicMock(id=202), MagicMock(id=203)])
    client.send_message = AsyncMock(return_value=MagicMock(id=301))
    client.edit_message_text = AsyncMock()
    client.delete_messages = AsyncMock()

    fs = FileStoreService(client, repos)
    ok, _ = await fs.deliver_single_file(user_id=99, chat_id=99, token=rec1["token"])
    assert ok

    ok_b, _ = await fs.deliver_batch(user_id=99, chat_id=99, batch_token=batch["token"])
    assert ok_b

    # Force overdue deletion and verify AutoDeleteWorker clears it & posts Get Files Again.
    past = utc_now() - timedelta(seconds=5)
    await repos.db["scheduled_deletions"].update_many({}, {"$set": {"delete_at": past}})
    due = await repos.scheduled_deletions.claim_due()
    assert len(due) == 2

    worker = AutoDeleteWorker(client, repos)
    await worker._process_item(due[0])
    assert client.delete_messages.await_count >= 1
    last_sent = client.send_message.call_args.kwargs
    assert "𝗙𝗜𝗟𝗘𝗦 𝗖𝗟𝗘𝗔𝗥𝗘𝗗" in last_sent["text"]
