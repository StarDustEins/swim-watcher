"""Demo-cycle regression: one full 64s scripted cycle must produce the expected
alert pattern through the REAL cascade path (DemoBoxDetector -> FSM -> ghost
watch), with geometry EMA smoothing applied. Guards the FSM thresholds against
smoothing/tuning changes.

Run: PYTHONPATH=. uv run python tests/test_demo_cycle.py
"""

import numpy as np

from app.ai.cascade import CascadeAnalyzer
from app.ai.detector import RawDetection
from app.ai.mock import MockProvider
from app.config import settings
from app.events import EventHub
from app.schemas import Severity, SourceKind
from app.video.demo import DemoSource

settings.vlm_confirm = False  # FSM + ghost logic only; VLM fusion tested elsewhere

FRAME = np.zeros((720, 1280, 3), dtype=np.uint8)
W, H = 1280, 720


class DemoManager:
    kind = SourceKind.DEMO
    t = 0.0

    def demo_state(self, _t):
        return demo.person_states(self.t)


demo = DemoSource()
hub = EventHub()
alerts: list = []
hub.publish_alert = alerts.append
hub.publish_detections = lambda tracks: None
an = CascadeAnalyzer(DemoManager(), MockProvider(), hub)


def dets_at(t: float) -> list[RawDetection]:
    DemoManager.t = t
    out = []
    for i, s in enumerate(demo.person_states(t)):
        if s["bbox"] is None:
            continue
        b = s["bbox"]
        out.append(RawDetection(track_id=i + 1, bbox=[b[0] / W * 1000, b[1] / H * 1000, b[2] / W * 1000, b[3] / H * 1000], confidence=0.9))
    return out


def run_cycle(seconds: float = 130.0) -> None:
    t = 0.0
    while t < seconds:
        an._process(FRAME, dets_at(t), t)
        t += 0.1


def test_demo_cycle_alerts():
    run_cycle()
    by_track: dict[int, list] = {}
    for a in alerts:
        by_track.setdefault(a.track_id, []).append(a.severity)

    # track 1 (lap swimmer): never alerts — the zero-false-positive guard
    assert 1 not in by_track, f"normal swimmer must never alert, got {by_track.get(1)}"
    # tracks 2/3 (rough players): orange
    assert any(Severity.ORANGE in by_track.get(t, []) for t in (2, 3)), f"players must alert orange: {by_track}"
    # track 4 (cramp): at least orange
    assert Severity.ORANGE in by_track.get(4, []), f"cramp must alert orange: {by_track.get(4)}"
    # track 5 (distress): red
    assert Severity.RED in by_track.get(5, []), f"distress must alert red: {by_track.get(5)}"
    # track 6 (diver): ghost orange AND red across two submersions
    sev6 = by_track.get(6, [])
    assert Severity.ORANGE in sev6 and Severity.RED in sev6, f"diver ghost must escalate orange->red: {sev6}"
    # diver's red reason must be the factual ghost wording
    ghost_reds = [a for a in alerts if a.track_id == 6 and a.severity == Severity.RED]
    assert any("未复浮" in a.reason for a in ghost_reds), ghost_reds
    print("ok: demo cycle alert pattern", {k: [s.value for s in v] for k, v in sorted(by_track.items())})


if __name__ == "__main__":
    test_demo_cycle_alerts()
    print("demo cycle test passed")
