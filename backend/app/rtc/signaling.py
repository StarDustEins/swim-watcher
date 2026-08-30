"""WebSocket-based WebRTC signaling (offer/answer + ICE)."""

import logging

from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription
from fastapi import WebSocket, WebSocketDisconnect

from ..video.source import SourceManager
from .track import LiveVideoStreamTrack

logger = logging.getLogger(__name__)


class RtcManager:
    """Tracks active peer connections; one video track per connection."""

    def __init__(self, manager: SourceManager, fps: int = 20) -> None:
        self._manager = manager
        self._fps = fps
        self._pcs: set[RTCPeerConnection] = set()

    @property
    def viewer_count(self) -> int:
        return len(self._pcs)

    async def handle_signaling(self, ws: WebSocket) -> None:
        await ws.accept()
        pc: RTCPeerConnection | None = None
        try:
            while True:
                msg = await ws.receive_json()
                mtype = msg.get("type")
                if mtype == "offer":
                    if pc is not None:
                        await pc.close()
                    pc = RTCPeerConnection(
                        configuration=RTCConfiguration(iceServers=[RTCIceServer(urls=["stun:stun.l.google.com:19302"])])
                    )
                    self._pcs.add(pc)

                    @pc.on("connectionStateChange")
                    async def _on_state() -> None:
                        if pc and pc.connectionState in ("failed", "closed"):
                            await pc.close()
                            self._pcs.discard(pc)

                    pc.addTrack(LiveVideoStreamTrack(self._manager, fps=self._fps))
                    offer = RTCSessionDescription(sdp=msg["sdp"], type=msg["sdp_type"])
                    await pc.setRemoteDescription(offer)
                    answer = await pc.createAnswer()
                    await pc.setLocalDescription(answer)
                    await ws.send_json({"type": "answer", "sdp": pc.localDescription.sdp, "sdp_type": "answer"})
                elif mtype == "candidate" and pc is not None:
                    from aiortc import RTCIceCandidate

                    cand = RTCIceCandidate(
                        component=msg.get("component", 1),
                        foundation=msg.get("foundation", ""),
                        ip=msg["ip"],
                        port=msg["port"],
                        priority=msg.get("priority", 0),
                        protocol=msg.get("protocol", "udp"),
                        type=msg.get("cand_type", "host"),
                    )
                    await pc.addIceCandidate(cand)
                elif mtype == "stop":
                    break
        except WebSocketDisconnect:
            pass
        finally:
            if pc is not None:
                await pc.close()
                self._pcs.discard(pc)
            logger.info("signaling closed, viewers=%d", self.viewer_count)

    async def close_all(self) -> None:
        for pc in list(self._pcs):
            await pc.close()
        self._pcs.clear()
