"""Cascade analyzer: fast per-frame detector + temporal FSM + VLM label cache.

Pipeline per frame (detector_fps, e.g. 10 Hz):
    frame -> Detector (YOLO / demo boxes) -> per-track FSM update

The FSM decides severity from motion geometry and alerts fire IMMEDIATELY on
escalation (a real drowning cannot wait). In the background, worker threads
continuously re-label suspicious tracks with VLM crop classification; the
latest verdict is cached per track (LABEL_TTL_S) and fused into the displayed
state: the VLM refines semantics (抽筋 vs 挣扎 needs pixels, not motion) and a
confident "normal" downgrades false positives — red needs two consecutive
normal votes, orange one. The VLM never escalates beyond the FSM.

Submersion ghosts (lifeguard first-principle: "the kid who was just there is
gone"): a track that vanishes while its last-seen center is well inside the
pool — not near an edge, where disappearing means climbing out — is kept as a
ghost at its last position instead of being dropped at TRACK_TTL_S. Missing
for submerge_orange_s -> orange, submerge_red_s -> red; the ghost is cleared
when anyone is seen at the last-known spot again (resurfaced under a new id,
or it was just occlusion). Ghosts never get VLM jobs: there is nothing to see.
"""

import itertools
import json
import logging
import queue
import threading
import time

import cv2
import numpy as np

from ..config import settings
from ..events import EventHub
from ..schemas import (
    DANGER_SEVERITY,
    AlertEvent,
    Behavior,
    Severity,
    SourceKind,
    TrackState,
)
from ..video.source import SourceManager
from .detector import DemoBoxDetector, RawDetection, YoloDetector
from .fsm import FSM_BEHAVIOR, TrackFSM
from .mock import MockProvider
from .provider import VLMProvider

logger = logging.getLogger(__name__)

TRACK_TTL_S = 4.0  # drop tracks not seen for this long; must exceed a VLM
                   # round-trip or verdicts land on already-dead tracks
LABEL_TTL_S = 15.0  # a VLM label stays authoritative this long; must comfortably
                    # exceed the observed VLM round-trip (~8s on the local 27B)
                    # or the confirmation layer never gets to apply its verdicts
LABEL_MIN_CONF = 0.55
RED_COOLDOWN_S = 30.0  # red re-alerts are rate-limited; orange uses alert_cooldown
RED_RECHECK_S = 1.0  # active red tracks are re-labeled fast so FPs self-clear
VLM_WORKERS = 4  # parallel confirm calls (vLLM batches them)
SEVERITY_RANK = {Severity.NONE: 0, Severity.ORANGE: 1, Severity.RED: 2}

# FSM-only fallback text when the VLM layer is off or unsure
FSM_REASON = {
    "suspicious": "检测到异常原地运动模式",
    "playing": "多人近距离且动作剧烈，疑似打闹",
    "struggling": "原地高频扑腾、位移很小，疑似挣扎",
    "drowning": "持续下沉且自主运动减弱，疑似溺水",
    "normal": "",
}

RED_STATES = ("struggling", "drowning")

# 3x3 pool grid for human-readable positions: the lifeguard gets a location,
# not a verdict — this system reports facts, the lifeguard judges
ZONE_NAMES = (("左上", "中上", "右上"), ("左中", "中央", "右中"), ("左下", "中下", "右下"))


def _zone_of(bbox: list[float]) -> str:
    cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    row, col = min(2, int(cy / 1000 * 3)), min(2, int(cx / 1000 * 3))
    return ZONE_NAMES[row][col]


class _Track:
    __slots__ = ("fsm", "bbox", "missed_at", "ghost_since", "label", "label_ts", "normal_votes", "last_alert_ts", "last_alert_sev", "last_confirm_ts", "severity", "confirm_inflight")

    def __init__(self, track_id: int, det: RawDetection) -> None:
        self.fsm = TrackFSM(track_id)
        self.bbox = list(det.bbox)
        self.missed_at: float | None = None
        self.ghost_since: float | None = None  # vanished mid-pool at this ts (submersion watch)
        self.label: tuple[Behavior, float, str] | None = None  # (behavior, conf, reason)
        self.label_ts: float = 0.0
        self.normal_votes = 0  # consecutive confident "normal" VLM verdicts
        self.last_alert_ts: float = 0.0
        self.last_alert_sev = Severity.NONE  # cooldown applies per severity, never blocks escalation
        self.last_confirm_ts: float = 0.0
        self.severity = Severity.NONE
        self.confirm_inflight = False  # a VLM job for this track is queued/running


