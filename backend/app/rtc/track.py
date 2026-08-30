"""aiortc video track fed by the SourceManager's latest frame."""

import asyncio
import fractions
import time

from aiortc import VideoStreamTrack
from av import VideoFrame

from ..video.source import SourceManager

VIDEO_CLOCK = 90000


class LiveVideoStreamTrack(VideoStreamTrack):
    """Re-frames the latest source frame at a steady stream_fps."""

    def __init__(self, manager: SourceManager, fps: int = 20) -> None:
        super().__init__()
        self._manager = manager
        self._fps = fps
        self._start: float | None = None
        self._pts = 0
        self._last_seq = -1
        self._last_frame = None

    async def next_timestamp(self) -> tuple[int, fractions.Fraction]:
        if self._start is None:
            self._start = time.monotonic()
        elapsed = time.monotonic() - self._start
        target_pts = int(elapsed * VIDEO_CLOCK)
        if self._pts < target_pts:
            self._pts = target_pts
        else:
            self._pts += VIDEO_CLOCK // self._fps
        return self._pts, fractions.Fraction(1, VIDEO_CLOCK)

    async def recv(self) -> VideoFrame:
        interval = 1.0 / self._fps
        await asyncio.sleep(interval)
        frame, seq = self._manager.latest_frame()
        if frame is not None and seq != self._last_seq:
            self._last_seq = seq
            self._last_frame = frame
        if self._last_frame is None:
            # not ready yet: emit a placeholder black frame
            import numpy as np

            ndarray = np.zeros((720, 1280, 3), dtype=np.uint8)
        else:
            ndarray = self._last_frame
        pts, time_base = await self.next_timestamp()
        video_frame = VideoFrame.from_ndarray(ndarray, format="bgr24")
        video_frame.pts = pts
        video_frame.time_base = time_base
        return video_frame
