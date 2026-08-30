"use client";

import { useEffect } from "react";
import { API_BASE } from "@/lib/config";
import { useMonitor } from "@/lib/store";
import { Badge } from "@/components/ui/badge";

/** Polls /api/health every 5s: provider name, readiness, active source. */
export function ProviderBadge() {
  const provider = useMonitor((s) => s.provider);
  const providerReady = useMonitor((s) => s.providerReady);
  const sourceKind = useMonitor((s) => s.sourceKind);

  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await fetch(`${API_BASE}/api/health`);
        const data = await res.json();
        if (!cancelled) {
          useMonitor.getState().setBackend({
            provider: data.provider,
            providerReady: data.provider_ready,
            sourceKind: data.source_kind,
          });
        }
      } catch {
        if (!cancelled) useMonitor.getState().setEventsConnected(false);
      }
    };
    void poll();
    const timer = setInterval(poll, 5000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return (
    <div className="flex items-center gap-2">
      <Badge variant="outline">源：{sourceKind === "demo" ? "演示" : sourceKind === "file" ? "视频文件" : "RTSP"}</Badge>
      <Badge variant={providerReady ? "secondary" : "destructive"}>
        VLM：{provider} {providerReady ? "就绪" : "不可用"}
      </Badge>
    </div>
  );
}
