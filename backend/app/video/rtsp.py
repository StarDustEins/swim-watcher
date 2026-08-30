"""RTSP camera source with TCP transport and reconnect."""

import logging
import os
import time

import cv2
import numpy as np

from ..schemas import SourceKind
from .base import VideoSource

logger = logging.getLogger(__name__)


class RtspSource(VideoSource):
    kind = SourceKind.RTSP

    RECV_TIMEOUT_S = 10.0
    RETRY_INTERVAL_S = 3.0

    def __init__(self, url: str, fps: int = 20) -> None:
        super().__init__(fps=fps)
        self.url = url
        self._cap: cv2.VideoCapture | None = None
        self._last_ok: float = 0.0

    def open(self) -> bool:
        return self._open_cap() is not None

    def _open_cap(self) -> cv2.VideoCapture | None:
        # force TCP for stability with IP cameras (must be set before open)
        os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
        cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 8000])
        logger.info("opening rtsp %s (rtsp_transport=tcp)", self.url)
        if not cap.isOpened():
            cap.release()
            return None
        self._last_ok = time.monotonic()
        self._cap = cap
        return cap

    def read(self) -> np.ndarray | None:
        if self._cap is None:
            time.sleep(self.RETRY_INTERVAL_S)
            if self._open_cap() is None:
                return None
        ok, frame = self._cap.read()
        if ok:
            self._last_ok = time.monotonic()
            return frame
        # stalled or dropped: reconnect
        if time.monotonic() - self._last_ok > 1.0:
            logger.warning("rtsp stream stalled, reconnecting")
            self._cap.release()
            self._cap = None
        return None

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
