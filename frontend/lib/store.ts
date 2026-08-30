"use client";

import { create } from "zustand";
import type { AlertEvent, SourceKind, TrackState } from "./types";

type VideoStatus = "idle" | "connecting" | "live" | "error";

interface MonitorState {
  detections: TrackState[];
  detectionsAt: number;
  alerts: AlertEvent[];
  videoStatus: VideoStatus;
  eventsConnected: boolean;
  sourceKind: SourceKind;
  provider: string;
  providerReady: boolean;
  soundEnabled: boolean;
  // actions
  setDetections: (d: TrackState[]) => void;
  addAlert: (a: AlertEvent) => void;
  setHistory: (events: AlertEvent[]) => void;
  setVideoStatus: (s: VideoStatus) => void;
  setEventsConnected: (c: boolean) => void;
  setBackend: (p: { provider: string; providerReady: boolean; sourceKind: SourceKind }) => void;
  toggleSound: () => void;
}

export const useMonitor = create<MonitorState>((set) => ({
  detections: [],
  detectionsAt: 0,
  alerts: [],
  videoStatus: "idle",
  eventsConnected: false,
  sourceKind: "demo",
  provider: "mock",
  providerReady: false,
  soundEnabled: false,
  setDetections: (d) => set({ detections: d, detectionsAt: Date.now() }),
  addAlert: (a) => set((s) => ({ alerts: [a, ...s.alerts].slice(0, 100) })),
  setHistory: (events) => set({ alerts: events.slice().reverse() }),
  setVideoStatus: (s) => set({ videoStatus: s }),
  setEventsConnected: (c) => set({ eventsConnected: c }),
  setBackend: (p) => set({ provider: p.provider, providerReady: p.providerReady, sourceKind: p.sourceKind }),
  toggleSound: () => set((s) => ({ soundEnabled: !s.soundEnabled })),
}));
