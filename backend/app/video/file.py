"""Uploaded video file source (loops)."""

import cv2
import numpy as np

from ..schemas import SourceKind
from .base import VideoSource


class FileSource(VideoSource):
    kind = SourceKind.FILE

    def __init__(self, path: str, fps: int = 24) -> None:
        super().__init__(fps=fps)
        self.path = path
        self._cap: cv2.VideoCapture | None = None

    def open(self) -> bool:
        cap = cv2.VideoCapture(self.path)
        if not cap.isOpened():
            return False
        native = cap.get(cv2.CAP_PROP_FPS)
        if native and native > 1:
            self.fps = min(int(native), 30)
        self._cap = cap
        return True

    def read(self) -> np.ndarray | None:
        assert self._cap is not None
        ok, frame = self._cap.read()
        if not ok:  # loop back to the start
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, frame = self._cap.read()
            if not ok:
                return None
        return frame

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
