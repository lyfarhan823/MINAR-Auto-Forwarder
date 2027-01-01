"""MongoDB index definitions for MINAR collections."""

from __future__ import annotations

import logging
from typing import Any

from pymongo import ASCENDING, DESCENDING

logger = logging.getLogger(__name__)


async def ensure_indexes(db: Any) -> None:
    """Create all required unique and lookup indexes idempotently."""
    await db["users"].create_index([("user_id", ASCENDING)], unique=True)
    await db["users"].create_index([("last_seen", DESCENDING)])

    await db["admins"].create_index([("user_id", ASCENDING)], unique=True)

    await db["anime_channels"].create_index([("normalized_name", ASCENDING)], unique=True)
    await db["anime_channels"].create_index([("channel_id", ASCENDING)])
    await db["anime_channels"].create_index([("enabled", ASCENDING)])

    await db["anime_aliases"].create_index([("normalized_alias", ASCENDING)], unique=True)
    await db["anime_aliases"].create_index([("anime_channel_id", ASCENDING)])

    await db["main_posts"].create_index(
        [
            ("anime_normalized", ASCENDING),
            ("season", ASCENDING),
            ("episode", ASCENDING),
        ],
        unique=True,
    )
    await db["main_posts"].create_index([("updated_at", DESCENDING)])

    await db["file_store"].create_index([("token", ASCENDING)], unique=True)
    await db["file_store"].create_index(
        [
            ("anime_normalized", ASCENDING),
            ("season", ASCENDING),
            ("episode", ASCENDING),
            ("quality", ASCENDING),
        ]
    )
    await db["file_store"].create_index([("uploaded_at", DESCENDING)])
    await db["file_store"].create_index([("available", ASCENDING), ("revoked", ASCENDING)])

    await db["file_batches"].create_index([("token", ASCENDING)], unique=True)
    await db["file_batches"].create_index([("anime_normalized", ASCENDING), ("season", ASCENDING)])

    await db["processing_jobs"].create_index([("job_id", ASCENDING)], unique=True)
    await db["processing_jobs"].create_index(
        [("source_chat_id", ASCENDING), ("source_message_id", ASCENDING)],
        unique=True,
        partialFilterExpression={"source_message_id": {"$gt": 0}},
    )
    await db["processing_jobs"].create_index([("stage", ASCENDING), ("created_at", ASCENDING)])

    await db["unmapped_animes"].create_index([("job_id", ASCENDING)], unique=True)
    await db["unmapped_animes"].create_index([("resolved", ASCENDING), ("created_at", DESCENDING)])

    await db["force_sub_channels"].create_index([("channel_id", ASCENDING)], unique=True)
    await db["force_sub_channels"].create_index([("enabled", ASCENDING), ("order", ASCENDING)])

    await db["image_settings"].create_index([("key", ASCENDING)], unique=True)

    await db["delivery_sessions"].create_index([("session_id", ASCENDING)], unique=True)
    await db["delivery_sessions"].create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])

    await db["scheduled_deletions"].create_index([("status", ASCENDING), ("delete_at", ASCENDING)])
    await db["scheduled_deletions"].create_index([("session_id", ASCENDING)])

    await db["activity_logs"].create_index([("created_at", DESCENDING)])

    logger.info("MongoDB indexes ensured successfully.")
