"""Stage-1 frame detectors: raw per-frame boxes with track ids.

- YoloDetector:    ultralytics YOLO11 + ByteTrack, for real video (file/RTSP)
- DemoBoxDetector: scripted boxes from the demo scene (geometry only, no labels)
"""

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class RawDetection:
    track_id: int
    bbox: list[float]  # normalized 0-1000
    confidence: float


class YoloDetector:
    """Person detector/tracker. Model weights auto-download on first use."""

    name = "yolo"

    def __init__(self, model_name: str = "yolo11n.pt", device: str = "auto", conf: float = 0.25) -> None:
        from ultralytics import YOLO

        self._model = YOLO(model_name)
        self._device = None if device == "auto" else device
        self._conf = conf
        self._tracker = str(Path(__file__).parent / "bytetrack_pool.yaml")
        logger.info("YOLO detector ready: %s (device=%s, conf=%.2f)", model_name, device, conf)

    def detect(self, frame: np.ndarray) -> list[RawDetection]:
        h, w = frame.shape[:2]
        kwargs = {"device": self._device} if self._device else {}
        results = self._model.track(frame, persist=True, classes=[0], tracker=self._tracker, conf=self._conf, verbose=False, imgsz=640, **kwargs)
        out: list[RawDetection] = []
        if not results or results[0].boxes is None or results[0].boxes.id is None:
            return out
        boxes = results[0].boxes
        for xyxy, tid, conf in zip(boxes.xyxy.tolist(), boxes.id.tolist(), boxes.conf.tolist()):
            x1, y1, x2, y2 = xyxy
            out.append(
                RawDetection(
                    track_id=int(tid),
                    bbox=[x1 / w * 1000, y1 / h * 1000, x2 / w * 1000, y2 / h * 1000],
                    confidence=float(conf),
                )
            )
        return out

    def reset(self) -> None:
        """Drop tracker state (call after a source switch)."""
        if hasattr(self._model, "predictor") and self._model.predictor is not None:
            self._model.predictor.trackers = []


class DemoBoxDetector:
    """Boxes from the demo scene script; FSM infers behavior from motion only."""

    name = "demo-boxes"

    def __init__(self, manager) -> None:
        self._manager = manager

    def detect(self, frame: np.ndarray) -> list[RawDetection]:
        h, w = frame.shape[:2]
        states = self._manager.demo_state(None)
        if not states:
            return []
        # index-based ids stay stable even when a person is submerged (bbox
        # None): they simply produce no detection, like a camera would
        return [
            RawDetection(
                track_id=i + 1,
                bbox=[s["bbox"][0] / w * 1000, s["bbox"][1] / h * 1000, s["bbox"][2] / w * 1000, s["bbox"][3] / h * 1000],
                confidence=0.9,
            )
            for i, s in enumerate(states)
            if s["bbox"] is not None
        ]

    def reset(self) -> None: ...
