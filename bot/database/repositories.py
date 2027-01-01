"""Async MongoDB repositories for all 15 MINAR collections."""

from __future__ import annotations

import copy
import re
from datetime import datetime, timedelta
from typing import Any, Optional

from pymongo import ASCENDING, DESCENDING, ReturnDocument

from bot.database.models import (
    ACTIVE_JOB_STAGES,
    DEFAULT_SETTINGS,
    JobStage,
    build_admin_doc,
    build_file_store_doc,
    build_user_doc,
    generate_token,
    normalize_anime_name,
    normalize_quality,
    utc_now,
)


class UsersRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def upsert(self, user_id: int, first_name: str, username: Optional[str] = None) -> None:
        now = utc_now()
        await self.col.update_one(
            {"user_id": int(user_id)},
            {
                "$set": {
                    "first_name": first_name or "User",
                    "username": username,
                    "last_seen": now,
                },
                "$setOnInsert": {
                    "joined_at": now,
                    "banned": False,
                },
            },
            upsert=True,
        )

    async def get(self, user_id: int) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"user_id": int(user_id)})

    async def count(self) -> int:
        return await self.col.count_documents({})

    async def count_recent(self, days: int = 7) -> int:
        cutoff = utc_now() - timedelta(days=days)
        return await self.col.count_documents({"last_seen": {"$gte": cutoff}})

    async def ensure_schema_doc(self, user_id: int, first_name: str) -> dict[str, Any]:
        doc = build_user_doc(user_id, first_name)
        await self.upsert(user_id, first_name)
        return doc


class AdminsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def get(self, user_id: int) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"user_id": int(user_id)})

    async def add_or_update(
        self,
        user_id: int,
        added_by: int,
        permissions: Optional[list[str]] = None,
        name: str = "",
    ) -> dict[str, Any]:
        doc = build_admin_doc(user_id, added_by, permissions=permissions, name=name)
        await self.col.update_one(
            {"user_id": int(user_id)},
            {"$set": doc},
            upsert=True,
        )
        return doc

    async def toggle_enabled(self, user_id: int, enabled: bool) -> bool:
        res = await self.col.update_one(
            {"user_id": int(user_id)},
            {"$set": {"enabled": bool(enabled)}},
        )
        return res.matched_count > 0

    async def set_permissions(self, user_id: int, permissions: list[str]) -> bool:
        res = await self.col.update_one(
            {"user_id": int(user_id)},
            {"$set": {"permissions": list(permissions)}},
        )
        return res.matched_count > 0

    async def remove(self, user_id: int) -> bool:
        res = await self.col.delete_one({"user_id": int(user_id)})
        return res.deleted_count > 0

    async def list_all(self) -> list[dict[str, Any]]:
        cursor = self.col.find({}).sort("created_at", ASCENDING)
        return [doc async for doc in cursor]


class SettingsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def ensure_defaults(self) -> dict[str, Any]:
        existing = await self.col.find_one({"_id": "global"})
        if existing is None:
            doc = copy.deepcopy(DEFAULT_SETTINGS)
            await self.col.insert_one(doc)
            return doc
        # Backfill any newly introduced setting keys without overwriting user values.
        missing: dict[str, Any] = {}
        for key, value in DEFAULT_SETTINGS.items():
            if key not in existing:
                missing[key] = copy.deepcopy(value)
        if missing:
            await self.col.update_one({"_id": "global"}, {"$set": missing})
            existing.update(missing)
        return existing

    async def get_all(self) -> dict[str, Any]:
        return await self.ensure_defaults()

    async def get(self, key: str, default: Any = None) -> Any:
        settings = await self.get_all()
        return settings.get(key, default)

    async def set(self, key: str, value: Any) -> None:
        await self.col.update_one(
            {"_id": "global"},
            {"$set": {key: value}},
            upsert=True,
        )

    async def update_many(self, values: dict[str, Any]) -> None:
        if not values:
            return
        await self.col.update_one(
            {"_id": "global"},
            {"$set": values},
            upsert=True,
        )


