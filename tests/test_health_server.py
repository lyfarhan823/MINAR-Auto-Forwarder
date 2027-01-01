"""Tests for the optional Render Web Service HTTP health-check server."""

from __future__ import annotations

import asyncio
import json

from bot.services.health_server import HealthServer, get_render_port


def test_get_render_port_parsing(monkeypatch) -> None:
    monkeypatch.delenv("PORT", raising=False)
    assert get_render_port() is None

    monkeypatch.setenv("PORT", "10000")
    assert get_render_port() == 10000

    monkeypatch.setenv("PORT", "invalid")
    assert get_render_port() is None


async def test_health_server_responds_200_get_and_head() -> None:
    server = HealthServer(
        port=0,
        status_provider=lambda: {"bot": "minar_test", "active_job": "idle"},
    )
    await server.start()
    try:
        assert server._server is not None
        actual_port = server._server.sockets[0].getsockname()[1]

        # GET request
        reader, writer = await asyncio.open_connection("127.0.0.1", actual_port)
        writer.write(b"GET /health HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(), timeout=5.0)
        writer.close()
        await writer.wait_closed()

        head, _, body = raw.partition(b"\r\n\r\n")
        assert b"200 OK" in head
        payload = json.loads(body.decode("utf-8"))
        assert payload["status"] == "ok"
        assert payload["bot"] == "minar_test"

        # HEAD request
        reader, writer = await asyncio.open_connection("127.0.0.1", actual_port)
        writer.write(b"HEAD / HTTP/1.1\r\nHost: localhost\r\n\r\n")
        await writer.drain()
        raw_head = await asyncio.wait_for(reader.read(), timeout=5.0)
        writer.close()
        await writer.wait_closed()
        head_only, _, empty_body = raw_head.partition(b"\r\n\r\n")
        assert b"200 OK" in head_only
        assert empty_body == b""
    finally:
        await server.stop()
