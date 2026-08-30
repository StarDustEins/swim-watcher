"""Holds the currently active source; switching swaps it atomically."""

import logging
import threading

from ..schemas import SourceKind
from .base import VideoSource
from .demo import DemoSource
from .file import FileSource
from .rtsp import RtspSource

logger = logging.getLogger(__name__)


class SourceManager:
    def __init__(self) -> None:
        self._source: VideoSource | None = None
        self._demo: DemoSource | None = None
        self._switch_lock = threading.Lock()

    @property
    def source(self) -> VideoSource | None:
        return self._source

    @property
    def kind(self) -> SourceKind:
        return self._source.kind if self._source else SourceKind.DEMO

    def start_default(self, width: int, height: int, fps: int) -> None:
        self.switch(SourceKind.DEMO, "", width=width, height=height, fps=fps)

    def switch(self, kind: SourceKind, url: str = "", **kwargs) -> None:
        with self._switch_lock:
            old = self._source
            self._source = None
            if old is not None:
                old.stop()
            if kind == SourceKind.DEMO:
                self._demo = DemoSource(width=kwargs.get("width", 1280), height=kwargs.get("height", 720), fps=kwargs.get("fps", 24))
                src: VideoSource = self._demo
            elif kind == SourceKind.FILE:
                if not url:
                    raise ValueError("file source requires a path")
                src = FileSource(url, fps=kwargs.get("fps", 24))
            elif kind == SourceKind.RTSP:
                if not url:
                    raise ValueError("rtsp source requires a url")
                src = RtspSource(url, fps=kwargs.get("fps", 20))
            else:  # pragma: no cover
                raise ValueError(f"unknown source kind {kind}")
            src.start()
            self._source = src
            logger.info("active source -> %s %s", kind, url or "")

    def latest_frame(self) -> tuple[object | None, int]:
        src = self._source
        if src is None:
            return None, 0
        return src.latest_frame()

    def demo_state(self, t: float) -> list | None:
        """Scripted person states for the demo scene (used by the mock provider)."""
        demo = self._demo
        if demo is None or self._source is not demo:
            return None
        return demo.person_states(t)

    def stop(self) -> None:
        with self._switch_lock:
            if self._source is not None:
                self._source.stop()
                self._source = None
