"use client";

import { AlertFeed } from "@/components/alert-feed";
import { ProviderBadge } from "@/components/provider-badge";
import { SourceControl } from "@/components/source-control";
import { StatsCards } from "@/components/stats-cards";
import { VideoPanel } from "@/components/video-panel";
import { Button } from "@/components/ui/button";
import { useMonitorEvents } from "@/lib/events";
import { useMonitor } from "@/lib/store";

export default function MonitorPage() {
  useMonitorEvents();
  const soundEnabled = useMonitor((s) => s.soundEnabled);
  const toggleSound = useMonitor((s) => s.toggleSound);

  return (
    <div className="flex min-h-screen flex-col gap-4 p-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <h1 className="text-xl font-bold tracking-tight">🏊 泳池 AI 安全监控</h1>
          <span className="hidden text-sm text-muted-foreground sm:inline">高危行为实时预警系统</span>
        </div>
        <div className="flex items-center gap-3">
          <ProviderBadge />
          <Button size="sm" variant={soundEnabled ? "default" : "outline"} onClick={toggleSound}>
            {soundEnabled ? "🔊 声音开" : "🔇 声音关"}
          </Button>
        </div>
      </header>

      <StatsCards />

      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-3">
        <div className="flex flex-col gap-4 lg:col-span-2">
          <VideoPanel />
          <SourceControl />
        </div>
        <AlertFeed />
      </div>
    </div>
  );
}
