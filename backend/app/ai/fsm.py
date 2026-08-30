"""Per-track temporal finite-state machine.

Consumes raw per-frame boxes (normalized 0-1000) and infers suspicion purely
from geometry over a sliding window, following the temporal-modeling consensus
in recent literature (motion pattern transitions beat single-frame cues):

  - path:      cumulative center travel over the window (oscillation energy)
  - disp:      net displacement over the window
  - sink:      downward drift of the center (cy grows toward the bottom)
  - proximity: distance to the nearest other track

State graph (with enter/exit hysteresis to debounce):

    NORMAL ⇄ SUSPICIOUS ⇄ STRUGGLING / DROWNING
           ↘ PLAYING (pairwise: close + both oscillating)

The FSM only decides *suspicion level and timing*; the VLM layer can override
the behavior label (e.g. cramp vs struggling) for confirmed episodes.
"""

from collections import deque
from dataclasses import dataclass, field

from ..schemas import Behavior, Severity

WINDOW_S = 2.0
ENTER_FRAMES = 6  # consecutive qualifying frames to enter an orange state
ESCALATE_FRAMES = 3  # faster escalation into red states (safety-first)
EXIT_FRAMES = 15  # consecutive clean frames to fall back to NORMAL
MIN_AGE_FOR_RED_S = 2.5  # new tracks cannot go red before this age (kills spawn noise)

# geometry thresholds in normalized 0-1000 space, per WINDOW_S
PATH_STRUGGLE = 180.0  # high travel, small net displacement -> 原地扑腾
PATH_SUSPICIOUS = 120.0
DISP_MAX = 60.0  # "in place" if net displacement below this
SINK_DROWN = 70.0  # downward drift over the window -> 下沉
SINK_GROWTH_VETO = 1.15  # area grew more than this over the window -> approaching
                         # the camera, not sinking: veto the sink rule
PATH_MAX_DROWN = 110.0  # drowning = low self-directed motion
PATH_STILL = 35.0  # near-motionless (overhead submersion cue)
AREA_SHRINK = 0.7  # box area below this fraction of window max -> submerging
PAIR_DIST = 110.0  # centers closer than this may be 打闹
PATH_PAIR = 130.0

FSM_BEHAVIOR = {
    "struggling": (Behavior.STRUGGLING, Severity.RED),
    "drowning": (Behavior.DROWNING, Severity.RED),
    "playing": (Behavior.PLAYING, Severity.ORANGE),
    "suspicious": (Behavior.SUSPICIOUS, Severity.ORANGE),
    "normal": (Behavior.NORMAL, Severity.NONE),
}


def _center(bbox: list[float]) -> tuple[float, float]:
    return (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2


@dataclass
class TrackFSM:
    track_id: int
    history: deque = field(default_factory=lambda: deque(maxlen=64))
    state: str = "normal"
    _enter_count: int = 0
    _exit_count: int = 0
    _candidate: str = "normal"
    _first_t: float = -1.0

    def age(self, t: float) -> float:
        return 0.0 if self._first_t < 0 else t - self._first_t

    def update(self, t: float, bbox: list[float], others: list[list[float]]) -> str:
        """Feed one frame; returns the current state after hysteresis.

        Policy: red states (drowning/struggling) escalate fast (ESCALATE_FRAMES,
        safety-first), orange states need the full hold, returning to NORMAL is
        deliberately slow to avoid flicker. Fresh tracks may only reach orange
        until MIN_AGE_FOR_RED_S — tracker spawn noise often looks like drowning.
        """
        if self._first_t < 0:
            self._first_t = t
        self.history.append((t, bbox))
        while self.history and t - self.history[0][0] > WINDOW_S:
            self.history.popleft()
        candidate = self._classify_window(others)
        if candidate in ("struggling", "drowning") and t - self._first_t < MIN_AGE_FOR_RED_S:
            candidate = "suspicious"
        if candidate == self.state:
            self._enter_count = 0
            self._exit_count = 0
            self._candidate = candidate
        elif candidate == "normal":
            self._enter_count = 0
            self._candidate = "normal"
            self._exit_count += 1
            if self._exit_count >= EXIT_FRAMES:
                self.state = "normal"
                self._exit_count = 0
        else:
            self._exit_count = 0
            if candidate == self._candidate:
                self._enter_count += 1
            else:
                self._candidate = candidate
                self._enter_count = 1
            rank = {"suspicious": 1, "playing": 1, "struggling": 2, "drowning": 2}
            cur_rank = rank.get(self.state, 0)
            need = ESCALATE_FRAMES if rank[candidate] > cur_rank else ENTER_FRAMES
            if self._enter_count >= need:
                self.state = candidate
                self._enter_count = 0
        return self.state

    def _classify_window(self, others: list[list[float]]) -> str:
        if len(self.history) < 6:
            return "normal"
        pts = [_center(b) for _, b in self.history]
        path = sum(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(pts, pts[1:]))
        disp = ((pts[-1][0] - pts[0][0]) ** 2 + (pts[-1][1] - pts[0][1]) ** 2) ** 0.5
        sink = pts[-1][1] - min(p[1] for p in pts)  # depth below the window's highest point
        # overhead-view cues: submersion shows as motion stop + box area shrink
        areas = [(b[2] - b[0]) * (b[3] - b[1]) for _, b in self.history]
        area_ratio = areas[-1] / max(areas) if max(areas) > 0 else 1.0
        # "down in the image" is only "down in the water" for a pure side view;
        # a swimmer approaching the camera also drifts down-frame, but their box
        # GROWS — veto the sink rule when the area clearly grew over the window
        area_growth = areas[-1] / areas[0] if areas[0] > 0 else 1.0
        # pairwise 打闹: nearest neighbor close AND both moving a lot
        cx, cy = pts[-1]
        near = any(
            ((cx - _center(o)[0]) ** 2 + (cy - _center(o)[1]) ** 2) ** 0.5 < PAIR_DIST for o in others
        )
        if sink > SINK_DROWN and area_growth <= SINK_GROWTH_VETO:
            # sinking is a strong signal on its own; the path is often still
            # elevated from the preceding struggling phase, so don't gate on it
            return "drowning"
        if path < PATH_STILL and area_ratio < AREA_SHRINK:
            # top-view: person stops moving and the visible area shrinks (submerging)
            return "drowning"
        # sticky drowning: stay alarmed while motion stays minimal and the person
        # has not visibly risen back up compared to the older half of the window
        mid = len(pts) // 2
        risen = min(p[1] for p in pts[:mid]) - pts[-1][1]  # positive = moved back up
        if self.state == "drowning" and path < PATH_MAX_DROWN * 1.2 and risen < 45:
            return "drowning"
        if near and path > PATH_PAIR:
            return "playing"
        if path > PATH_STRUGGLE and disp < DISP_MAX:
            return "struggling"
        if path > PATH_SUSPICIOUS and disp < DISP_MAX:
            return "suspicious"
        return "normal"

    def fsm_behavior(self) -> tuple[Behavior, Severity]:
        return FSM_BEHAVIOR[self.state]
