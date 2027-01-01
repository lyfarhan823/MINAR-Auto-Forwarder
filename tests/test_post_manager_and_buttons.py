"""Tests for PostManager dynamic quality button updates without duplicates."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from bot.database.repositories import Repositories
from bot.services.post_manager import PostManager
from tests.conftest import FakeDatabase


async def test_attach_quality_buttons_incrementally_and_replace() -> None:
    db = FakeDatabase()
    repos = Repositories(db)
    await repos.settings.ensure_defaults()
    await repos.settings.set("main_channel_id", -1009999999999)

    sent_msg = MagicMock(id=555)
    client = MagicMock()
    client.send_photo = AsyncMock(return_value=sent_msg)
    client.edit_message_caption = AsyncMock()

    pm = PostManager(client, repos, bot_username="minar_bot")
    await pm.publish_main_post(
        anime_name="Apothecary Diaries",
        season=1,
        episode=58,
        audio="Hindi [Eng Sub]",
        photo_file_id="photo_file_1",
    )

    ok1, post1 = await pm.attach_quality_button(
        anime_name="Apothecary Diaries",
        season=1,
        episode=58,
        quality="480p",
        token="tok480",
    )
    assert ok1 and post1 is not None
    assert post1["qualities"] == {"480p": "tok480"}

    ok2, post2 = await pm.attach_quality_button(
        anime_name="Apothecary Diaries",
        season=1,
        episode=58,
        quality="720p",
        token="tok720",
    )
    assert ok2 and post2 is not None
    assert post2["qualities"] == {"480p": "tok480", "720p": "tok720"}

    # Replace 480p token — no duplicate quality button.
    ok3, post3 = await pm.attach_quality_button(
        anime_name="Apothecary Diaries",
        season=1,
        episode=58,
        quality="480p",
        token="tok480_new",
    )
    assert ok3 and post3 is not None
    assert post3["qualities"] == {"480p": "tok480_new", "720p": "tok720"}
    markup = client.edit_message_caption.call_args.kwargs["reply_markup"]
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert labels == ["𝟰𝟴𝟬𝗽", "𝟳𝟮𝟬𝗽"]
    assert markup.inline_keyboard[0][0].url == "https://t.me/minar_bot?start=tok480_new"