class AnimeChannelsRepository:
    def __init__(self, col: Any, aliases_col: Any) -> None:
        self.col = col
        self.aliases_col = aliases_col

    async def add(
        self,
        *,
        anime_name: str,
        channel_id: int,
        channel_title: str = "",
        aliases: Optional[list[str]] = None,
        invite_link: Optional[str] = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        normalized = normalize_anime_name(anime_name)
        now = utc_now()
        doc = {
            "anime_name": anime_name.strip(),
            "normalized_name": normalized,
            "channel_id": int(channel_id),
            "channel_title": channel_title or anime_name.strip(),
            "invite_link": invite_link,
            "enabled": bool(enabled),
            "aliases": [],
            "updated_at": now,
        }
        existing = await self.col.find_one({"normalized_name": normalized})
        if existing:
            await self.col.update_one(
                {"_id": existing["_id"]},
                {"$set": doc},
            )
            doc["_id"] = existing["_id"]
            record_id = str(existing["_id"])
        else:
            doc["created_at"] = now
            res = await self.col.insert_one(doc)
            doc["_id"] = res.inserted_id
            record_id = str(res.inserted_id)

        # Store primary name as alias + any extra aliases for unified lookup.
        all_aliases = [anime_name.strip()]
        if aliases:
            all_aliases.extend(a.strip() for a in aliases if a and a.strip())
        saved_aliases: list[str] = []
        for alias in all_aliases:
            norm_alias = normalize_anime_name(alias)
            if not norm_alias:
                continue
            await self.aliases_col.update_one(
                {"normalized_alias": norm_alias},
                {
                    "$set": {
                        "alias": alias,
                        "normalized_alias": norm_alias,
                        "anime_channel_id": record_id,
                        "anime_name": anime_name.strip(),
                        "channel_id": int(channel_id),
                        "updated_at": now,
                    }
                },
                upsert=True,
            )
            if norm_alias != normalized and alias not in saved_aliases:
                saved_aliases.append(alias)

        await self.col.update_one(
            {"_id": doc["_id"]},
            {"$set": {"aliases": saved_aliases}},
        )
        doc["aliases"] = saved_aliases
        return doc

    async def add_alias(self, anime_name_or_norm: str, alias: str) -> bool:
        norm = normalize_anime_name(anime_name_or_norm)
        target = await self.col.find_one({"normalized_name": norm})
        if not target:
            return False
        norm_alias = normalize_anime_name(alias)
        if not norm_alias:
            return False
        await self.aliases_col.update_one(
            {"normalized_alias": norm_alias},
            {
                "$set": {
                    "alias": alias.strip(),
                    "normalized_alias": norm_alias,
                    "anime_channel_id": str(target["_id"]),
                    "anime_name": target["anime_name"],
                    "channel_id": target["channel_id"],
                    "updated_at": utc_now(),
                }
            },
            upsert=True,
        )
        await self.col.update_one(
            {"_id": target["_id"]},
            {"$addToSet": {"aliases": alias.strip()}, "$set": {"updated_at": utc_now()}},
        )
        return True

    async def get_by_name(self, anime_name: str) -> Optional[dict[str, Any]]:
        norm = normalize_anime_name(anime_name)
        doc = await self.col.find_one({"normalized_name": norm})
        if doc:
            return doc
        alias_doc = await self.aliases_col.find_one({"normalized_alias": norm})
        if alias_doc:
            return await self.col.find_one({"channel_id": alias_doc["channel_id"]})
        return None

    async def get_by_channel_id(self, channel_id: int) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"channel_id": int(channel_id)})

    async def list_all(self, *, enabled_only: bool = False) -> list[dict[str, Any]]:
        query = {"enabled": True} if enabled_only else {}
        cursor = self.col.find(query).sort("anime_name", ASCENDING)
        return [doc async for doc in cursor]

    async def list_aliases(self) -> list[dict[str, Any]]:
        cursor = self.aliases_col.find({})
        return [doc async for doc in cursor]

    async def search(self, query_text: str, limit: int = 20) -> list[dict[str, Any]]:
        norm = normalize_anime_name(query_text)
        if not norm:
            return await self.list_all()
        pattern = re.escape(norm)
        cursor = (
            self.col.find(
                {
                    "$or": [
                        {"normalized_name": {"$regex": pattern, "$options": "i"}},
                        {"aliases": {"$regex": re.escape(query_text.strip()), "$options": "i"}},
                    ]
                }
            )
            .sort("anime_name", ASCENDING)
            .limit(limit)
        )
        return [doc async for doc in cursor]

    async def update_field(self, normalized_name: str, fields: dict[str, Any]) -> bool:
        fields["updated_at"] = utc_now()
        res = await self.col.update_one(
            {"normalized_name": normalized_name},
            {"$set": fields},
        )
        return res.matched_count > 0

    async def delete(self, anime_name_or_norm: str) -> bool:
        norm = normalize_anime_name(anime_name_or_norm)
        doc = await self.col.find_one({"normalized_name": norm})
        if not doc:
            return False
        record_id = str(doc["_id"])
        await self.aliases_col.delete_many({"anime_channel_id": record_id})
        await self.col.delete_one({"_id": doc["_id"]})
        return True

    async def count(self) -> int:
        return await self.col.count_documents({})


class MainPostsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def upsert_post(
        self,
        *,
        anime_name: str,
        season: int,
        episode: int,
        channel_id: int,
        message_id: int,
        audio: str = "Hindi [Eng Sub]",
        photo_file_id: Optional[str] = None,
        caption_template: Optional[str] = None,
        quality_note: str = "",
        qualities: Optional[dict[str, str]] = None,
    ) -> dict[str, Any]:
        norm = normalize_anime_name(anime_name)
        now = utc_now()
        existing = await self.col.find_one(
            {"anime_normalized": norm, "season": int(season), "episode": int(episode)}
        )
        if existing:
            update_fields: dict[str, Any] = {
                "channel_id": int(channel_id),
                "message_id": int(message_id),
                "audio": audio,
                "updated_at": now,
            }
            if photo_file_id is not None:
                update_fields["photo_file_id"] = photo_file_id
            if caption_template is not None:
                update_fields["caption_template"] = caption_template
            if quality_note:
                update_fields["quality_note"] = quality_note
            if qualities:
                merged = dict(existing.get("qualities") or {})
                merged.update(qualities)
                update_fields["qualities"] = merged
            await self.col.update_one({"_id": existing["_id"]}, {"$set": update_fields})
            existing.update(update_fields)
            return existing

        doc = {
            "anime_name": anime_name.strip(),
            "anime_normalized": norm,
            "season": int(season),
            "episode": int(episode),
            "channel_id": int(channel_id),
            "message_id": int(message_id),
            "audio": audio,
            "photo_file_id": photo_file_id,
            "caption_template": caption_template,
            "quality_note": quality_note,
            "qualities": dict(qualities or {}),  # {"480p": "<file_token>", ...}
            "created_at": now,
            "updated_at": now,
        }
        res = await self.col.insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc

    async def get(self, anime_name: str, season: int, episode: int) -> Optional[dict[str, Any]]:
        norm = normalize_anime_name(anime_name)
        return await self.col.find_one(
            {"anime_normalized": norm, "season": int(season), "episode": int(episode)}
        )

    async def set_quality_token(
        self,
        anime_name: str,
        season: int,
        episode: int,
        quality: str,
        token: str,
    ) -> Optional[dict[str, Any]]:
        norm = normalize_anime_name(anime_name)
        norm_q = normalize_quality(quality)
        return await self.col.find_one_and_update(
            {"anime_normalized": norm, "season": int(season), "episode": int(episode)},
            {
                "$set": {
                    f"qualities.{norm_q}": token,
                    "updated_at": utc_now(),
                }
            },
            return_document=ReturnDocument.AFTER,
        )

    async def list_latest(self, limit: int = 10) -> list[dict[str, Any]]:
        cursor = self.col.find({}).sort("updated_at", DESCENDING).limit(limit)
        return [doc async for doc in cursor]

    async def count(self) -> int:
        return await self.col.count_documents({})


class FileStoreRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def add(
        self,
        *,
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
        token: Optional[str] = None,
    ) -> dict[str, Any]:
        # Guarantee unique token with collision retry.
        chosen_token = token or generate_token()
        for _ in range(5):
            if await self.col.find_one({"token": chosen_token}) is None:
                break
            chosen_token = generate_token(12)

        doc = build_file_store_doc(
            token=chosen_token,
            file_id=file_id,
            file_unique_id=file_unique_id,
            storage_channel_id=storage_channel_id,
            storage_message_id=storage_message_id,
            anime_name=anime_name,
            season=season,
            episode=episode,
            quality=quality,
            audio=audio,
            filename=filename,
            file_size=file_size,
            main_post_id=main_post_id,
            media_type=media_type,
        )
        res = await self.col.insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc

    async def get_by_token(self, token: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"token": token})

    async def replace(
        self,
        token: str,
        *,
        file_id: str,
        file_unique_id: str,
        storage_channel_id: int,
        storage_message_id: int,
        filename: str,
        file_size: int,
    ) -> Optional[dict[str, Any]]:
        return await self.col.find_one_and_update(
            {"token": token},
            {
                "$set": {
                    "file_id": file_id,
                    "file_unique_id": file_unique_id,
                    "storage_channel_id": int(storage_channel_id),
                    "storage_message_id": int(storage_message_id),
                    "filename": filename,
                    "file_size": int(file_size),
                    "uploaded_at": utc_now(),
                    "available": True,
                    "revoked": False,
                }
            },
            return_document=ReturnDocument.AFTER,
        )

    async def revoke(self, token: str) -> bool:
        res = await self.col.update_one(
            {"token": token},
            {"$set": {"revoked": True, "available": False}},
        )
        return res.matched_count > 0

    async def delete(self, token: str) -> bool:
        res = await self.col.delete_one({"token": token})
        return res.deleted_count > 0

    async def increment_downloads(self, token: str) -> None:
        await self.col.update_one({"token": token}, {"$inc": {"downloads": 1}})

    async def find_by_episode(
        self,
        anime_name: str,
        season: int,
        episode: int,
    ) -> list[dict[str, Any]]:
        norm = normalize_anime_name(anime_name)
        cursor = self.col.find(
            {
                "anime_normalized": norm,
                "season": int(season),
                "episode": int(episode),
                "available": True,
                "revoked": False,
            }
        )
        return [doc async for doc in cursor]

    async def find_for_batch(
        self,
        anime_name: str,
        season: int,
        ep_start: int,
        ep_end: int,
        quality: str,
    ) -> list[dict[str, Any]]:
        norm = normalize_anime_name(anime_name)
        norm_q = normalize_quality(quality)
        cursor = (
            self.col.find(
                {
                    "anime_normalized": norm,
                    "season": int(season),
                    "episode": {"$gte": int(ep_start), "$lte": int(ep_end)},
                    "quality": norm_q,
                    "available": True,
                    "revoked": False,
                }
            )
            .sort("episode", ASCENDING)
        )
        return [doc async for doc in cursor]

    async def search(self, query_text: str, limit: int = 15) -> list[dict[str, Any]]:
        raw = (query_text or "").strip()
        if not raw:
            return await self.list_recent(limit)
        pattern = re.escape(raw)
        cursor = (
            self.col.find(
                {
                    "$or": [
                        {"anime_name": {"$regex": pattern, "$options": "i"}},
                        {"filename": {"$regex": pattern, "$options": "i"}},
                        {"token": raw},
                    ]
                }
            )
            .sort("uploaded_at", DESCENDING)
            .limit(limit)
        )
        return [doc async for doc in cursor]

    async def list_recent(self, limit: int = 15) -> list[dict[str, Any]]:
        cursor = self.col.find({}).sort("uploaded_at", DESCENDING).limit(limit)
        return [doc async for doc in cursor]

    async def count(self) -> int:
        return await self.col.count_documents({"available": True, "revoked": False})

    async def count_episodes(self) -> int:
        pipeline = [
            {"$match": {"available": True, "revoked": False}},
            {
                "$group": {
                    "_id": {
                        "anime": "$anime_normalized",
                        "season": "$season",
                        "episode": "$episode",
                    }
                }
            },
            {"$count": "total"},
        ]
        cursor = await self.col.aggregate(pipeline)
        docs = [doc async for doc in cursor]
        return int(docs[0]["total"]) if docs else 0


class FileBatchesRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def create(
        self,
        *,
        anime_name: str,
        season: int,
        ep_start: int,
        ep_end: int,
        quality: str,
        file_tokens: list[str],
        created_by: int,
        title: Optional[str] = None,
    ) -> dict[str, Any]:
        token = f"b_{generate_token(9)}"
        doc = {
            "token": token,
            "title": title or f"{anime_name} S{season:02d} E{ep_start:02d}-{ep_end:02d} [{quality}]",
            "anime_name": anime_name.strip(),
            "anime_normalized": normalize_anime_name(anime_name),
            "season": int(season),
            "ep_start": int(ep_start),
            "ep_end": int(ep_end),
            "quality": normalize_quality(quality),
            "file_tokens": list(file_tokens),
            "created_by": int(created_by),
            "available": True,
            "created_at": utc_now(),
        }
        res = await self.col.insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc

    async def get_by_token(self, token: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"token": token})

    async def delete(self, token: str) -> bool:
        res = await self.col.delete_one({"token": token})
        return res.deleted_count > 0

    async def list_recent(self, limit: int = 15) -> list[dict[str, Any]]:
        cursor = self.col.find({}).sort("created_at", DESCENDING).limit(limit)
        return [doc async for doc in cursor]


class JobsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def enqueue(self, job_doc: dict[str, Any]) -> dict[str, Any]:
        res = await self.col.insert_one(job_doc)
        job_doc["_id"] = res.inserted_id
        return job_doc

    async def find_by_source(self, source_chat_id: int, source_message_id: int) -> Optional[dict[str, Any]]:
        return await self.col.find_one(
            {
                "source_chat_id": int(source_chat_id),
                "source_message_id": int(source_message_id),
            }
        )

    async def get(self, job_id: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"job_id": job_id})

    async def claim_next(self) -> Optional[dict[str, Any]]:
        """Atomically claim the oldest QUEUED job that has a mapped destination channel."""
        now = utc_now()
        return await self.col.find_one_and_update(
            {
                "stage": JobStage.QUEUED.value,
                "destination_channel_id": {"$ne": None},
            },
            {
                "$set": {
                    "stage": JobStage.DOWNLOADING.value,
                    "started_at": now,
                    "updated_at": now,
                    "progress": 0.0,
                    "error": None,
                }
            },
            sort=[("created_at", ASCENDING)],
            return_document=ReturnDocument.AFTER,
        )

    async def update_stage(
        self,
        job_id: str,
        stage: JobStage | str,
        *,
        progress: Optional[float] = None,
        error: Optional[str] = None,
        extra: Optional[dict[str, Any]] = None,
    ) -> Optional[dict[str, Any]]:
        stage_val = stage.value if isinstance(stage, JobStage) else str(stage)
        fields: dict[str, Any] = {
            "stage": stage_val,
            "updated_at": utc_now(),
        }
        if progress is not None:
            fields["progress"] = float(progress)
        if error is not None:
            fields["error"] = error
        if stage_val in (JobStage.COMPLETED.value, JobStage.FAILED.value, JobStage.CANCELLED.value):
            fields["completed_at"] = utc_now()
        if extra:
            fields.update(extra)
        return await self.col.find_one_and_update(
            {"job_id": job_id},
            {"$set": fields},
            return_document=ReturnDocument.AFTER,
        )

    async def reset_active_to_queued(self) -> int:
        """Recover in-flight jobs safely back to QUEUED on startup/shutdown."""
        res = await self.col.update_many(
            {"stage": {"$in": list(ACTIVE_JOB_STAGES)}},
            {
                "$set": {
                    "stage": JobStage.QUEUED.value,
                    "progress": 0.0,
                    "updated_at": utc_now(),
                }
            },
        )
        return res.modified_count

    async def retry_job(self, job_id: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one_and_update(
            {
                "job_id": job_id,
                "stage": {"$in": [JobStage.FAILED.value, JobStage.CANCELLED.value]},
            },
            {
                "$set": {
                    "stage": JobStage.QUEUED.value,
                    "progress": 0.0,
                    "error": None,
                    "updated_at": utc_now(),
                },
                "$inc": {"retry_count": 1},
            },
            return_document=ReturnDocument.AFTER,
        )

    async def requeue_for_retry(
        self,
        job_id: str,
        *,
        error: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        """Move an active (DOWNLOADING/UPLOADING/etc.) or failed job back to QUEUED for bounded auto-retry."""
        return await self.col.find_one_and_update(
            {
                "job_id": job_id,
                "stage": {"$nin": [JobStage.COMPLETED.value, JobStage.CANCELLED.value]},
            },
            {
                "$set": {
                    "stage": JobStage.QUEUED.value,
                    "progress": 0.0,
                    "error": error[:500] if error else None,
                    "updated_at": utc_now(),
                },
                "$inc": {"retry_count": 1},
            },
            return_document=ReturnDocument.AFTER,
        )

    async def retry_all_failed(self) -> int:
        res = await self.col.update_many(
            {"stage": JobStage.FAILED.value},
            {
                "$set": {
                    "stage": JobStage.QUEUED.value,
                    "progress": 0.0,
                    "error": None,
                    "updated_at": utc_now(),
                },
                "$inc": {"retry_count": 1},
            },
        )
        return res.modified_count

    async def assign_channel_to_unmapped(
        self,
        anime_name: str,
        channel_id: int,
        aliases: Optional[list[str]] = None,
    ) -> int:
        """Assign destination_channel_id to any queued unmapped jobs matching the anime or aliases."""
        norms = [normalize_anime_name(anime_name)]
        if aliases:
            norms.extend(normalize_anime_name(a) for a in aliases if a and a.strip())
        norms = [n for n in set(norms) if n]
        if not norms:
            return 0
        res = await self.col.update_many(
            {
                "stage": JobStage.QUEUED.value,
                "destination_channel_id": None,
                "anime_normalized": {"$in": norms},
            },
            {
                "$set": {
                    "destination_channel_id": int(channel_id),
                    "anime_name": anime_name.strip(),
                    "updated_at": utc_now(),
                }
            },
        )
        return res.modified_count

    async def cancel_job(self, job_id: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one_and_update(
            {
                "job_id": job_id,
                "stage": {"$nin": [JobStage.COMPLETED.value, JobStage.CANCELLED.value]},
            },
            {
                "$set": {
                    "stage": JobStage.CANCELLED.value,
                    "completed_at": utc_now(),
                    "updated_at": utc_now(),
                }
            },
            return_document=ReturnDocument.AFTER,
        )

    async def delete_job(self, job_id: str) -> bool:
        res = await self.col.delete_one({"job_id": job_id})
        return res.deleted_count > 0

    async def clear_completed(self) -> int:
        res = await self.col.delete_many({"stage": JobStage.COMPLETED.value})
        return res.deleted_count

    async def clear_failed(self) -> int:
        res = await self.col.delete_many(
            {"stage": {"$in": [JobStage.FAILED.value, JobStage.CANCELLED.value]}}
        )
        return res.deleted_count

    async def get_current(self) -> Optional[dict[str, Any]]:
        return await self.col.find_one(
            {"stage": {"$in": list(ACTIVE_JOB_STAGES)}},
            sort=[("started_at", DESCENDING)],
        )

    async def list_by_stages(self, stages: list[str], limit: int = 20) -> list[dict[str, Any]]:
        cursor = (
            self.col.find({"stage": {"$in": stages}})
            .sort("created_at", ASCENDING)
            .limit(limit)
        )
        return [doc async for doc in cursor]

    async def list_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        cursor = self.col.find({}).sort("created_at", DESCENDING).limit(limit)
        return [doc async for doc in cursor]

    async def count_by_stage(self) -> dict[str, int]:
        pipeline = [{"$group": {"_id": "$stage", "count": {"$sum": 1}}}]
        cursor = await self.col.aggregate(pipeline)
        return {str(doc["_id"]): int(doc["count"]) async for doc in cursor}


class UnmappedRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def add(
        self,
        *,
        job_id: str,
        anime_name: str,
        filename: str,
        season: int,
        episode: int,
        quality: str,
        reason: str = "No reliable anime channel match",
    ) -> dict[str, Any]:
        doc = {
            "job_id": job_id,
            "anime_name": anime_name,
            "anime_normalized": normalize_anime_name(anime_name),
            "filename": filename,
            "season": int(season),
            "episode": int(episode),
            "quality": normalize_quality(quality),
            "reason": reason,
            "resolved": False,
            "created_at": utc_now(),
        }
        await self.col.update_one({"job_id": job_id}, {"$set": doc}, upsert=True)
        return doc

    async def list_unresolved(self, limit: int = 20) -> list[dict[str, Any]]:
        cursor = (
            self.col.find({"resolved": False})
            .sort("created_at", DESCENDING)
            .limit(limit)
        )
        return [doc async for doc in cursor]

    async def resolve(self, job_id: str, channel_id: int) -> bool:
        res = await self.col.update_one(
            {"job_id": job_id},
            {"$set": {"resolved": True, "assigned_channel_id": int(channel_id), "resolved_at": utc_now()}},
        )
        return res.matched_count > 0

    async def clear_all(self) -> int:
        res = await self.col.delete_many({})
        return res.deleted_count

    async def count_unresolved(self) -> int:
        return await self.col.count_documents({"resolved": False})


class ForceSubRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def add_or_update(
        self,
        *,
        channel_id: int,
        name: str,
        invite_link: str,
        button_label: Optional[str] = None,
        enabled: bool = True,
        order: int = 0,
    ) -> dict[str, Any]:
        doc = {
            "channel_id": int(channel_id),
            "name": name.strip(),
            "invite_link": invite_link.strip(),
            "button_label": (button_label or name).strip(),
            "enabled": bool(enabled),
            "order": int(order),
            "updated_at": utc_now(),
        }
        await self.col.update_one(
            {"channel_id": int(channel_id)},
            {"$set": doc, "$setOnInsert": {"created_at": utc_now()}},
            upsert=True,
        )
        return doc

    async def list_all(self, *, enabled_only: bool = False) -> list[dict[str, Any]]:
        query = {"enabled": True} if enabled_only else {}
        cursor = self.col.find(query).sort([("order", ASCENDING), ("created_at", ASCENDING)])
        return [doc async for doc in cursor]

    async def toggle(self, channel_id: int, enabled: bool) -> bool:
        res = await self.col.update_one(
            {"channel_id": int(channel_id)},
            {"$set": {"enabled": bool(enabled), "updated_at": utc_now()}},
        )
        return res.matched_count > 0

    async def remove(self, channel_id: int) -> bool:
        res = await self.col.delete_one({"channel_id": int(channel_id)})
        return res.deleted_count > 0


class ImageSettingsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def set_image(
        self,
        key: str,
        *,
        file_id: Optional[str] = None,
        url: Optional[str] = None,
    ) -> dict[str, Any]:
        doc = {
            "key": key,
            "file_id": file_id,
            "url": url,
            "updated_at": utc_now(),
        }
        await self.col.update_one({"key": key}, {"$set": doc}, upsert=True)
        return doc

    async def get(self, key: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"key": key})

    async def get_media(self, key: str) -> Optional[str]:
        doc = await self.col.find_one({"key": key})
        if not doc:
            return None
        return doc.get("file_id") or doc.get("url") or None

    async def remove(self, key: str) -> bool:
        res = await self.col.delete_one({"key": key})
        return res.deleted_count > 0


class DeliverySessionsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def create(
        self,
        *,
        session_id: str,
        user_id: int,
        chat_id: int,
        token: str,
        kind: str,  # "file" | "batch"
        delivered_message_ids: list[int],
        warning_message_id: Optional[int],
        expires_at: datetime,
    ) -> dict[str, Any]:
        doc = {
            "session_id": session_id,
            "user_id": int(user_id),
            "chat_id": int(chat_id),
            "token": token,
            "kind": kind,
            "delivered_message_ids": list(delivered_message_ids),
            "warning_message_id": warning_message_id,
            "status": "ACTIVE",
            "created_at": utc_now(),
            "expires_at": expires_at,
        }
        await self.col.insert_one(doc)
        return doc

    async def get(self, session_id: str) -> Optional[dict[str, Any]]:
        return await self.col.find_one({"session_id": session_id})

    async def mark_cleared(self, session_id: str) -> None:
        await self.col.update_one(
            {"session_id": session_id},
            {"$set": {"status": "CLEARED", "cleared_at": utc_now()}},
        )


class ScheduledDeletionsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def schedule(
        self,
        *,
        session_id: str,
        chat_id: int,
        message_ids: list[int],
        token: str,
        kind: str,
        delete_at: datetime,
    ) -> dict[str, Any]:
        doc = {
            "session_id": session_id,
            "chat_id": int(chat_id),
            "message_ids": [int(m) for m in message_ids if m],
            "token": token,
            "kind": kind,
            "delete_at": delete_at,
            "status": "PENDING",
            "created_at": utc_now(),
        }
        res = await self.col.insert_one(doc)
        doc["_id"] = res.inserted_id
        return doc

    async def claim_due(self, now: Optional[datetime] = None) -> list[dict[str, Any]]:
        cutoff = now or utc_now()
        due: list[dict[str, Any]] = []
        cursor = self.col.find({"status": "PENDING", "delete_at": {"$lte": cutoff}}).limit(50)
        async for doc in cursor:
            claimed = await self.col.find_one_and_update(
                {"_id": doc["_id"], "status": "PENDING"},
                {"$set": {"status": "PROCESSING"}},
                return_document=ReturnDocument.AFTER,
            )
            if claimed:
                due.append(claimed)
        return due

    async def mark_done(self, doc_id: Any, status: str = "DONE") -> None:
        await self.col.update_one(
            {"_id": doc_id},
            {"$set": {"status": status, "completed_at": utc_now()}},
        )

    async def count_pending(self) -> int:
        return await self.col.count_documents({"status": "PENDING"})


class ActivityLogsRepository:
    def __init__(self, col: Any) -> None:
        self.col = col

    async def log(self, action: str, actor_id: int, details: str = "") -> None:
        await self.col.insert_one(
            {
                "action": action,
                "actor_id": int(actor_id),
                "details": details[:500],
                "created_at": utc_now(),
            }
        )

    async def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        cursor = self.col.find({}).sort("created_at", DESCENDING).limit(limit)
        return [doc async for doc in cursor]


class Repositories:
    """Facade aggregating all 15 MINAR MongoDB repositories."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.users = UsersRepository(db["users"])
        self.admins = AdminsRepository(db["admins"])
        self.settings = SettingsRepository(db["settings"])
        self.anime_channels = AnimeChannelsRepository(db["anime_channels"], db["anime_aliases"])
        self.main_posts = MainPostsRepository(db["main_posts"])
        self.file_store = FileStoreRepository(db["file_store"])
        self.file_batches = FileBatchesRepository(db["file_batches"])
        self.jobs = JobsRepository(db["processing_jobs"])
        self.unmapped = UnmappedRepository(db["unmapped_animes"])
        self.force_sub = ForceSubRepository(db["force_sub_channels"])
        self.images = ImageSettingsRepository(db["image_settings"])
        self.delivery_sessions = DeliverySessionsRepository(db["delivery_sessions"])
        self.scheduled_deletions = ScheduledDeletionsRepository(db["scheduled_deletions"])
        self.activity_logs = ActivityLogsRepository(db["activity_logs"])
