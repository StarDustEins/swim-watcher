"""VideoSource abstract base class shared by all sources."""

import threading
import time
from abc import ABC, abstractmethod

import numpy as np


class VideoSource(ABC):
    kind: str

    def __init__(self, fps: int = 24) -> None:
        self.fps = fps
        self._running = threading.Event()
        self._lock = threading.Lock()
        self._frame: np.ndarray | None = None
        self._frame_ts: float = 0.0
        self._seq: int = 0
        self._thread: threading.Thread | None = None

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self._running.set()
        if not self.open():
            self._running.clear()
            raise RuntimeError(f"failed to open {self.kind} source")
        self._thread = threading.Thread(target=self._grab_loop, name=f"src-{self.kind}", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running.clear()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self.close()

    # -- to be implemented by subclasses ------------------------------------
    @abstractmethod
    def open(self) -> bool: ...

    @abstractmethod
    def read(self) -> np.ndarray | None:
        """Return the next BGR frame (blocking up to one frame interval)."""

    def close(self) -> None: ...

    # -- internal -----------------------------------------------------------
    def _grab_loop(self) -> None:
        interval = 1.0 / max(self.fps, 1)
        while self._running.is_set():
            t0 = time.monotonic()
            try:
                frame = self.read()
            except Exception:
                frame = None
            if frame is not None:
                with self._lock:
                    self._frame = frame
                    self._frame_ts = time.time()
                    self._seq += 1
            else:
                # keep the last frame on screen; brief backoff on failure
                time.sleep(min(interval, 0.1))
            elapsed = time.monotonic() - t0
            if elapsed < interval:
                time.sleep(interval - elapsed)

    # -- consumer API --------------------------------------------------------
    def latest_frame(self) -> tuple[np.ndarray | None, int]:
        with self._lock:
            return self._frame, self._seq
