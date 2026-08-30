"""Swim Watcher - AI pool safety monitoring backend."""

import asyncio
import logging
import time

from fastapi import FastAPI, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from .ai.cascade import CascadeAnalyzer
from .ai.mock import MockProvider
from .ai.openai_compat import OpenAICompatProvider
from .config import settings
from .events import EventHub
from .rtc.signaling import RtcManager
from .schemas import HealthResponse, SourceConfig, SourceKind
from .video.source import SourceManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("swim-watcher")

manager = SourceManager()
hub = EventHub(db_path=settings.events_db)
rtc = RtcManager(manager, fps=settings.stream_fps)


def build_provider():
    if settings.provider == "openai":
        return OpenAICompatProvider(settings.openai_base_url, settings.openai_api_key, settings.openai_model)
    return MockProvider(get_demo_state=lambda: manager.demo_state(None), frame_size=(settings.demo_width, settings.demo_height))


provider = build_provider()
analyzer = CascadeAnalyzer(manager, provider, hub)  # detector + FSM + ghost watch + VLM confirmation

app = FastAPI(title="Swim Watcher API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
    allow_methods=["*"],
    allow_headers=["*"],
)

_START = time.time()


@app.on_event("startup")
async def startup() -> None:
    hub.bind_loop(asyncio.get_running_loop())
    try:
        manager.start_default(settings.demo_width, settings.demo_height, settings.demo_fps)
    except Exception:
        logger.exception("failed to start demo source")
    analyzer.start()
    logger.info("started, provider=%s", analyzer.provider_name)


@app.on_event("shutdown")
async def shutdown() -> None:
    analyzer.stop()
    hub.close()
    await rtc.close_all()
    manager.stop()


# ---- REST ----
@app.get("/api/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        provider=analyzer.provider_name,
        provider_ready=analyzer.provider_health(),
        source_kind=manager.kind,
        uptime_s=round(time.time() - _START, 1),
    )


@app.post("/api/source")
async def set_source(cfg: SourceConfig) -> dict:
    try:
        manager.switch(
            cfg.kind,
            cfg.url,
            width=settings.demo_width,
            height=settings.demo_height,
            fps=settings.demo_fps if cfg.kind.value == "demo" else 24,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "kind": manager.kind}


@app.post("/api/upload")
async def upload_video(file: UploadFile) -> dict:
    if not file.filename or not file.filename.lower().endswith((".mp4", ".avi", ".mov", ".mkv", ".webm")):
        raise HTTPException(status_code=400, detail="仅支持视频文件 (mp4/avi/mov/mkv/webm)")
    dest = settings.upload_dir / file.filename
    with open(dest, "wb") as f:
        while chunk := await file.read(1 << 20):
            f.write(chunk)
    manager.switch(SourceKind.FILE, str(dest))
    return {"ok": True, "path": str(dest)}


@app.get("/api/events")
async def list_events() -> dict:
    return {"events": [e.model_dump(mode="json") for e in reversed(list(hub.events))]}


@app.get("/api/assets")
async def list_assets() -> dict:
    """Bundled demo footage in assets/videos (see assets/README.md for sources)."""
    out = []
    if settings.assets_dir.is_dir():
        for p in sorted(settings.assets_dir.iterdir()):
            if p.suffix.lower() in (".mp4", ".avi", ".mov", ".mkv", ".webm"):
                out.append({"name": p.name, "path": str(p), "size_mb": round(p.stat().st_size / 1e6, 1)})
    return {"assets": out}


# ---- WebSockets ----
@app.websocket("/ws/signaling")
async def ws_signaling(ws: WebSocket) -> None:
    await rtc.handle_signaling(ws)


@app.websocket("/ws/events")
async def ws_events(ws: WebSocket) -> None:
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()  # keepalive pings from the client
    except WebSocketDisconnect:
        hub.disconnect(ws)
