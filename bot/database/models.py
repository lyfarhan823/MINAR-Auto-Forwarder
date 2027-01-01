"""Schemas, enums, defaults, and document builders for MongoDB collections."""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

# All 15 MongoDB collections required by MINAR.
COLLECTIONS = {
    "users": "users",
    "admins": "admins",
    "settings": "settings",
    "anime_channels": "anime_channels",
    "anime_aliases": "anime_aliases",
    "main_posts": "main_posts",
    "file_store": "file_store",
    "file_batches": "file_batches",
    "processing_jobs": "processing_jobs",
    "unmapped_animes": "unmapped_animes",
    "force_sub_channels": "force_sub_channels",
    "image_settings": "image_settings",
    "delivery_sessions": "delivery_sessions",
    "scheduled_deletions": "scheduled_deletions",
    "activity_logs": "activity_logs",
}


class JobStage(str, Enum):
    QUEUED = "QUEUED"
    DOWNLOADING = "DOWNLOADING"
    ENCODING = "ENCODING"
    UPLOADING = "UPLOADING"
    STORING = "STORING"
    FORWARDING = "FORWARDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


ACTIVE_JOB_STAGES = (
    JobStage.DOWNLOADING.value,
    JobStage.ENCODING.value,
    JobStage.UPLOADING.value,
    JobStage.STORING.value,
    JobStage.FORWARDING.value,
)


class Permission(str, Enum):
    MANAGE_CHANNELS = "MANAGE_CHANNELS"
    PROCESS_FILES = "PROCESS_FILES"
    MANAGE_QUEUE = "MANAGE_QUEUE"
    MANAGE_FILE_STORE = "MANAGE_FILE_STORE"
    MANAGE_POSTS = "MANAGE_POSTS"
    MANAGE_IMAGES = "MANAGE_IMAGES"
    MANAGE_FORCE_SUB = "MANAGE_FORCE_SUB"
    VIEW_STATISTICS = "VIEW_STATISTICS"


ALL_PERMISSIONS: tuple[str, ...] = tuple(p.value for p in Permission)

IMAGE_KEYS: tuple[str, ...] = (
    "start_image",
    "help_image",
    "about_image",
    "force_sub_image",
    "main_post_image",
)

