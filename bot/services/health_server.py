"""Lightweight optional HTTP health-check server for Render Web Service deployments.

Render injects the `PORT` environment variable automatically when a service is deployed
as a Web Service (including the Free tier). When `PORT` is unset (e.g. Background Worker),
this server stays disabled.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Callable, Optional

logger = logging.getLogger(__name__)


def get_render_port() -> Optional[int]:
    """Return the platform-injected PORT integer if present and valid."""
    raw = (os.environ.get("PORT") or "").strip()
    if not raw:
        return None
    try:
        port = int(raw)
        if 1 <= port <= 65535:
            return port
    except ValueError:
        logger.warning("Ignoring invalid PORT value: %r", raw)
    return None


class HealthServer:
    """Minimal asyncio HTTP server responding 200 OK to GET/HEAD health checks."""

    def __init__(
        self,
        port: int,
        *,
        host: str = "0.0.0.0",
        status_provider: Optional[Callable[[], dict[str, object]]] = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self._status_provider = status_provider
        self._server: Optional[asyncio.AbstractServer] = None

    async def start(self) -> None:
        if self._server is not None:
            return
        self._server = await asyncio.start_server(
            self._handle_client,
            host=self.host,
            port=self.port,
        )
        logger.info("Health-check server listening on %s:%d", self.host, self.port)

    async def stop(self) -> None:
        if self._server is None:
            return
        self._server.close()
        try:
            await self._server.wait_closed()
        except Exception:
            pass
        self._server = None
        logger.info("Health-check server stopped.")

    async def _handle_client(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            request_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
            # Drain remaining headers without blocking on keep-alive.
            while True:
                header = await asyncio.wait_for(reader.readline(), timeout=2.0)
                if not header or header in (b"\r\n", b"\n"):
                    break

            parts = request_line.decode("ascii", errors="ignore").strip().split()
            method = parts[0].upper() if parts else "GET"

            payload_dict: dict[str, object] = {"status": "ok", "service": "MINAR"}
            if self._status_provider is not None:
                try:
                    payload_dict.update(self._status_provider())
                except Exception:
                    pass
            body = json.dumps(payload_dict).encode("utf-8")

            headers = (
                "HTTP/1.1 200 OK\r\n"
                "Content-Type: application/json\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Connection: close\r\n"
                "\r\n"
            ).encode("ascii")

            writer.write(headers)
            if method != "HEAD":
                writer.write(body)
            await writer.drain()
        except Exception:
            pass
        finally:
            try:
                writer.close()
                await writer.wait_closed()
            except Exception:
                pass
