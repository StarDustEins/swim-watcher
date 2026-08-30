"""Submersion-ghost integration test (no pytest needed; run with `uv run python tests/test_submersion.py`).

Drives CascadeAnalyzer._process directly with scripted detections and asserts
the full lifeguard loop:

  mid-pool disappearance -> ghost -> orange (10s) -> red (25s) -> resurface clears
  edge disappearance      -> no ghost, plain prune
  young-track disappearance -> no ghost (tracker spawn noise)
"""

import time

import numpy as np

from app.ai.cascade import CascadeAnalyzer
from app.ai.detector import RawDetection
from app.ai.mock import MockProvider
from app.config import settings
from app.events import EventHub
from app.schemas import Severity, SourceKind

# fast-forward thresholds for the test
settings.submerge_min_age_s = 1.0
settings.submerge_orange_s = 2.0
settings.submerge_red_s = 4.0
settings.resurface_dist = 150.0
settings.vlm_confirm = False

FRAME = np.zeros((720, 1280, 3), dtype=np.uint8)


class StubManager:
    kind = SourceKind.FILE  # not DEMO, so _get_detector paths don't matter

    def demo_state(self, t):
        return None


def make_analyzer():
    hub = EventHub()
    alerts = []
    hub.publish_alert = alerts.append  # capture instead of broadcasting
    published = []
    hub.publish_detections = lambda tracks: published.append(tracks)
    return CascadeAnalyzer(StubManager(), MockProvider(), hub), alerts, published


def feed(an, dets, t):
    an._process(FRAME, dets, t)


def test_ghost_escalation_and_resurface():
    an, alerts, published = make_analyzer()
    t = 1000.0
    det = RawDetection(track_id=1, bbox=[400, 400, 500, 600], confidence=0.9)
    for _ in range(20):  # 2s visible -> track ages past submerge_min_age_s
        feed(an, [det], t)
        t += 0.1
    tr = an._tracks[1]
    assert tr.ghost_since is None

    # disappear mid-pool
    feed(an, [], t)
    assert tr.ghost_since is not None, "mid-pool disappearance must start a ghost watch"
    t += 0.1
    for _ in range(24):  # +2.4s -> past orange threshold
        feed(an, [], t)
        t += 0.1
    sev = [a.severity for a in alerts]
    assert Severity.ORANGE in sev, f"expected orange alert, got {sev}"
    assert any("消失" in a.reason for a in alerts)

    for _ in range(25):  # +2.5s -> past red threshold
        feed(an, [], t)
        t += 0.1
    sev = [a.severity for a in alerts]
    assert Severity.RED in sev, f"expected red alert after orange, got {sev}"
    red = [a for a in alerts if a.severity == Severity.RED][0]
    assert "未复浮" in red.reason

    # ghost published as a pending box at the last-seen position
    ghost_states = [s for batch in published for s in batch if s.track_id == 1 and s.pending]
    assert ghost_states, "ghost must stay published (pending) while missing"

    # a person appears at the last-known spot -> ghost cleared (resurfaced)
    feed(an, [RawDetection(track_id=7, bbox=[410, 410, 510, 610], confidence=0.9)], t)
    assert 1 not in an._tracks, "resurface must clear the ghost"
    print("ok: ghost escalation orange->red->cleared")


def test_edge_disappearance_no_ghost():
    an, _, _ = make_analyzer()
    t = 2000.0
    # near the top water edge: climbing out zone (exit_margin=60)
    det = RawDetection(track_id=1, bbox=[400, 195, 500, 260], confidence=0.9)
    for _ in range(20):
        feed(an, [det], t)
        t += 0.1
    feed(an, [], t)
    tr = an._tracks[1]
    assert tr.ghost_since is None, "edge disappearance must NOT start a ghost watch"
    print("ok: edge disappearance = climbed out, no ghost")


def test_young_track_no_ghost():
    an, _, _ = make_analyzer()
    t = 3000.0
    det = RawDetection(track_id=1, bbox=[400, 400, 500, 600], confidence=0.9)
    for _ in range(5):  # 0.5s old: below submerge_min_age_s
        feed(an, [det], t)
        t += 0.1
    feed(an, [], t)
    tr = an._tracks[1]
    assert tr.ghost_since is None, "spawn-noise track must NOT become a ghost"
    print("ok: young track disappearance = tracker noise, no ghost")


def test_same_id_resurface_clears_ghost():
    an, alerts, _ = make_analyzer()
    t = 4000.0
    det = RawDetection(track_id=3, bbox=[400, 400, 500, 600], confidence=0.9)
    for _ in range(20):
        feed(an, [det], t)
        t += 0.1
    feed(an, [], t)
    assert an._tracks[3].ghost_since is not None
    t += 1.0  # still under the orange threshold
    feed(an, [det], t)  # same id back (short dropout)
    assert an._tracks[3].ghost_since is None, "same-id return must clear the ghost watch"
    assert not alerts, f"no alerts expected for a 1s dropout, got {alerts}"
    print("ok: same-id resurface clears watch, no alert")


def test_vlm_queue_prioritizes_red():
    """Lifeguard attention allocation: red-track VLM jobs jump ahead of orange."""
    settings.vlm_confirm = True
    an, _, _ = make_analyzer()
    t = 5000.0
    det_orange = RawDetection(track_id=1, bbox=[100, 300, 200, 460], confidence=0.9)
    det_red = RawDetection(track_id=2, bbox=[600, 400, 700, 560], confidence=0.9)
    for _ in range(50):  # age both tracks past TRACK_TTL_S
        feed(an, [det_orange, det_red], t)
        t += 0.1
    an._tracks[1].fsm.state = "suspicious"
    an._tracks[2].fsm.state = "drowning"
    while not an._vlm_queue.empty():  # drain anything queued while aging
        an._vlm_queue.get_nowait()
    an._maybe_confirm(an._tracks[1], FRAME, t)  # orange queued first
    an._maybe_confirm(an._tracks[2], FRAME, t)  # red queued second
    first = an._vlm_queue.get_nowait()
    assert first[2] == 2, f"red track must jump the queue, got track {first[2]}"
    print("ok: red VLM jobs jump ahead of orange")
    settings.vlm_confirm = False


def test_deck_person_never_tracked():
    """A person on the deck (outside the pool ROI) is never tracked or alerted."""
    an, alerts, _ = make_analyzer()
    t = 6000.0
    # default ROI top edge is y=200; this box's center (cy=115) is on the deck
    det = RawDetection(track_id=1, bbox=[400, 50, 500, 180], confidence=0.9)
    for _ in range(50):
        feed(an, [det], t)
        t += 0.1
    assert 1 not in an._tracks, "out-of-water person must not be tracked"
    assert not alerts, f"no alerts expected for deck people, got {alerts}"
    print("ok: deck people are ignored entirely")


if __name__ == "__main__":
    test_ghost_escalation_and_resurface()
    test_edge_disappearance_no_ghost()
    test_young_track_no_ghost()
    test_same_id_resurface_clears_ghost()
    test_vlm_queue_prioritizes_red()
    test_deck_person_never_tracked()
    print("all submersion tests passed")
