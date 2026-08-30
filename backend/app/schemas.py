"""Shared Pydantic schemas for detections, alerts and source control."""

from enum import Enum

from pydantic import BaseModel, Field


class Behavior(str, Enum):
    NORMAL = "normal"
    PLAYING = "playing"  # 打闹
    CRAMP = "cramp"  # 抽筋
    STRUGGLING = "struggling"  # 挣扎
    DROWNING = "drowning"  # 溺水
    SUSPICIOUS = "suspicious"  # 疑似异常（FSM 几何预警，VLM 未确认）


class Severity(str, Enum):
    NONE = "none"
    ORANGE = "orange"  # warning: playing / cramp
    RED = "red"  # alarm: struggling / drowning


DANGER_SEVERITY: dict[Behavior, Severity] = {
    Behavior.NORMAL: Severity.NONE,
    Behavior.PLAYING: Severity.ORANGE,
    Behavior.CRAMP: Severity.ORANGE,
    Behavior.STRUGGLING: Severity.RED,
    Behavior.DROWNING: Severity.RED,
    Behavior.SUSPICIOUS: Severity.ORANGE,
}

BEHAVIOR_LABEL: dict[Behavior, str] = {
    Behavior.NORMAL: "正常",
    Behavior.PLAYING: "打闹",
    Behavior.CRAMP: "抽筋",
    Behavior.STRUGGLING: "挣扎",
    Behavior.DROWNING: "溺水",
    Behavior.SUSPICIOUS: "疑似异常",
}


class Detection(BaseModel):
    """One person detected in a frame. bbox is [x1, y1, x2, y2], normalized 0-1000."""

    bbox: list[float] = Field(min_length=4, max_length=4)
    behavior: Behavior = Behavior.NORMAL
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    reason: str = ""


class TrackState(BaseModel):
    """Smoothed per-person state published to the frontend each sample."""

    track_id: int
    bbox: list[float]
    behavior: Behavior
    confidence: float
    reason: str
    severity: Severity
    pending: bool = False  # red verdict awaiting VLM confirmation


class AlertEvent(BaseModel):
    id: str
    ts: float  # unix seconds
    track_id: int
    behavior: Behavior
    severity: Severity
    confidence: float
    bbox: list[float]
    reason: str


class SourceKind(str, Enum):
    DEMO = "demo"
    FILE = "file"
    RTSP = "rtsp"


class SourceConfig(BaseModel):
    kind: SourceKind = SourceKind.DEMO
    url: str = ""  # rtsp url or uploaded file path


class HealthResponse(BaseModel):
    status: str
    provider: str
    provider_ready: bool
    source_kind: SourceKind
    uptime_s: float
