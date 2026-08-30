"use client";

import { Card, CardContent } from "@/components/ui/card";
import { useMonitor } from "@/lib/store";
import { BEHAVIOR_LABEL, SEVERITY_LABEL, type AlertEvent } from "@/lib/types";

function formatTime(ts: number) {
  return new Date(ts * 1000).toLocaleTimeString("zh-CN", { hour12: false });
}

function AlertRow({ alert }: { alert: AlertEvent }) {
  const red = alert.severity === "red";
  return (
    <div
      className={`rounded-md border-l-4 px-3 py-2 ${
        red ? "border-red-500 bg-red-950/40" : "border-orange-500 bg-orange-950/30"
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <span className={`text-sm font-semibold ${red ? "text-red-400" : "text-orange-400"}`}>
          {SEVERITY_LABEL[alert.severity]} · {BEHAVIOR_LABEL[alert.behavior]}
        </span>
        <span className="text-xs text-muted-foreground">
          {formatTime(alert.ts)} · 置信度 {(alert.confidence * 100).toFixed(0)}%
        </span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        目标 #{alert.track_id} — {alert.reason}
      </p>
    </div>
  );
}

export function AlertFeed() {
  const alerts = useMonitor((s) => s.alerts);
  return (
    <Card className="flex min-h-0 flex-1 flex-col">
      <CardContent className="flex min-h-0 flex-1 flex-col gap-2 p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold">告警记录</h2>
          <span className="text-xs text-muted-foreground">{alerts.length} 条</span>
        </div>
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto pr-1">
          {alerts.length === 0 && (
            <p className="py-8 text-center text-xs text-muted-foreground">暂无告警，一切正常</p>
          )}
          {alerts.map((a) => (
            <AlertRow key={a.id} alert={a} />
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
