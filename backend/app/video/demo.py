"""Synthetic demo pool scene: fully offline, scripted dangerous behaviors.

The scene renders a pool with six animated persons whose behaviors cycle on a
fixed script: normal swimming, 打闹 (two people), 抽筋, 挣扎, 溺水 and a diver
who submerges for ~28s (invisible — drives the submersion-ghost alerts). The
same scripted states feed the mock VLM provider so detections line up with the
animation exactly. A submerged person reports bbox=None: the camera cannot
see them, exactly like a real swimmer who went under.
"""

import math
import time

import cv2
import numpy as np

from ..schemas import Behavior, SourceKind
from .base import VideoSource

POOL_TOP = 150  # water starts below the deck


def _phase(t: float, period: float, offset: float = 0.0) -> float:
    """Cyclic 0..1 phase."""
    return ((t + offset) % period) / period


class Person:
    """One scripted swimmer. Positions are in pixels."""

    def __init__(self, name: str, base_x: float, base_y: float) -> None:
        self.name = name
        self.base_x = base_x
        self.base_y = base_y

    def state(self, t: float) -> dict:
        raise NotImplementedError

    # -- shared drawing helpers ---------------------------------------------
    def _bbox(self, cx: float, cy: float, w: float, h: float) -> list[float]:
        return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]


class NormalSwimmer(Person):
    """Swims laps along a lane, head steadily above water."""

    def state(self, t: float) -> dict:
        x = 640 + 440 * math.sin(t * 0.35)
        y = 300 + 8 * math.sin(t * 1.5)
        return {
            "bbox": self._bbox(x, y, 110, 150),
            "behavior": Behavior.NORMAL,
            "confidence": 0.92,
            "reason": "正常泳姿，节奏平稳",
        }


class RoughPlayers(Person):
    """Two people close together bobbing and splashing -> 打闹."""

    def __init__(self, name: str, base_x: float, base_y: float, flip: float) -> None:
        super().__init__(name, base_x, base_y)
        self.flip = flip

    def state(self, t: float) -> dict:
        x = self.base_x + 45 * math.sin(t * 3.1 + self.flip) + 15 * math.sin(t * 7.3)
        y = self.base_y + 18 * math.cos(t * 4.2 + self.flip)
        return {
            "bbox": self._bbox(x, y, 120, 155),
            "behavior": Behavior.PLAYING,
            "confidence": 0.86,
            "reason": "两人近距离肢体接触，水花剧烈，动作幅度大",
        }


class CrampSwimmer(Person):
    """Cycles: normal treading water -> visible cramp (leg kick, distorted) -> normal."""

    PERIOD = 36.0

    def state(self, t: float) -> dict:
        ph = _phase(t, self.PERIOD)
        x = self.base_x + 10 * math.sin(t * 0.8)
        if ph < 0.55:  # normal treading water
            behavior, conf, reason = Behavior.NORMAL, 0.9, "踩水状态平稳"
            y = self.base_y + 6 * math.sin(t * 2.0)
        elif ph < 0.75:  # cramp onset
            behavior, conf, reason = Behavior.CRAMP, 0.78, "下肢僵直、身体蜷缩，疑似抽筋"
            y = self.base_y + 22 * math.sin(t * 6.0)  # uncontrolled bobbing
        else:  # recovery
            behavior, conf, reason = Behavior.NORMAL, 0.88, "逐渐恢复踩水"
            y = self.base_y + 6 * math.sin(t * 2.0)
        return {"bbox": self._bbox(x, y, 110, 145), "behavior": behavior, "confidence": conf, "reason": reason}


class DistressSwimmer(Person):
    """Cycles: normal -> struggling (arms waving) -> drowning (sinking) -> recovered."""

    PERIOD = 48.0

    def state(self, t: float) -> dict:
        ph = _phase(t, self.PERIOD)
        x = self.base_x + 8 * math.sin(t * 0.5)
        if ph < 0.45:
            behavior, conf, reason = Behavior.NORMAL, 0.9, "静浮休息"
            y = self.base_y + 5 * math.sin(t * 1.8)
        elif ph < 0.65:
            behavior, conf, reason = Behavior.STRUGGLING, 0.88, "双臂快速挥动、头部反复没入水中，疑似挣扎"
            y = self.base_y + 20 * math.sin(t * 5.5)
        elif ph < 0.85:
            behavior, conf, reason = Behavior.DROWNING, 0.91, "身体下沉，仅头顶露出水面，疑似溺水"
            y = self.base_y + 45 + 6 * math.sin(t * 2.2)
        else:
            behavior, conf, reason = Behavior.NORMAL, 0.85, "被同伴托起，恢复平稳"
            y = self.base_y + 5 * math.sin(t * 1.8)
        return {"bbox": self._bbox(x, y, 115, 150), "behavior": behavior, "confidence": conf, "reason": reason}


class DiveSwimmer(Person):
    """Cycles: surface swim -> submerge (~28s, invisible) -> resurface.

    The only scripted person who disappears from view: exercises the cascade's
    submersion-ghost logic (orange ~10s missing, red ~25s, auto-clear on
    resurface). bbox is None while submerged — the camera cannot see them.
    """

    PERIOD = 64.0

    def state(self, t: float) -> dict:
        ph = _phase(t, self.PERIOD)
        x = self.base_x + 60 * math.sin(t * 0.4)
        y = self.base_y + 6 * math.sin(t * 1.6)
        if ph < 0.42:  # surface swimming
            return {"bbox": self._bbox(x, y, 110, 145), "behavior": Behavior.NORMAL,
                    "confidence": 0.9, "reason": "水面游动，节奏平稳", "cx": x, "cy": y}
        if ph < 0.86:  # submerged (~28s)
            return {"bbox": None, "behavior": Behavior.DROWNING, "confidence": 0.9,
                    "reason": "没入水中", "cx": x, "cy": self.base_y}
        return {"bbox": self._bbox(x, y, 105, 140), "behavior": Behavior.NORMAL,
                "confidence": 0.88, "reason": "浮出水面，恢复游动", "cx": x, "cy": y}


