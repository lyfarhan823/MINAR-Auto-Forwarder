"""Async MongoDB Atlas connection using PyMongo AsyncMongoClient."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional
from urllib.parse import urlparse

import certifi
from pymongo import AsyncMongoClient
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError

logger = logging.getLogger(__name__)

DEFAULT_DB_NAME = "minar"


def extract_database_name(database_url: str, default: str = DEFAULT_DB_NAME) -> str:
    """Extract the database name from a MongoDB URI, falling back safely."""
    try:
        parsed = urlparse(database_url)
        db_name = (parsed.path or "").lstrip("/").split("?")[0].strip()
        if db_name:
            return db_name
    except Exception:
        pass
    return default


class Database:
    """Manages lifecycle of the AsyncMongoClient and exposes collection access."""

    def __init__(self, database_url: str, db_name: Optional[str] = None) -> None:
        self._database_url = database_url
        self.db_name = db_name or extract_database_name(database_url)
        self.client: Optional[AsyncMongoClient[dict[str, Any]]] = None
        self.db: Optional[AsyncDatabase[dict[str, Any]]] = None

    async def connect(self, *, max_attempts: int = 5, base_delay: float = 2.0) -> AsyncDatabase[dict[str, Any]]:
        """Connect to MongoDB Atlas with retry/backoff and TLS verification."""
        kwargs: dict[str, Any] = {
            "serverSelectionTimeoutMS": 15000,
            "connectTimeoutMS": 15000,
            "socketTimeoutMS": 30000,
            "retryWrites": True,
            "tz_aware": True,
        }
        if self._database_url.startswith("mongodb+srv://") or "tls=true" in self._database_url.lower() or "ssl=true" in self._database_url.lower():
            kwargs["tlsCAFile"] = certifi.where()

        last_exc: Optional[Exception] = None
        for attempt in range(1, max_attempts + 1):
            try:
                self.client = AsyncMongoClient(self._database_url, **kwargs)
                self.db = self.client[self.db_name]
                await self.client.admin.command("ping")
                logger.info("Connected to MongoDB database '%s'.", self.db_name)
                return self.db
            except (PyMongoError, OSError, asyncio.TimeoutError) as exc:
                last_exc = exc
                logger.warning(
                    "MongoDB connection attempt %d/%d failed: %s",
                    attempt,
                    max_attempts,
                    exc,
                )
                if self.client is not None:
                    try:
                        await self.client.close()
                    except Exception:
                        pass
                    self.client = None
                    self.db = None
                if attempt < max_attempts:
                    await asyncio.sleep(base_delay * attempt)

        raise RuntimeError(
            f"Unable to connect to MongoDB after {max_attempts} attempts."
        ) from last_exc

    async def close(self) -> None:
        if self.client is not None:
            try:
                await self.client.close()
                logger.info("MongoDB connection closed.")
            except Exception:
                logger.warning("Error closing MongoDB connection.", exc_info=True)
            finally:
                self.client = None
                self.db = None

    def get_collection(self, name: str) -> Any:
        if self.db is None:
            raise RuntimeError("Database is not connected.")
        return self.db[name]
