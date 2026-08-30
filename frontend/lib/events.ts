"use client";

import { useEffect } from "react";
import { useMonitor } from "./store";
import { beep, wsUrl } from "./sound";
import type { AlertEvent, TrackState } from "./types";

type ServerMessage =
  | { type: "history"; events: AlertEvent[] }
  | { type: "detections"; ts: number; detections: TrackState[] }
  | { type: "alert"; alert: AlertEvent };

/** Connect to /ws/events with auto-reconnect; feeds the zustand store. */
export function useMonitorEvents() {
  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry = 0;
    let timer: ReturnType<typeof setTimeout>;

    const connect = () => {
      if (closed) return;
      ws = new WebSocket(wsUrl("/ws/events"));
      ws.onopen = () => {
        retry = 0;
        useMonitor.getState().setEventsConnected(true);
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data as string) as ServerMessage;
        const s = useMonitor.getState();
        if (msg.type === "history") s.setHistory(msg.events);
        else if (msg.type === "detections") s.setDetections(msg.detections);
        else if (msg.type === "alert") {
          s.addAlert(msg.alert);
          if (msg.alert.severity === "red") {
            if (s.soundEnabled) {
              beep(880, 0.15, 0.4);
              setTimeout(() => beep(1170, 0.2, 0.4), 160);
            }
          }
        }
      };
      ws.onclose = () => {
        useMonitor.getState().setEventsConnected(false);
        if (!closed) {
          retry += 1;
          timer = setTimeout(connect, Math.min(500 * retry, 5000));
        }
      };
      ws.onerror = () => ws?.close();
    };

    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, []);
}