class CascadeAnalyzer:
    def __init__(self, manager: SourceManager, provider: VLMProvider, hub: EventHub) -> None:
        self._manager = manager
        self._provider = provider
        self._hub = hub
        self._running = threading.Event()
        self._detect_thread: threading.Thread | None = None
        self._vlm_threads: list[threading.Thread] = []
        self._vlm_queue: queue.PriorityQueue = queue.PriorityQueue(maxsize=32)
        self._vlm_seq = itertools.count()  # FIFO tiebreak within a priority class
        self._tracks: dict[int, _Track] = {}
        self._lock = threading.Lock()
        self._yolo: YoloDetector | None = None
        self._yolo_failed = False
        self._demo_provider = MockProvider(
            get_demo_state=lambda: manager.demo_state(None),
            frame_size=(settings.demo_width, settings.demo_height),
        )
        self._last_publish = 0.0
        self._source_kind: SourceKind | None = None
        self._roi = self._parse_roi(settings.pool_roi)
        # runtime stats (parity with Analyzer)
        self.last_sample_ts: float = 0.0
        self.last_latency_s: float = 0.0
        self.error_count: int = 0
        self.last_error: str = ""

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        self._running.set()
        self._detect_thread = threading.Thread(target=self._detect_loop, name="cascade-detect", daemon=True)
        self._detect_thread.start()
        for i in range(VLM_WORKERS):
            t = threading.Thread(target=self._vlm_loop, name=f"cascade-vlm-{i}", daemon=True)
            self._vlm_threads.append(t)
            t.start()

    def stop(self) -> None:
        self._running.clear()
        for t in [self._detect_thread, *self._vlm_threads]:
            if t is not None:
                t.join(timeout=5.0)

    @property
    def provider_name(self) -> str:
        det = "yolo" if self._yolo else ("demo-boxes" if self._manager.kind == SourceKind.DEMO else "detector")
        return f"cascade({det}+{self._provider.name})"

    def provider_health(self) -> bool:
        try:
            return bool(self._provider.health()) and not self._yolo_failed
        except Exception:
            return False

    # -- submersion zones -------------------------------------------------------
    @staticmethod
    def _parse_roi(raw: str) -> np.ndarray:
        """Pool polygon in normalized 0-1000 coords. Default: water fills most
        of the frame (matches the demo scene; configure per real camera)."""
        raw = raw.strip()
        try:
            pts = json.loads(raw) if raw else [[0, 200], [1000, 200], [1000, 1000], [0, 1000]]
            poly = np.array(pts, dtype=np.float32).reshape(-1, 2)
            if len(poly) < 3:
                raise ValueError("need >= 3 points")
            return poly
        except (ValueError, TypeError):
            logger.warning("invalid SW_POOL_ROI %r, falling back to full frame", raw)
            return np.array([[0, 0], [1000, 0], [1000, 1000], [0, 1000]], dtype=np.float32)

    def _vanished_in_pool(self, bbox: list[float]) -> bool:
        """Last-seen center well inside the pool -> disappearance means the person
        went under, not that they climbed out (exits happen at the edges)."""
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        return cv2.pointPolygonTest(self._roi, (float(cx), float(cy)), True) >= settings.exit_margin

    def _in_water(self, bbox: list[float]) -> bool:
        """Center inside the pool polygon. A lifeguard scans the WATER — people
        on the deck (standing, sitting on chairs) are not analyzed at all:
        no track, no FSM, no VLM. This is the single biggest false-positive
        filter on real footage, where deck boxes jitter into fake drowning."""
        cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        return cv2.pointPolygonTest(self._roi, (float(cx), float(cy)), False) >= 0

    # -- detect loop ------------------------------------------------------------
    def _get_detector(self):
        if self._manager.kind == SourceKind.DEMO:
            return DemoBoxDetector(self._manager)
        if self._yolo_failed:
            return None
        if self._yolo is None:
            try:
                self._yolo = YoloDetector(settings.yolo_model, settings.yolo_device, settings.yolo_conf)
            except Exception as exc:
                self._yolo_failed = True
                self.last_error = f"YOLO init failed: {exc}"
                logger.exception("YOLO init failed; cascade detector disabled")
                return None
        return self._yolo

    def _detect_loop(self) -> None:
        interval = 1.0 / max(settings.detector_fps, 1)
        while self._running.is_set():
            t0 = time.monotonic()
            frame, _ = self._manager.latest_frame()
            if frame is None:
                time.sleep(0.1)
                continue
            if self._manager.kind != self._source_kind:
                self._source_kind = self._manager.kind
                if self._yolo is not None:
                    self._yolo.reset()
                with self._lock:
                    self._tracks.clear()
                # drop queued VLM jobs from the old source: their crops and
                # track ids are meaningless now
                while not self._vlm_queue.empty():
                    try:
                        self._vlm_queue.get_nowait()
                    except queue.Empty:
                        break
                logger.info("source changed -> %s", self._source_kind)
            detector = self._get_detector()
            if detector is None:
                time.sleep(1.0)
                continue
            try:
                dets = detector.detect(frame)
            except Exception as exc:
                self.error_count += 1
                self.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("detect failed: %s", self.last_error)
                time.sleep(0.5)
                continue
            now = time.time()
            self.last_sample_ts = now
            self.last_latency_s = time.monotonic() - t0
            self._process(frame, dets, now)
            elapsed = time.monotonic() - t0
            if elapsed < interval:
                time.sleep(interval - elapsed)

    def _process(self, frame, dets: list[RawDetection], now: float) -> None:
        dets = [d for d in dets if self._in_water(d.bbox)]  # only the water is watched
        bboxes = {d.track_id: d.bbox for d in dets}
        live_centers = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in bboxes.values()]
        with self._lock:
            # pass 1: fold raw detections into the EMA-smoothed boxes
            for det in dets:
                tr = self._tracks.get(det.track_id)
                if tr is None:
                    tr = self._tracks[det.track_id] = _Track(det.track_id, det)
                elif tr.ghost_since is not None:
                    # resurfaced under the same track id (short dropouts keep it)
                    logger.info("track=%d resurfaced after %.1fs", det.track_id, now - tr.ghost_since)
                    tr.ghost_since = None
                    tr.normal_votes = 0
                a = settings.box_ema_alpha
                tr.bbox = [a * n + (1 - a) * o for n, o in zip(det.bbox, tr.bbox)]
                tr.missed_at = None
            # pass 2: the FSM reasons over SMOOTHED geometry — raw YOLO boxes of
            # half-submerged swimmers jitter hard (area/cy flicker), and that
            # jitter alone used to trip the sink/area drowning rules
            for det in dets:
                tr = self._tracks[det.track_id]
                others = [t.bbox for tid, t in self._tracks.items() if tid != det.track_id and t.missed_at is None]
                tr.fsm.update(now, tr.bbox, others)
                self._maybe_confirm(tr, frame, now)
                self._maybe_alert(tr, now)
            # missed tracks: mid-pool disappearance becomes a ghost (submersion
            # watch); anything else is pruned at the usual TTL
            for tid, tr in list(self._tracks.items()):
                if tid in bboxes:
                    continue
                if tr.missed_at is None:
                    tr.missed_at = now
                    if tr.fsm.age(now) >= settings.submerge_min_age_s and self._vanished_in_pool(tr.bbox):
                        tr.ghost_since = now
                        logger.info("track=%d vanished mid-pool -> submersion watch", tid)
                    continue
                if tr.ghost_since is None:
                    if now - tr.missed_at > TRACK_TTL_S:
                        del self._tracks[tid]
                    continue
                # ghost: cleared as soon as anyone is visible at the last-known
                # spot (resurfaced under a new id, or it was only occlusion);
                # otherwise severity escalates with missing time in _effective
                gx, gy = (tr.bbox[0] + tr.bbox[2]) / 2, (tr.bbox[1] + tr.bbox[3]) / 2
                r2 = settings.resurface_dist ** 2
                if any((cx - gx) ** 2 + (cy - gy) ** 2 < r2 for cx, cy in live_centers):
                    logger.info("ghost track=%d cleared: person at last-known spot after %.1fs",
                                tid, now - tr.ghost_since)
                    del self._tracks[tid]
                    continue
                self._maybe_alert(tr, now)
            if now - self._last_publish >= settings.sample_interval:
                self._last_publish = now
                self._hub.publish_detections([self._state_of(tr, now) for tr in self._tracks.values()])

    # -- effective behavior (FSM + VLM label cache fusion) ----------------------
    def _effective(self, tr: _Track, now: float) -> tuple[Behavior, Severity, float, str]:
        if tr.ghost_since is not None:
            # no fresh observations: report the FACT (where + how long gone),
            # severity grows with missing time; the lifeguard judges
            gone = now - tr.ghost_since
            zone = _zone_of(tr.bbox)
            if gone >= settings.submerge_red_s:
                return Behavior.DROWNING, Severity.RED, 0.9, f"{zone}区域目标没入水中 {gone:.0f} 秒未复浮"
            if gone >= settings.submerge_orange_s:
                return Behavior.SUSPICIOUS, Severity.ORANGE, 0.75, f"{zone}区域目标从水面消失 {gone:.0f} 秒"
            return Behavior.NORMAL, Severity.NONE, 0.5, ""
        fsm_state = tr.fsm.state
        behavior, severity = FSM_BEHAVIOR[fsm_state]
        conf, reason = 0.7, FSM_REASON[fsm_state]
        label_fresh = tr.label is not None and now - tr.label_ts < LABEL_TTL_S
        if label_fresh and tr.label is not None:
            lb, lconf, lreason = tr.label
            if lb != Behavior.NORMAL and lconf >= LABEL_MIN_CONF:
                # VLM refines semantics (label + reason) but NEVER escalates beyond
                # the FSM's geometric suspicion level; downgrading a red FSM state
                # requires higher confidence (safety-first).
                lsev = DANGER_SEVERITY.get(lb, Severity.NONE)
                behavior, conf, reason = lb, lconf, lreason
                if SEVERITY_RANK[lsev] < SEVERITY_RANK[severity]:
                    if SEVERITY_RANK[severity] < SEVERITY_RANK[Severity.RED] or lconf >= 0.7:
                        severity = lsev
            elif lb == Behavior.NORMAL and lconf >= 0.7:
                # confident "normal" cancels orange immediately; red needs TWO
                # consecutive normal votes (single-pass protection, safety-first)
                if SEVERITY_RANK[severity] < SEVERITY_RANK[Severity.RED] or tr.normal_votes >= 2:
                    behavior, severity, conf, reason = Behavior.NORMAL, Severity.NONE, lconf, lreason
        return behavior, severity, conf, reason

    def _state_of(self, tr: _Track, now: float) -> TrackState:
        behavior, severity, conf, reason = self._effective(tr, now)
        return TrackState(
            track_id=tr.fsm.track_id,
            bbox=[round(v, 1) for v in tr.bbox],
            behavior=behavior,
            confidence=round(conf, 2),
            reason=reason,
            severity=severity,
            pending=tr.ghost_since is not None,  # ghost box = last-seen position
        )

    # -- VLM labeling -------------------------------------------------------------
    def _maybe_confirm(self, tr: _Track, frame, now: float) -> None:
        """Queue one VLM crop classification for a suspicious track.

        Rate policy: active red states re-check fast (RED_RECHECK_S, so false
        reds self-clear quickly), orange at the regular interval. At most one
        job per track is in flight; tracks the VLM keeps calling normal stop
        consuming throughput until the FSM escalates them to red.
        """
        if not settings.vlm_confirm or tr.fsm.state == "normal" or tr.confirm_inflight:
            return
        is_red = tr.fsm.state in RED_STATES
        if not is_red and (tr.normal_votes >= 2 or tr.fsm.age(now) < TRACK_TTL_S):
            return
        interval = RED_RECHECK_S if is_red else settings.vlm_confirm_interval
        if now - tr.last_confirm_ts < interval:
            return
        jpeg = self._crop_jpeg(frame, tr.bbox)
        if jpeg is None:
            return
        tr.last_confirm_ts = now
        # lifeguard attention allocation: the most dangerous track gets the VLM
        # first (priority 0 = red, 1 = orange), FIFO within a class
        prio = 0 if is_red else 1
        try:
            self._vlm_queue.put_nowait((prio, next(self._vlm_seq), tr.fsm.track_id, jpeg, list(tr.bbox)))
            tr.confirm_inflight = True
        except queue.Full:
            logger.warning("confirm queue full, dropped track=%d", tr.fsm.track_id)

    def _vlm_loop(self) -> None:
        while self._running.is_set():
            try:
                _, _, track_id, jpeg, bbox = self._vlm_queue.get(timeout=1.0)
            except queue.Empty:
                continue
            try:
                # demo mode always uses scripted ground truth (the synthetic scene
                # is cartoon-like; a real VLM would misread it)
                provider = self._demo_provider if self._manager.kind == SourceKind.DEMO else self._provider
                det = provider.classify_crop(jpeg, bbox)
            except Exception as exc:
                self.error_count += 1
                self.last_error = f"{type(exc).__name__}: {exc}"
                logger.warning("VLM confirm failed: %s", self.last_error)
                det = None
            with self._lock:
                tr = self._tracks.get(track_id)
                if tr is None:
                    if det is not None:
                        logger.info("VLM verdict track=%d %s %.2f (track gone, dropped)",
                                    track_id, det.behavior.value, det.confidence)
                    continue
                tr.confirm_inflight = False
                if det is not None:
                    tr.label = (det.behavior, det.confidence, det.reason)
                    tr.label_ts = time.time()
                    if det.behavior == Behavior.NORMAL and det.confidence >= 0.7:
                        tr.normal_votes += 1
                    else:
                        tr.normal_votes = 0
                    logger.info(
                        "VLM verdict track=%d %s %.2f %s | %s",
                        track_id, det.behavior.value, det.confidence,
                        tr.fsm.state, det.reason[:40],
                    )

    @staticmethod
    def _crop_jpeg(frame, bbox_norm: list[float], pad: float = 0.2) -> bytes | None:
        h, w = frame.shape[:2]
        x1, y1, x2, y2 = [v / 1000 for v in bbox_norm]
        bw, bh = (x2 - x1) * pad, (y2 - y1) * pad
        px1, py1 = max(0, int((x1 - bw) * w)), max(0, int((y1 - bh) * h))
        px2, py2 = min(w, int((x2 + bw) * w)), min(h, int((y2 + bh) * h))
        if px2 - px1 < 16 or py2 - py1 < 16:
            return None
        crop = frame[py1:py2, px1:px2]
        # cap vision tokens: a smaller crop classifies 2-4x faster on vLLM
        ch, cw = crop.shape[:2]
        scale = 336 / max(ch, cw)
        if scale < 1.0:
            crop = cv2.resize(crop, (max(1, int(cw * scale)), max(1, int(ch * scale))), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else None

    # -- alerts ----------------------------------------------------------------------
    def _maybe_alert(self, tr: _Track, now: float) -> None:
        """Fire on severity escalation. Alerts are immediate — a cached
        confident-normal VLM label has already cleared the severity in
        _effective(), so anything reaching red here is unrefuted."""
        behavior, severity, conf, reason = self._effective(tr, now)
        rank = SEVERITY_RANK[severity]
        if rank <= SEVERITY_RANK[tr.severity]:
            tr.severity = severity  # remember de-escalations (VLM downgrade / recovery)
            return
        tr.severity = severity
        # cooldown rate-limits repeats of the SAME severity; it must never delay
        # an escalation (orange -> red fires immediately, safety-first)
        cooldown = RED_COOLDOWN_S if severity == Severity.RED else settings.alert_cooldown
        if severity == tr.last_alert_sev and now - tr.last_alert_ts < cooldown:
            return
        self._fire_alert(tr, now, behavior, severity, conf, reason)

    def _fire_alert(self, tr: _Track, now: float, behavior: Behavior, severity: Severity, conf: float, reason: str) -> None:
        tr.last_alert_ts = now
        tr.last_alert_sev = severity
        alert = AlertEvent(
            id=self._hub.next_id(),
            ts=now,
            track_id=tr.fsm.track_id,
            behavior=behavior,
            severity=severity,
            confidence=conf,
            bbox=[round(v, 1) for v in tr.bbox],
            reason=reason,
        )
        self._hub.publish_alert(alert)
        logger.info("ALERT %s track=%d %s (%s)", severity.value, alert.track_id, behavior.value, reason)