DEFAULT_SETTINGS: dict[str, Any] = {
    "_id": "global",
    "bot_brand": "MINAR",
    "powered_by": "@ToonFlix_Hindi",
    "ongoing_anime": "@ToonFlix_Hindi",
    "owner_username": "@Farhan_Boy_00",
    "network_name": "ToonFlix Hindi",
    "network_url": "https://t.me/ToonFlix_Hindi",
    "channels_url": "https://t.me/ToonFlix_Hindi",
    "main_channel_id": None,
    "main_channel_title": None,
    "main_channels": [],  # list of {"chat_id": int, "title": str, "username": str|None, "is_default": bool}
    "file_store_channel_id": None,
    "file_store_channel_title": None,
    "auto_delete_seconds": 600,  # 10 minutes
    "queue_paused": False,
    "enabled_qualities": ["480p", "720p", "1080p"],
    "custom_qualities": [],
    "encoding_preset": "veryfast",
    "encoding_crf": 26,
    "direct_forward_if_matched": True,
    "delete_progress_after_done": True,
    "max_retries": 2,
    "min_free_disk_mb": 512,
    "progress_edit_interval": 4.0,
    "max_concurrent_jobs": 1,
    "keep_audio_tracks": True,
    "keep_subtitle_tracks": True,
    "main_post_template": (
        "<blockquote>❖ {title}</blockquote>\n"
        "──────────────────\n"
        "▸ <b>sᴇᴀsᴏɴ</b> : {season}\n"
        "▸ <b>ᴇᴘɪsᴏᴅᴇ</b> : {episode} [ᴀᴅᴅᴇᴅ]\n"
        "▸ <b>ǫᴜᴀʟɪᴛʏ</b> : {qualities}\n"
        "▸ <b>ᴀᴜᴅɪᴏ</b> : {audio}\n"
        "──────────────────\n"
        "<blockquote>≡ ᴘᴏᴡᴇʀᴇᴅ ʙʏ {powered_by}</blockquote>"
    ),
    "file_caption_template": "{filename}",
    "force_sub_enabled": True,
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def generate_token(nbytes: int = 10) -> str:
    """Generate a short, URL-safe, cryptographically secure non-guessable token."""
    return secrets.token_urlsafe(nbytes).replace("-", "").replace("_", "")[:14]


def generate_job_id() -> str:
    return f"job_{uuid.uuid4().hex[:12]}"


def normalize_anime_name(name: str) -> str:
    """Normalize anime titles for resilient matching across spacing/case/punctuation."""
    import re
    import unicodedata

    text = unicodedata.normalize("NFKD", name or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    # Replace bracket/separator punctuation with spaces.
    text = re.sub(r"[\[\](){}_\-.:;,'\"!?/\\|]+", " ", text)
    # Remove common articles only as standalone lead word? Keep them stripped safely via helper too.
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_quality(quality: str) -> str:
    raw = (quality or "").strip().lower()
    if raw in ("4k", "uhd", "2160", "2160p"):
        return "2160p"
    if raw in ("fhd", "1080", "1080p"):
        return "1080p"
    if raw in ("hd", "720", "720p"):
        return "720p"
    if raw in ("sd", "480", "480p"):
        return "480p"
    if raw in ("360", "360p"):
        return "360p"
    if raw in ("1440", "1440p", "2k"):
        return "1440p"
    if raw.isdigit():
        return f"{raw}p"
    return raw or "720p"


def quality_sort_key(quality: str) -> int:
    q = normalize_quality(quality)
    digits = "".join(ch for ch in q if ch.isdigit())
    return int(digits) if digits else 9999


def build_user_doc(
    user_id: int,
    first_name: str,
    username: Optional[str] = None,
) -> dict[str, Any]:
    now = utc_now()
    return {
        "user_id": int(user_id),
        "first_name": first_name or "User",
        "username": username,
        "joined_at": now,
        "last_seen": now,
        "banned": False,
    }


def build_admin_doc(
    user_id: int,
    added_by: int,
    permissions: Optional[list[str]] = None,
    name: str = "",
) -> dict[str, Any]:
    return {
        "user_id": int(user_id),
        "name": name,
        "added_by": int(added_by),
        "permissions": list(permissions if permissions is not None else ALL_PERMISSIONS),
        "enabled": True,
        "created_at": utc_now(),
    }


def build_job_doc(
    *,
    anime_name: str,
    season: int,
    episode: int,
    quality: str,
    audio: str,
    source_chat_id: int,
    source_message_id: int,
    destination_channel_id: Optional[int],
    filename: str,
    file_size: int = 0,
    requested_by: int = 0,
    caption: str = "",
    file_id: Optional[str] = None,
    media_type: str = "video",
    job_id: Optional[str] = None,
    target_qualities: Optional[list[str]] = None,
) -> dict[str, Any]:
    now = utc_now()
    norm_q = normalize_quality(quality)
    return {
        "job_id": job_id or generate_job_id(),
        "anime_name": anime_name,
        "anime_normalized": normalize_anime_name(anime_name),
        "season": int(season),
        "episode": int(episode),
        "quality": norm_q,
        "target_qualities": list(target_qualities or [norm_q]),
        "audio": audio or "Subbed",
        "source_chat_id": int(source_chat_id),
        "source_message_id": int(source_message_id),
        "destination_channel_id": int(destination_channel_id) if destination_channel_id else None,
        "filename": filename,
        "caption": caption,
        "file_id": file_id,
        "media_type": media_type,
        "file_size": int(file_size or 0),
        "stage": JobStage.QUEUED.value,
        "progress": 0.0,
        "progress_chat_id": None,
        "progress_message_id": None,
        "requested_by": int(requested_by),
        "created_at": now,
        "updated_at": now,
        "started_at": None,
        "completed_at": None,
        "retry_count": 0,
        "error": None,
        "result_tokens": [],
    }


def build_file_store_doc(
    *,
    token: str,
    file_id: str,
    file_unique_id: str,
    storage_channel_id: int,
    storage_message_id: int,
    anime_name: str,
    season: int,
    episode: int,
    quality: str,
    audio: str,
    filename: str,
    file_size: int,
    main_post_id: Optional[str] = None,
    media_type: str = "video",
) -> dict[str, Any]:
    return {
        "token": token,
        "file_id": file_id,
        "file_unique_id": file_unique_id,
        "storage_channel_id": int(storage_channel_id),
        "storage_message_id": int(storage_message_id),
        "anime_name": anime_name,
        "anime_normalized": normalize_anime_name(anime_name),
        "season": int(season),
        "episode": int(episode),
        "quality": normalize_quality(quality),
        "audio": audio or "Subbed",
        "filename": filename,
        "file_size": int(file_size or 0),
        "media_type": media_type,
        "uploaded_at": utc_now(),
        "main_post_id": main_post_id,
        "available": True,
        "revoked": False,
        "downloads": 0,
    }
