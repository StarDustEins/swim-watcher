"use client";

import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { API_BASE } from "@/lib/config";
import { useMonitor } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

async function postSource(kind: string, url = "") {
  const res = await fetch(`${API_BASE}/api/source`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ kind, url }),
  });
  if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);
}

interface Asset {
  name: string;
  path: string;
  size_mb: number;
}

function AssetPicker({ busy, run }: { busy: boolean; run: (fn: () => Promise<void>, okMsg: string) => Promise<void> }) {
  const [assets, setAssets] = useState<Asset[]>([]);
  useEffect(() => {
    void fetch(`${API_BASE}/api/assets`)
      .then((r) => r.json())
      .then((d) => setAssets(d.assets ?? []))
      .catch(() => undefined);
  }, []);
  if (assets.length === 0) return null;
  return (
    <div className="space-y-1.5">
      <p className="text-xs font-medium">内置真实泳池素材（Wikimedia Commons）：</p>
      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
        {assets.map((a) => (
          <button
            key={a.path}
            disabled={busy}
            onClick={() => void run(() => postSource("file", a.path), `已加载 ${a.name}`)}
            className="flex items-center justify-between rounded-md border px-3 py-2 text-left text-xs hover:bg-accent disabled:opacity-50"
          >
            <span className="truncate">{a.name}</span>
            <span className="ml-2 shrink-0 text-muted-foreground">{a.size_mb}MB</span>
          </button>
        ))}
      </div>
    </div>
  );
}

export function SourceControl() {
  const sourceKind = useMonitor((s) => s.sourceKind);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [rtspUrl, setRtspUrl] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (fn: () => Promise<void>, okMsg: string) => {
    setBusy(true);
    try {
      await fn();
      toast.success(okMsg);
    } catch (e) {
      toast.error(`切换失败：${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  };

  const upload = async (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    const res = await fetch(`${API_BASE}/api/upload`, { method: "POST", body: fd });
    if (!res.ok) throw new Error((await res.json()).detail ?? res.statusText);
  };

  return (
    <Card>
      <CardContent className="p-4">
        <Tabs defaultValue="demo">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">视频源</h2>
            <TabsList>
              <TabsTrigger value="demo">演示</TabsTrigger>
              <TabsTrigger value="file">上传</TabsTrigger>
              <TabsTrigger value="rtsp">RTSP</TabsTrigger>
            </TabsList>
          </div>
          <TabsContent value="demo" className="pt-3">
            <div className="flex items-center justify-between gap-3">
              <p className="text-xs text-muted-foreground">内置合成泳池场景，包含打闹/抽筋/挣扎/溺水脚本化行为</p>
              <Button size="sm" variant={sourceKind === "demo" ? "secondary" : "default"} disabled={busy} onClick={() => run(() => postSource("demo"), "已切换到演示模式")}>
                {sourceKind === "demo" ? "当前模式" : "切换到演示"}
              </Button>
            </div>
          </TabsContent>
          <TabsContent value="file" className="pt-3">
            <div className="space-y-3">
              <AssetPicker busy={busy} run={run} />
              <div className="flex items-center justify-between gap-3 border-t pt-3">
                <p className="text-xs text-muted-foreground">或上传自己的视频（mp4/avi/mov/mkv/webm，循环播放）</p>
                <Button size="sm" disabled={busy} onClick={() => fileRef.current?.click()}>
                  选择视频
                </Button>
                <input
                  ref={fileRef}
                  type="file"
                  accept="video/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) void run(() => upload(f), `已加载 ${f.name}`);
                    e.target.value = "";
                  }}
                />
              </div>
            </div>
          </TabsContent>
          <TabsContent value="rtsp" className="pt-3">
            <div className="flex items-center gap-2">
              <Input
                placeholder="rtsp://192.168.1.10:554/stream"
                value={rtspUrl}
                onChange={(e) => setRtspUrl(e.target.value)}
                className="h-9 text-xs"
              />
              <Button size="sm" disabled={busy || !rtspUrl} onClick={() => run(() => postSource("rtsp", rtspUrl), "RTSP 拉流已开始")}>
                连接
              </Button>
            </div>
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}
