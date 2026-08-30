"use client";

import { useEffect, useRef } from "react";
import { useWebRTC } from "@/lib/webrtc";
import { useMonitor } from "@/lib/store";
import { BEHAVIOR_LABEL, SEVERITY_COLOR } from "@/lib/types";
import { Badge } from "@/components/ui/badge";

const VIDEO_STATUS_LABEL = {
  idle: "未连接",
  connecting: "连接中…",
  live: "直播中",
  error: "连接失败，重试中…",
} as const;

export function VideoPanel() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  useWebRTC(videoRef);
  const videoStatus = useMonitor((s) => s.videoStatus);
  const detectionsAt = useMonitor((s) => s.detectionsAt);
  const hasRed = useMonitor((s) => s.detections.some((d) => d.severity === "red" && !d.pending));
  const stale = Date.now() - detectionsAt > 4000 && detectionsAt > 0;

  useEffect(() => {
    let raf = 0;
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const canvas = canvasRef.current;
      const video = videoRef.current;
      if (!canvas || !video) return;
      const cw = video.clientWidth;
      const ch = video.clientHeight;
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== cw * dpr || canvas.height !== ch * dpr) {
        canvas.width = cw * dpr;
        canvas.height = ch * dpr;
      }
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, cw, ch);
      const vw = video.videoWidth || 1280;
      const vh = video.videoHeight || 720;
      const scale = Math.min(cw / vw, ch / vh);
      const ox = (cw - vw * scale) / 2;
      const oy = (ch - vh * scale) / 2;
      const staleNow = Date.now() - useMonitor.getState().detectionsAt > 4000;
      for (const d of useMonitor.getState().detections) {
        const x = ox + (d.bbox[0] / 1000) * vw * scale;
        const y = oy + (d.bbox[1] / 1000) * vh * scale;
        const w = ((d.bbox[2] - d.bbox[0]) / 1000) * vw * scale;
        const h = ((d.bbox[3] - d.bbox[1]) / 1000) * vh * scale;
        const pending = d.pending && d.severity === "red";
        const color = pending ? SEVERITY_COLOR.orange : SEVERITY_COLOR[d.severity];
        const danger = d.severity !== "none";
        ctx.strokeStyle = staleNow ? "#64748b" : color;
        ctx.lineWidth = danger ? 3 : 1.5;
        ctx.setLineDash(pending ? [8, 6] : []);
        if (danger) {
          ctx.shadowColor = color;
          ctx.shadowBlur = 12;
          ctx.strokeRect(x, y, w, h);
          ctx.shadowBlur = 0;
          ctx.setLineDash([]);
          ctx.fillStyle = `${color}22`;
          ctx.fillRect(x, y, w, h);
        } else {
          ctx.strokeRect(x, y, w, h);
        }
        const label = `${BEHAVIOR_LABEL[d.behavior]} ${(d.confidence * 100).toFixed(0)}%${pending ? " · 确认中" : ""}`;
        ctx.font = `600 ${danger ? 14 : 12}px sans-serif`;
        const tw = ctx.measureText(label).width + 12;
        ctx.fillStyle = staleNow ? "#475569" : color;
        ctx.fillRect(x, Math.max(0, y - 24), tw, danger ? 24 : 18);
        ctx.fillStyle = "#fff";
        ctx.fillText(label, x + 6, Math.max(0, y - 24) + (danger ? 17 : 13));
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, []);

  return (
    <div className="relative aspect-video w-full overflow-hidden rounded-lg bg-black">
      <video ref={videoRef} className="absolute inset-0 h-full w-full object-contain" muted playsInline autoPlay />
      <canvas ref={canvasRef} className="pointer-events-none absolute inset-0 h-full w-full" />
      <div className="absolute left-3 top-3 flex items-center gap-2">
        <Badge variant={videoStatus === "live" ? "default" : videoStatus === "error" ? "destructive" : "secondary"}>
          {VIDEO_STATUS_LABEL[videoStatus]}
        </Badge>
        {stale && <Badge variant="outline" className="border-orange-500 text-orange-500">分析信号弱</Badge>}
      </div>
      {hasRed && (
        <div className="absolute right-3 top-3 animate-pulse rounded bg-red-600/90 px-3 py-1 text-sm font-bold text-white">
          ⚠ 高危行为告警
        </div>
      )}
    </div>
  );
}
