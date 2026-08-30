"""Application configuration via environment variables (.env supported)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_prefix="SW_")

    # --- VLM provider: mock | openai ---
    # mock = demo scripted ground truth (zero dependencies);
    # openai = any OpenAI-compatible vision API (local vLLM, Ollama /v1, DashScope...)
    provider: str = "openai"

    # OpenAI-compatible vision API (default: local vLLM running qwen3.8-27b)
    openai_base_url: str = "http://192.168.31.57:8000/v1"
    openai_api_key: str = ""  # local vLLM needs no key
    openai_model: str = "qwen3.8-27b"

    # --- analyzer tuning ---
    sample_interval: float = 1.0  # seconds between detection publishes
    alert_cooldown: float = 10.0  # seconds before the same track re-alerts at the same severity
    box_ema_alpha: float = 0.55  # smoothing for bounding boxes (higher = snappier)

    # --- cascade: fast detector + FSM, VLM as semantic confirmer ---
    detector_fps: int = 10  # frame rate for YOLO tracking + FSM updates
    yolo_model: str = "yolo11n.pt"
    yolo_device: str = "auto"  # auto | cpu | cuda | mps
    yolo_conf: float = 0.25  # detection conf floor; raise to cut noise, lower to keep weak swimmers
    vlm_confirm: bool = True  # let the VLM semantically confirm/refine FSM alerts
    vlm_confirm_interval: float = 4.0  # min seconds between VLM calls for one track

    # --- submersion detection: a swimmer who vanishes mid-pool IS the alarm ---
    # (lifeguard first-principle: "the kid who was there a moment ago is gone")
    pool_roi: str = ""  # JSON polygon, normalized 0-1000; empty = water fills most of frame
    exit_margin: float = 60.0  # last-seen center closer than this to pool edge = climbed out
    submerge_min_age_s: float = 3.0  # younger tracks never become ghosts (tracker spawn noise)
    submerge_orange_s: float = 10.0  # missing in-pool this long -> orange warning
    submerge_red_s: float = 25.0  # missing this long -> red alarm (drowning until seen again)
    resurface_dist: float = 150.0  # a live person this close to the last-seen spot clears the ghost

    # --- video ---
    demo_width: int = 1280
    demo_height: int = 720
    demo_fps: int = 24
    stream_fps: int = 20  # WebRTC track target fps
    upload_dir: Path = BASE_DIR / "uploads"
    assets_dir: Path = BASE_DIR.parent / "assets" / "videos"  # bundled demo footage

    # --- service ---
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    events_db: Path = BASE_DIR / "data" / "alerts.db"  # SQLite alert audit store (survives restarts)


settings = Settings()
settings.upload_dir.mkdir(parents=True, exist_ok=True)
settings.events_db.parent.mkdir(parents=True, exist_ok=True)
