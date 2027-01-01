"""Shared runtime application context passed to all handlers."""

from __future__ import annotations

from dataclasses import dataclass

from pyrogram import Client

from bot.config import Config
from bot.database.connection import Database
from bot.database.repositories import Repositories
from bot.services.auto_delete import AutoDeleteWorker
from bot.services.file_store import FileStoreService
from bot.services.post_manager import PostManager
from bot.services.queue import QueueWorker
from bot.services.state_manager import StateManager


@dataclass
class AppContext:
    config: Config
    client: Client
    db: Database
    repos: Repositories
    file_store: FileStoreService
    post_manager: PostManager
    queue_worker: QueueWorker
    auto_delete: AutoDeleteWorker
    states: StateManager
    bot_username: str = ""
