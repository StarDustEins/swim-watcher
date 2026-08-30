"use client";

import { Card, CardContent } from "@/components/ui/card";
import { useMonitor } from "@/lib/store";

export function StatsCards() {
  const detections = useMonitor((s) => s.detections);
  const eventsConnected = useMonitor((s) => s.eventsConnected);
  const alerts = useMonitor((s) => s.alerts);
  const inPool = detections.length;
  const warnings = detections.filter((d) => d.severity === "orange" || (d.severity === "red" && d.pending)).length;
  const alarms = detections.filter((d) => d.severity === "red" && !d.pending).length;
  const totalAlarms = alerts.filter((a) => a.severity === "red").length;

  const stats = [
    { label: "泳池中人数", value: inPool, cls: "text-foreground" },
    { label: "当前警告", value: warnings, cls: warnings > 0 ? "text-orange-400" : "text-foreground" },
    { label: "当前告警", value: alarms, cls: alarms > 0 ? "text-red-400" : "text-foreground" },
    { label: "累计红色告警", value: totalAlarms, cls: totalAlarms > 0 ? "text-red-400" : "text-foreground" },
  ];

  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5">
      {stats.map((s) => (
        <Card key={s.label} className="py-3">
          <CardContent className="px-4 py-0">
            <div className="text-xs text-muted-foreground">{s.label}</div>
            <div className={`mt-1 text-2xl font-bold ${s.cls}`}>{s.value}</div>
          </CardContent>
        </Card>
      ))}
      <Card className="py-3">
        <CardContent className="px-4 py-0">
          <div className="text-xs text-muted-foreground">分析链路</div>
          <div className="mt-1 flex items-center gap-2">
            <span className={`inline-block h-2.5 w-2.5 rounded-full ${eventsConnected ? "bg-emerald-400" : "bg-red-500"}`} />
            <span className="text-sm font-medium">{eventsConnected ? "已连接" : "未连接"}</span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
