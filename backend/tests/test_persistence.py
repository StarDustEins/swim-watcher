"""Alert persistence: SQLite audit store write + reload across restart.

Run: PYTHONPATH=. uv run python tests/test_persistence.py
"""

import sqlite3
import tempfile
import time
from pathlib import Path

from app.events import EventHub
from app.schemas import AlertEvent, Behavior, Severity


def _alert(i: int, ts: float | None = None) -> AlertEvent:
    return AlertEvent(
        id=f"t-{i}", ts=ts or time.time(), track_id=i, behavior=Behavior.DROWNING,
        severity=Severity.RED, confidence=0.9, bbox=[1.0, 2.0, 3.0, 4.0], reason=f"测试告警{i}",
    )


def test_write_and_reload():
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "alerts.db"
        hub = EventHub(db_path=db)
        hub.publish_alert(_alert(1))
        hub.publish_alert(_alert(2))
        hub.close()
        rows = sqlite3.connect(str(db)).execute("SELECT behavior, reason FROM alerts ORDER BY ts").fetchall()
        assert rows == [("drowning", "测试告警1"), ("drowning", "测试告警2")], rows

        # simulate restart: fresh hub over the same db
        hub2 = EventHub(db_path=db)
        assert len(hub2.events) == 2, "history must survive restart"
        assert hub2.events[1].id == "t-2"
        assert hub2.events[0].behavior == Behavior.DROWNING
        hub2.close()
    print("ok: alerts stored in sqlite and reloaded on restart")


def test_reload_tail_order_and_limit():
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "alerts.db"
        hub = EventHub(db_path=db)
        for i in range(10):
            hub.publish_alert(_alert(i, ts=1000.0 + i))
        hub.close()
        hub2 = EventHub(maxlen=3, db_path=db)
        assert [e.id for e in hub2.events] == ["t-7", "t-8", "t-9"], \
            f"reload must take the most recent, oldest first: {[e.id for e in hub2.events]}"
        hub2.close()
    print("ok: reload takes most-recent tail in chronological order")


def test_no_db_still_works():
    hub = EventHub()  # in-memory only
    hub.publish_alert(_alert(1))
    assert len(hub.events) == 1
    hub.close()
    print("ok: in-memory-only mode unaffected")


if __name__ == "__main__":
    test_write_and_reload()
    test_reload_tail_order_and_limit()
    test_no_db_still_works()
    print("all persistence tests passed")
