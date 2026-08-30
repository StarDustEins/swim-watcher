"use client";

import { useEffect, useRef } from "react";
import type { RefObject } from "react";
import { wsUrl } from "./sound";
import { useMonitor } from "./store";

/** WebRTC viewer: browser offer -> backend answer, track attached to <video>. */
export function useWebRTC(videoRef: RefObject<HTMLVideoElement | null>) {
  const retryRef = useRef(0);

  useEffect(() => {
    let pc: RTCPeerConnection | null = null;
    let ws: WebSocket | null = null;
    let closed = false;
    let timer: ReturnType<typeof setTimeout>;
    const setStatus = useMonitor.getState().setVideoStatus;

    const start = () => {
      if (closed) return;
      setStatus("connecting");
      pc = new RTCPeerConnection({ iceServers: [{ urls: "stun:stun.l.google.com:19302" }] });

      pc.ontrack = (ev) => {
        const stream = ev.streams[0] ?? new MediaStream([ev.track]);
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          void videoRef.current.play().catch(() => undefined);
        }
        retryRef.current = 0;
        setStatus("live");
      };
      pc.onconnectionstatechange = () => {
        if (!pc) return;
        if (pc.connectionState === "failed") {
          setStatus("error");
          scheduleReconnect();
        }
      };

      ws = new WebSocket(wsUrl("/ws/signaling"));
      ws.onmessage = async (ev) => {
        const msg = JSON.parse(ev.data as string);
        if (msg.type === "answer" && pc) {
          await pc.setRemoteDescription({ type: "answer", sdp: msg.sdp });
        }
      };
      ws.onopen = async () => {
        if (!pc) return;
        pc.addTransceiver("video", { direction: "recvonly" });
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);
        ws?.send(JSON.stringify({ type: "offer", sdp: offer.sdp, sdp_type: offer.type }));
      };
      ws.onclose = () => {
        if (!closed) {
          setStatus("error");
          scheduleReconnect();
        }
      };
      ws.onerror = () => ws?.close();
    };

    const scheduleReconnect = () => {
      pc?.close();
      pc = null;
      ws?.close();
      ws = null;
      retryRef.current += 1;
      clearTimeout(timer);
      timer = setTimeout(start, Math.min(1000 * retryRef.current, 5000));
    };

    start();
    return () => {
      closed = true;
      clearTimeout(timer);
      setStatus("idle");
      try {
        ws?.close();
        pc?.close();
      } catch {
        /* noop */
      }
    };
  }, [videoRef]);
}
