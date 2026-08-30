# 泳池 AI 高危行为预警系统 — 实施计划

## 总体架构

```
┌─────────────────────── Backend (Python/FastAPI, /backend) ───────────────────────┐
│                                                                                  │
│  VideoSource (抽象)          Analyzer (1fps 采样)          VLMProvider (抽象)      │
│  ├─ DemoSource 合成泳池场景   frame ──JPEG──► prompt ──►  ├─ MockProvider         │
│  ├─ FileSource 上传的视频                                  ├─ OllamaProvider       │
│  └─ RtspSource 摄像头流        ◄── JSON 检测结果 ──         └─ OpenAI兼容(百炼等)   │
│        │ 25fps                                                     │             │
│        ▼                                                           ▼             │
│  aiortc VideoStreamTrack ──WebRTC──► 浏览器        EventTracker(平滑/去抖/冷却)   │
│                                     (视频流)                │                    │
│  WebSocket 信令 (offer/answer/ICE) ◄────────────────► 事件JSON(检测框+告警)        │
└──────────────────────────────────────────────────────────────────────────────────┘
                                            │
┌──────────────────── Frontend (Next.js 15 + shadcn/ui, /frontend) ────────────────┐
│  Dashboard: WebRTC <video> + Canvas 叠加橙/红检测框 │ 实时告警列表 │ 统计卡片 │    │
│  视频源控制(演示/上传/RTSP) │ VLM 后端设置 │ 声音报警                               │
└──────────────────────────────────────────────────────────────────────────────────┘
```

关键设计点：
- **检测框不烧录在视频帧里**：VLM 采样约 1fps，视频流 25fps。前端用 Canvas 按 VLM 返回的归一化坐标叠加绘制框，框随最新检测结果刷新，视频保持流畅低延迟。
- **告警去抖**：行为需连续 N 次采样确认才触发事件（防 VLM 抖动），同类告警有冷却时间。框位置用 EMA 平滑。
- **严重级别**：打闹/抽筋 → 🟠 橙色（警告）；挣扎/溺水 → 🔴 红色（告警）。
- **VLM 可配置**：Provider 抽象 + 环境变量选择。默认 Mock（演示模式无需任何模型即可跑通全流程），可切 Ollama（本机 NVIDIA GPU）或任何 OpenAI 兼容视觉 API（阿里百炼 qwen-vl 等）。

## 后端 `/backend`（uv 管理，Python 3.12 — aiortc 兼容性最稳）

依赖：`fastapi uvicorn aiortc opencv-python httpx pydantic-settings python-multipart websockets`

```
backend/app/
├── main.py            # FastAPI 入口、lifespan、路由挂载
├── config.py          # pydantic-settings: provider 类型、Ollama/云端 URL、采样率、阈值
├── video/
│   ├── source.py      # VideoSource 抽象 + SourceManager（帧队列、后台抓帧线程）
│   ├── demo.py        # 程序合成泳池场景（OpenCV 绘制水面、泳道、动画小人，脚本化危险行为）
│   ├── file.py        # 上传视频循环播放
│   └── rtsp.py        # RTSP 拉流（TCP transport、断线重连）
├── ai/
│   ├── provider.py    # VLMProvider Protocol: Detection{bbox, behavior, confidence, reason}
│   ├── mock.py        # 演示模式：对 DemoSource 返回脚本化检测结果
│   ├── ollama.py      # POST /api/chat，qwen2.5vl 等视觉模型，图片 base64
│   ├── openai_compat.py # OpenAI 兼容 /chat/completions（百炼 DashScope 等）
│   └── analyzer.py    # 采样循环线程：取帧→JPEG→VLM→解析JSON→EMA平滑→事件判定
├── rtc/
│   ├── track.py       # aiortc VideoStreamTrack：从 SourceManager 帧队列取帧
│   └── signaling.py   # /ws/ws-signaling：浏览器↔服务端 offer/answer/ICE 交换
├── events.py          # EventStore：事件存储（内存环形）、严重级别、冷却去重
└── schemas.py         # Pydantic 模型（Detection / AlertEvent / SourceConfig）
```

VLM Prompt 要点（中文，严格 JSON 输出）：
- 输入当前帧，输出 `{"detections": [{"bbox": [x1,y1,x2,y2] (归一化0-1000), "behavior": "normal|playing|cramp|struggling|drowning", "confidence": 0-1, "reason": "简短中文描述"}]}`
- 附带上一帧结果做变化参考，提高时序判断准确度。

API 路由：
- `POST /api/source` 切换视频源（demo / file / rtsp url）
- `POST /api/upload` 上传视频文件
- `GET  /api/events` 历史事件、`GET /api/health`（含 provider 探测）
- `WS   /ws/signaling` WebRTC 信令；`WS /ws/events` 告警+检测框实时推送（低频，仅元数据）

## 前端 `/frontend`（create-next-app + shadcn/ui）

Next.js 15 App Router + TypeScript + Tailwind。shadcn 组件：card, badge, button, select, dialog, alert, tabs, sonner。

```
frontend/
├── app/page.tsx           # 监控主面板
├── components/
│   ├── video-panel.tsx    # <video> + 绝对定位 <canvas> 叠加框（橙#f97316 / 红#ef4444，含标签+置信度）
│   ├── alert-feed.tsx     # 右侧实时告警流（级别徽章、行为、时间、原因）
│   ├── stats-cards.tsx    # 当前在场人数 / 橙色警告数 / 红色告警数 / 分析状态
│   ├── source-control.tsx # 演示模式 / 上传视频 / RTSP 地址 三种源切换
│   └── provider-badge.tsx # 显示当前 VLM 后端与连接状态
└── lib/
    ├── webrtc.ts          # 信令客户端（WS→RTCPeerConnection→video track）
    └── events.ts          # /ws/events 客户端 + Zustand 状态
```

## 实施顺序

1. 后端脚手架：uv 项目、FastAPI、config、健康检查
2. 视频源：DemoSource 合成场景（含脚本化"溺水/打闹"动画）→ FileSource → RtspSource
3. WebRTC：aiortc track + WS 信令，浏览器能看到画面
4. VLM 抽象 + Mock + Ollama + OpenAI 兼容 Provider，Analyzer 采样循环
5. EventTracker 平滑/去抖/冷却 + /ws/events 推送
6. 前端脚手架：create-next-app + shadcn init
7. 前端功能：WebRTC 播放 + Canvas 框叠加 + 告警流 + 统计 + 源控制
8. 端到端联调（演示模式全流程）+ README

## 验收标准

- `demo` 模式零依赖跑通：合成视频经 WebRTC 到浏览器，橙色/红色框实时叠加，告警流滚动
- 上传 mp4 / RTSP URL 均可切换并分析
- VLM 后端可通过配置切换（mock / ollama / OpenAI 兼容 API）
- 告警去抖生效：单次 VLM 误报不触发告警

## 环境说明

- Python 用 uv 固定 3.12（aiortc 编译轮子最稳），GPU 只影响 Ollama 推理速度，不影响架构
- 前后端分目录、分端口（8000 / 3000），前端 Next.js rewrites 代理 `/api` 与 `/ws` 避免跨域
