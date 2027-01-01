"""MINAR main entrypoint with MongoDB bootstrap, command scopes, and graceful shutdown."""

from __future__ import annotations

import asyncio
import logging
import signal
import sys

from pyrogram import Client
from pyrogram.errors import RPCError
from pyrogram.types import BotCommand, BotCommandScopeChat, BotCommandScopeDefault

from bot.client import create_client
from bot.config import ConfigError, load_config
from bot.context import AppContext
from bot.database.connection import Database
from bot.database.indexes import ensure_indexes
from bot.database.repositories import Repositories
from bot.handlers import register_all_handlers
from bot.services.auto_delete import AutoDeleteWorker
from bot.services.encoder import ffmpeg_available
from bot.services.file_store import FileStoreService
from bot.services.health_server import HealthServer, get_render_port
from bot.services.post_manager import PostManager
from bot.services.queue import QueueWorker
from bot.services.state_manager import StateManager
from bot.services.system_monitor import get_system_stats
from bot.utils.logging import setup_logging

logger = logging.getLogger("minar.main")

PUBLIC_COMMANDS = [
    BotCommand("start", "Open MINAR"),
    BotCommand("help", "User guide"),
    BotCommand("about", "Bot information"),
    BotCommand("latest", "Latest available episodes"),
    BotCommand("channels", "Available anime channels"),
]

ADMIN_COMMANDS = PUBLIC_COMMANDS + [
    BotCommand("admin", "Open admin panel"),
    BotCommand("upload", "Start file processing"),
    BotCommand("queue", "View processing queue"),
    BotCommand("current", "View current job"),
    BotCommand("pause", "Pause queue"),
    BotCommand("resume", "Resume queue"),
    BotCommand("retry", "Retry failed job"),
    BotCommand("cancel", "Cancel selected job"),
    BotCommand("set_main", "Set main channel"),
    BotCommand("get_main", "View main channel"),
    BotCommand("remove_main", "Remove main channel"),
    BotCommand("set_storage", "Set file-store channel"),
    BotCommand("setchannel", "Add anime channel"),
    BotCommand("listchannels", "List anime channels"),
    BotCommand("delchannel", "Remove anime channel"),
    BotCommand("invite", "Set channel invite link"),
    BotCommand("unmapped", "View unmapped anime"),
    BotCommand("clearunmapped", "Clear unmapped entries"),
    BotCommand("genlink", "Generate single file link"),
    BotCommand("batch", "Generate batch link"),
    BotCommand("files", "Browse file store"),
    BotCommand("users", "View user statistics"),
    BotCommand("force", "Manage force subscription"),
    BotCommand("images", "Manage images"),
    BotCommand("settings", "Bot settings"),
    BotCommand("stats", "System statistics"),
]

OWNER_COMMANDS = ADMIN_COMMANDS + [
    BotCommand("addadmin", "Add admin"),
    BotCommand("deladmin", "Remove admin"),
    BotCommand("admins", "List admins"),
    BotCommand("backup", "Export database configuration"),
]


async def _register_bot_commands(app: Client, owner_id: int, repos: Repositories) -> None:
    try:
        await app.set_bot_commands(PUBLIC_COMMANDS, scope=BotCommandScopeDefault())
    except RPCError as exc:
        logger.warning("Could not set default bot commands: %s", exc)

    try:
        await app.set_bot_commands(OWNER_COMMANDS, scope=BotCommandScopeChat(owner_id))
    except RPCError as exc:
        logger.debug("Owner command scope deferred until owner starts bot: %s", exc)

    try:
        admins = await repos.admins.list_all()
        for adm in admins:
            if not adm.get("enabled", True):
                continue
            try:
                await app.set_bot_commands(
                    ADMIN_COMMANDS, scope=BotCommandScopeChat(int(adm["user_id"]))
                )
            except RPCError:
                pass
    except Exception:
        pass


async def run() -> None:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"CONFIGURATION ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    setup_logging(secrets=config.masked_secrets)
    logger.info("Starting MINAR Auto Forwarder & File Store Bot...")

    if not ffmpeg_available():
        logger.warning("FFmpeg/FFprobe not found on PATH. Encoding will fail until installed.")

    state_holder: dict[str, object] = {"ready": False, "bot": None, "active_job": None}

    queue_worker_ref: list[QueueWorker] = []

    def _health_status() -> dict[str, object]:
        stats = get_system_stats(config.temp_dir)
        active = queue_worker_ref[0].active_job_id if queue_worker_ref else None
        return {
            "ready": state_holder["ready"],
            "bot": state_holder["bot"],
            "active_job": active or "idle",
            "uptime_seconds": round(stats.uptime_seconds, 1),
        }

    health_server: HealthServer | None = None
    render_port = get_render_port()
    if render_port is not None:
        health_server = HealthServer(port=render_port, status_provider=_health_status)
        await health_server.start()

    db = Database(config.database_url)
    database = await db.connect()
    await ensure_indexes(database)

    repos = Repositories(database)
    await repos.settings.ensure_defaults()

    app = create_client(config)
    file_store_service = FileStoreService(app, repos)
    post_manager = PostManager(app, repos)
    states = StateManager()
    auto_delete = AutoDeleteWorker(app, repos)
    queue_worker = QueueWorker(app, repos, config, file_store_service, post_manager)
    queue_worker_ref.append(queue_worker)

    ctx = AppContext(
        config=config,
        client=app,
        db=db,
        repos=repos,
        file_store=file_store_service,
        post_manager=post_manager,
        queue_worker=queue_worker,
        auto_delete=auto_delete,
        states=states,
    )
    register_all_handlers(app, ctx)

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()

    def _signal_handler(sig_name: str) -> None:
        logger.info("Received %s — initiating graceful shutdown...", sig_name)
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler, sig.name)
        except NotImplementedError:
            pass

    await app.start()
    try:
        me = await app.get_me()
        ctx.bot_username = (me.username or "").lstrip("@")
        post_manager.set_bot_username(ctx.bot_username)
        state_holder["bot"] = ctx.bot_username
        state_holder["ready"] = True
        logger.info("MINAR authenticated as @%s (id=%s)", ctx.bot_username, me.id)

        await _register_bot_commands(app, config.owner_id, repos)
        await queue_worker.start()
        auto_delete.start()

        await stop_event.wait()
    finally:
        logger.info("Shutting down background workers...")
        state_holder["ready"] = False
        await queue_worker.stop()
        await auto_delete.stop()
        try:
            await app.stop()
        except Exception:
            pass
        await db.close()
        if health_server is not None:
            await health_server.stop()
        logger.info("MINAR stopped cleanly.")


def main() -> None:
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
