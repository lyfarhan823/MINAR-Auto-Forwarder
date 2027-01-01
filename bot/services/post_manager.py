"""Main channel photo post publishing and dynamic quality button updating."""

from __future__ import annotations

import logging
from typing import Any, Optional

from pyrogram import Client
from pyrogram.errors import MessageNotModified, RPCError
from pyrogram.types import Message

from bot.database.models import normalize_quality, quality_sort_key
from bot.database.repositories import Repositories
from bot.templates.main_post import build_quality_buttons, render_main_post_caption

logger = logging.getLogger(__name__)


class PostManager:
    """Publishes main channel photo posts and dynamically attaches quality buttons."""

    def __init__(self, client: Client, repos: Repositories, bot_username: str = "") -> None:
        self.client = client
        self.repos = repos
        self.bot_username = bot_username

    def set_bot_username(self, username: str) -> None:
        self.bot_username = (username or "").lstrip("@").strip()

    async def publish_main_post(
        self,
        *,
        anime_name: str,
        season: int,
        episode: int,
        audio: str = "Hindi [Eng Sub]",
        photo_file_id: Optional[str] = None,
        channel_id: Optional[int] = None,
        initial_qualities: Optional[list[str]] = None,
        quality_note: str = "",
    ) -> tuple[Message, dict[str, Any]]:
        """Publish a main channel photo post and record its chat/message ID in MongoDB."""
        settings = await self.repos.settings.get_all()
        target_channel = channel_id or settings.get("main_channel_id")
        if not target_channel:
            raise ValueError("Main channel is not configured. Set it in Admin Panel → Main Channel.")

        photo = photo_file_id or await self.repos.images.get_media("main_post_image")
        template = settings.get("main_post_template")
        powered_by = settings.get("powered_by", "@ToonFlix_Hindi")

        existing_files = await self.repos.file_store.find_by_episode(anime_name, season, episode)
        qualities_map: dict[str, str] = {
            normalize_quality(f["quality"]): f["token"]
            for f in existing_files
            if f.get("token")
        }
        display_qualities = list(qualities_map.keys()) or list(initial_qualities or [])

        caption = render_main_post_caption(
            title=anime_name,
            season=season,
            episode=episode,
            qualities=display_qualities,
            audio=audio,
            powered_by=powered_by,
            template=template,
            quality_note=quality_note,
        )
        reply_markup = build_quality_buttons(qualities_map, self.bot_username)

        if photo:
            msg = await self.client.send_photo(
                chat_id=int(target_channel),
                photo=photo,
                caption=caption,
                reply_markup=reply_markup,
            )
        else:
            msg = await self.client.send_message(
                chat_id=int(target_channel),
                text=caption,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )

        record = await self.repos.main_posts.upsert_post(
            anime_name=anime_name,
            season=season,
            episode=episode,
            channel_id=int(target_channel),
            message_id=msg.id,
            audio=audio,
            photo_file_id=photo,
            caption_template=template,
            quality_note=quality_note,
            qualities=qualities_map,
        )
        return msg, record

    async def attach_quality_button(
        self,
        *,
        anime_name: str,
        season: int,
        episode: int,
        quality: str,
        token: str,
    ) -> tuple[bool, Optional[dict[str, Any]]]:
        """Add or update a single quality button on an existing main channel post.

        Returns (True, updated_post) if the post existed and was updated,
        or (False, None) if no matching main post was found.
        """
        norm_q = normalize_quality(quality)
        existing = await self.repos.main_posts.get(anime_name, season, episode)
        if not existing:
            return False, None

        updated = await self.repos.main_posts.set_quality_token(
            anime_name, season, episode, norm_q, token
        )
        if not updated:
            return False, None

        qualities_map: dict[str, str] = dict(updated.get("qualities") or {})
        sorted_qualities = sorted(qualities_map.keys(), key=quality_sort_key)

        settings = await self.repos.settings.get_all()
        powered_by = settings.get("powered_by", "@ToonFlix_Hindi")
        template = updated.get("caption_template") or settings.get("main_post_template")
        caption = render_main_post_caption(
            title=updated.get("anime_name", anime_name),
            season=int(updated.get("season", season)),
            episode=int(updated.get("episode", episode)),
            qualities=sorted_qualities,
            audio=updated.get("audio", "Hindi [Eng Sub]"),
            powered_by=powered_by,
            template=template,
            quality_note=updated.get("quality_note", ""),
        )
        reply_markup = build_quality_buttons(qualities_map, self.bot_username)

        channel_id = int(updated["channel_id"])
        message_id = int(updated["message_id"])
        try:
            if updated.get("photo_file_id"):
                await self.client.edit_message_caption(
                    chat_id=channel_id,
                    message_id=message_id,
                    caption=caption,
                    reply_markup=reply_markup,
                )
            else:
                await self.client.edit_message_text(
                    chat_id=channel_id,
                    message_id=message_id,
                    text=caption,
                    reply_markup=reply_markup,
                    disable_web_page_preview=True,
                )
        except MessageNotModified:
            pass
        except RPCError as exc:
            logger.error(
                "Failed to update main post %s/%s for %s S%02dE%02d: %s",
                channel_id,
                message_id,
                anime_name,
                season,
                episode,
                exc,
            )
            return False, updated

        return True, updated
