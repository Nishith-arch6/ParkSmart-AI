"""WebSocket connection manager for real-time parking slot, activity, and reservation broadcasts."""

from __future__ import annotations

import asyncio
import contextlib
from collections import deque
from datetime import datetime, timezone
from typing import Any

from fastapi import WebSocket


class ParkingWebSocketManager:
    """Tracks connected WebSocket clients, event history, and broadcasts live updates."""

    def __init__(self, max_history: int = 80) -> None:
        self._connections: set[WebSocket] = set()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=max_history)

    async def connect(self, websocket: WebSocket) -> None:
        """Accept and register a WebSocket client."""
        with contextlib.suppress(RuntimeError):
            self._loop = asyncio.get_running_loop()
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        """Remove a disconnected WebSocket client."""
        self._connections.discard(websocket)

    def get_recent_events(self, limit: int = 30) -> list[dict[str, Any]]:
        """Return most recent recorded system events (newest first)."""
        items = list(self._recent_events)
        items.reverse()
        return items[:limit]

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        """Record and broadcast a structured JSON event to all connected clients safely."""
        message = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "payload": payload,
        }
        self._recent_events.append(message)
        if not self._connections:
            return
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._connections.discard(ws)

    def broadcast_sync(self, event_type: str, payload: dict[str, Any]) -> None:
        """Record event immediately and schedule broadcast from sync worker threads safely."""
        message = {
            "event": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "payload": payload,
        }
        self._recent_events.append(message)
        if not self._connections:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._send_prepared(message))
            return
        except RuntimeError:
            pass

        if self._loop is not None and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self._send_prepared(message), self._loop)

    async def _send_prepared(self, message: dict[str, Any]) -> None:
        if not self._connections:
            return
        stale: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._connections.discard(ws)
