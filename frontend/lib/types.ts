export type Behavior = "normal" | "playing" | "cramp" | "struggling" | "drowning" | "suspicious";
export type Severity = "none" | "orange" | "red";
export type SourceKind = "demo" | "file" | "rtsp";

export interface TrackState {
  track_id: number;
  bbox: [number, number, number, number]; // normalized 0-1000
  behavior: Behavior;
  confidence: number;
  reason: string;
  severity: Severity;
  pending?: boolean; // red verdict awaiting VLM confirmation
}

export interface AlertEvent {
  id: string;
  ts: number;
  track_id: number;
  behavior: Behavior;
  severity: Severity;
  confidence: number;
  bbox: [number, number, number, number];
  reason: string;
}

export const BEHAVIOR_LABEL: Record<Behavior, string> = {
  normal: "正常",
  playing: "打闹",
  cramp: "抽筋",
  struggling: "挣扎",
  drowning: "溺水",
  suspicious: "疑似异常",
};

export const SEVERITY_LABEL: Record<Severity, string> = {
  none: "正常",
  orange: "警告",
  red: "告警",
};

export const SEVERITY_COLOR: Record<Severity, string> = {
  none: "#22d3ee",
  orange: "#f97316",
  red: "#ef4444",
};