class DemoSource(VideoSource):
    kind = SourceKind.DEMO

    def __init__(self, width: int = 1280, height: int = 720, fps: int = 24) -> None:
        super().__init__(fps=fps)
        self.width = width
        self.height = height
        self._t0 = time.monotonic()
        self.persons: list[Person] = [
            NormalSwimmer("swimmer-1", 640, 300),
            RoughPlayers("player-a", 950, 470, flip=0.0),
            RoughPlayers("player-b", 1040, 500, flip=math.pi),
            CrampSwimmer("cramp-1", 330, 480),
            DistressSwimmer("distress-1", 620, 600),
            DiveSwimmer("diver-1", 180, 620),
        ]

    def open(self) -> bool:
        return True

    def close(self) -> None: ...

    def read(self) -> np.ndarray:
        t = time.monotonic() - self._t0
        frame = self._render_pool(t)
        for person in self.persons:
            s = person.state(t)
            if s["bbox"] is None:
                self._draw_bubbles(frame, s, t)  # submerged: only bubbles show
            else:
                self._draw_person(frame, s, t)
        return frame

    def person_states(self, t: float | None = None) -> list[dict]:
        t = (time.monotonic() - self._t0) if t is None else t - 0
        return [p.state(t) for p in self.persons]

    # -- rendering ------------------------------------------------------------
    def _render_pool(self, t: float) -> np.ndarray:
        img = np.full((self.height, self.width, 3), 235, dtype=np.uint8)
        # deck
        cv2.rectangle(img, (0, 0), (self.width, POOL_TOP - 20), (88, 82, 72), -1)
        cv2.rectangle(img, (0, POOL_TOP - 20), (self.width, POOL_TOP), (180, 165, 140), -1)
        cv2.putText(img, "AI LIFEGUARD - DEMO POOL", (24, 54), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (250, 250, 250), 2)
        # water
        water = np.zeros((self.height - POOL_TOP, self.width, 3), dtype=np.uint8)
        water[:] = (200, 130, 40)  # deep blue (BGR)
        # moving caustic stripes
        for i in range(6):
            yy = int(30 + i * 90 + 10 * math.sin(t * 0.9 + i))
            cv2.line(water, (0, yy), (self.width, yy + 18), (215, 150, 55), 2, cv2.LINE_AA)
        img[POOL_TOP:, :] = water
        # lane ropes
        for i in range(1, 4):
            y = POOL_TOP + i * (self.height - POOL_TOP) // 4
            for x in range(0, self.width, 60):
                fade = int(20 * math.sin(t * 1.2 + x * 0.01))
                cv2.line(img, (x, y), (x + 35, y), (60 + fade, 200, 60), 4, cv2.LINE_AA)
        # pool edge
        cv2.rectangle(img, (0, POOL_TOP - 4), (self.width, POOL_TOP), (255, 255, 255), 4)
        return img

    def _draw_bubbles(self, img: np.ndarray, s: dict, t: float) -> None:
        """Submerged person: a few rising bubbles at the last-known spot."""
        cx, cy = int(s["cx"]), int(s["cy"])
        for i in range(3):
            rise = int((t * 40 + i * 22) % 66)
            r = 3 + i * 2
            cv2.circle(img, (cx + int(8 * math.sin(t * 2 + i)), cy - rise), r, (230, 230, 230), 1, cv2.LINE_AA)

    def _draw_person(self, img: np.ndarray, s: dict, t: float) -> None:
        x1, y1, x2, y2 = [int(v) for v in s["bbox"]]
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        behavior = s["behavior"]
        # torso in water
        torso_color = (60, 90, 160)
        cv2.ellipse(img, (cx, cy + 25), (int((x2 - x1) * 0.32), int((y2 - y1) * 0.34)), 0, 0, 360, torso_color, -1, cv2.LINE_AA)
        # head
        head_r = max(14, (x2 - x1) // 8)
        head_y = cy - 30
        if behavior == Behavior.DROWNING:
            head_y = cy - 5  # sunk: head at water level
        cv2.circle(img, (cx, head_y), head_r, (215, 195, 170), -1, cv2.LINE_AA)
        # arms
        if behavior in (Behavior.STRUGGLING, Behavior.PLAYING):
            swing = 40 * math.sin(t * 8.0)
            cv2.line(img, (cx - head_r, head_y + 10), (cx - 55, head_y - 45 + int(swing)), (215, 195, 170), 8, cv2.LINE_AA)
            cv2.line(img, (cx + head_r, head_y + 10), (cx + 55, head_y - 45 - int(swing)), (215, 195, 170), 8, cv2.LINE_AA)
        # splashes
        if behavior in (Behavior.PLAYING, Behavior.STRUGGLING):
            for i in range(5):
                ang = t * 6.0 + i * 1.3
                r = 20 + 26 * ((math.sin(t * 4 + i) + 1) / 2)
                px = int(cx + r * math.cos(ang))
                py = int(cy + 28 + 12 * math.sin(ang * 1.7))
                cv2.circle(img, (px, py), 3, (240, 240, 240), -1, cv2.LINE_AA)
        elif behavior == Behavior.CRAMP:
            # rigid leg kick marks
            cv2.line(img, (cx - 20, cy + 45), (cx - 42, cy + 70), torso_color, 9, cv2.LINE_AA)
            cv2.line(img, (cx + 20, cy + 45), (cx + 30, cy + 78), torso_color, 9, cv2.LINE_AA)
