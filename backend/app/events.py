"""In-memory event store + broadcast hub for the /ws/events channel, backed
by SQLite: alerts are inserted on publish and the recent tail is reloaded on
startup, so /api/events history survives restarts. A safety system without a
record of what happened is useless for post-incident review.
"""

import asyncio
import itertools
import json
import logging
import sqlite3
import threading
import time
import uuid
from collections import deque
from pathlib import Path

from fastapi import WebSocket

from .schemas import AlertEvent, Behavior, Severity, TrackState

logger = logging.getLogger(__name__)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS alerts (
    id TEXT PRIMARY KEY,
    ts REAL NOT NULL,
    track_id INTEGER NOT NULL,
    behavior TEXT NOT NULL,
    severity TEXT NOT NULL,
    confidence REAL NOT NULL,
    bbox TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
"""

_COLS = "id, ts, track_id, behavior, severity, confidence, bbox, reason"


class EventHub:
    def __init__(self, maxlen: int = 300, db_path: Path | None = None) -> None:
        self.events: deque[AlertEvent] = deque(maxlen=maxlen)
        self._clients: set[WebSocket] = set()
        self._counter = itertools.count(1)
        self._db: sqlite3.Connection | None = None
        self._db_lock = threading.Lock()
        if db_path is not None:
            self._db = sqlite3.connect(str(db_path), check_same_thread=False)
            with self._db_lock:
                self._db.executescript(_SCHEMA)
            self._load(maxlen)

    def _load(self, maxlen: int) -> None:
        """Replay the most recent alerts into memory (oldest first)."""
        with self._db_lock:
            rows = self._db.execute(
                f"SELECT {_COLS} FROM alerts ORDER BY ts DESC LIMIT ?", (maxlen,)
            ).fetchall()
        for r in reversed(rows):
            self.events.append(self._row_to_alert(r))
        if rows:
            logger.info("reloaded %d alerts from sqlite", len(rows))

    @staticmethod
    def _row_to_alert(r: tuple) -> AlertEvent:
        return AlertEvent(
            id=r[0], ts=r[1], track_id=r[2], behavior=Behavior(r[3]),
            severity=Severity(r[4]), confidence=r[5], bbox=json.loads(r[6]), reason=r[7],
        )

    # -- websocket plumbing ---------------------------------------------------
    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)
        # bring the newcomer up to date
        await ws.send_json({"type": "history", "events": [e.model_dump(mode="json") for e in self.events]})

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def _broadcast(self, payload: dict) -> None:
        dead: list[WebSocket] = []
        for ws in self._clients:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    # -- public API (called from the analyzer thread) --------------------------
    def publish_detections(self, tracks: list[TrackState]) -> None:
        """Fire-and-forget from a worker thread onto the event loop."""
        self._submit({"type": "detections", "ts": time.time(), "detections": [t.model_dump(mode="json") for t in tracks]})

    def publish_alert(self, alert: AlertEvent) -> None:
        self.events.append(alert)
        if self._db is not None:
            with self._db_lock:
                self._db.execute(
                    f"INSERT OR REPLACE INTO alerts ({_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (alert.id, alert.ts, alert.track_id, alert.behavior.value,
                     alert.severity.value, alert.confidence, json.dumps(alert.bbox), alert.reason),
                )
                self._db.commit()  # durable per alert: an incident record must survive a crash
        self._submit({"type": "alert", "alert": alert.model_dump(mode="json")})

    def close(self) -> None:
        if self._db is not None:
            with self._db_lock:
                self._db.close()
            self._db = None

    def _submit(self, payload: dict) -> None:
        loop = self._get_loop()
        if loop is None:
            return
        asyncio.run_coroutine_threadsafe(self._broadcast(payload), loop)

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    _loop: asyncio.AbstractEventLoop | None = None

    def _get_loop(self) -> asyncio.AbstractEventLoop | None:
        return self._loop

    def next_id(self) -> str:
        return f"{int(time.time())}-{uuid.uuid4().hex[:8]}-{next(self._counter)}"
