"""Mock provider: scripted demo ground truth, zero external dependencies.

Used automatically for the demo source (the synthetic scene is cartoon-like;
a real VLM would misread it). classify_crop returns the scripted state of the
person overlapping the given box.
"""

from ..schemas import Detection


def _norm_bbox(bbox: list[float], w: float, h: float) -> list[float]:
    return [bbox[0] / w * 1000, bbox[1] / h * 1000, bbox[2] / w * 1000, bbox[3] / h * 1000]


class MockProvider:
    name = "mock"

    def __init__(self, get_demo_state=None, frame_size=(1280, 720)) -> None:
        self._get_demo_state = get_demo_state
        self._frame_size = frame_size

    def classify_crop(self, jpeg: bytes, bbox: list[float] | None) -> Detection | None:
        """Ground truth of the scripted person overlapping this box."""
        demo = self._get_demo_state() if self._get_demo_state else None
        if not demo or not bbox:
            return None
        w, h = self._frame_size
        best, best_iou = None, 0.0
        for s in demo:
            if s["bbox"] is None:  # submerged persons are invisible
                continue
            nb = _norm_bbox(s["bbox"], w, h)
            score = _iou(bbox, nb)
            if score > best_iou:
                best, best_iou = s, score
        if best is None or best_iou < 0.2:
            return None
        return Detection(bbox=bbox, behavior=best["behavior"], confidence=best["confidence"], reason=best["reason"])

    def health(self) -> bool:
        return True


def _iou(a: list[float], b: list[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area if area > 0 else 0.0
