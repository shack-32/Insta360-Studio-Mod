"""Task-aware export diagnostics for Insta360 Studio.

The native worker hook tees plaintext worker logs into export_debug.log. This
module turns that stream into one record per export task, derives what actually
ran from the renderer's own log lines, and powers the live debug window.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import webbrowser
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Set, Tuple


DEBUG_FLAG = r"C:\Users\Public\export_debug.flag"
DEBUG_LOG = r"C:\Users\Public\export_debug.log"
DENOISE_FLAG = r"C:\Users\Public\denoise.flag"
NOTHUMB_FLAG = r"C:\Users\Public\nothumb.flag"
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "export_debug_state.json")
DEBUG_HTML_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug_window.html")

MAX_TASKS = 40
MAX_RAW_TAIL = 800
MAX_EVIDENCE = 12

LINE_RE = re.compile(
    r"^\[(\d\d-\d\d)\s+(\d\d:\d\d:\d\d\.\d+)\]\s+(\d+)\s+(\d+)\s+[IWE]\s+(.*)$"
)
TASK_START_RE = re.compile(r"Export2: exporting started,\s*task_id:\s*\{([^}]+)\}")
PROGRESS_RE = re.compile(r"\[export progress\]\s*\{([^}]+)\}\s*:\s*\[([0-9.]+)%\]")
CANCEL_RE = re.compile(r"Export2: cancel task:\s*\{([^}]+)\}")
RESOLUTION_RE = re.compile(r"Export Video Resolution:\s*(\d+)\s*\*\s*(\d+)")
VENC_RE = re.compile(
    r"vEncOpt:.*?width=(\d+)\s+height=(\d+)\s+fps=([0-9.]+)\s+bitrate=(\d+)"
)
CLIP_URL_RE = re.compile(r"clip\[\d+\]\s+urls=\[([^\]]+)\]")
CLIP_RESOURCE_RE = re.compile(r"Clip Resource:\s*(.+)$")
CLIP_COUNT_RE = re.compile(r"clip_count=(\d+)")
POST_FILTERS_RE = re.compile(r"set post filters:\s*(.+)$")
LUT_PASS_RE = re.compile(r"LutFilter\.cc:\d+:\s+filter in pass:\s*(\d+)")
DENOISE_GATE_RE = re.compile(
    r"GetBlockDenoiseData\]:\s+Export2: enable block denoiser,\s*clip:\s*(\d+),"
    r".*?denoise map:\s*(\S+)"
)
DENOISE_INIT_RE = re.compile(r"init block denoise w\s+(\d+)\s+h\s+(\d+)\s+type\s+(\d+)")
DENOISE_VERSION_RE = re.compile(r"algo_block_denoise\.cc:\d+:\s+\[AlgoBlockDenoise\] version is:\s*(\S+)")
STAB_TYPE_RE = re.compile(r"set stab type:\s*([A-Za-z0-9_]+)")
STAB_TYPE_RELOAD_RE = re.compile(r"ReloadFilterLocked stab type:\s*([A-Za-z0-9_]+)")
SPHERE_STABILIZER_RE = re.compile(r"SphereRenderModelImpl\.cc:\d+:.*set stabilizer:\s*(\S+)")
FLOWSTATE_RE = re.compile(r"FlowstateChooser\.cc:\d+:\s*(flowstate [^\r\n]+)")
FOOTAGE_FILTER_RE = re.compile(r"set footage filter:\s*(.+)$")
PROJECT_TYPE_RE = re.compile(r"set project type:\s*(\d+)")
APPLIED_POST_RE = re.compile(r"applied\s+(\d+)\s+post-filters for clip")
MOTION_RE = re.compile(r"MotionBlurFilter|MotionNDFilter|motion[_-]?nd", re.IGNORECASE)

IGNORED_STAB_TYPES = {"kStill"}


def _local_epoch(month_day: str, clock: str) -> float:
    """Convert Studio's year-less [MM-DD hh:mm:ss.mmm] stamp to a local epoch."""
    now = datetime.now()
    try:
        month, day = [int(x) for x in month_day.split("-")]
        hour, minute, rest = clock.split(":")
        second = float(rest)
        base_second = int(second)
        micro = int(round((second - base_second) * 1_000_000))
        year = now.year
        candidate = datetime(year, month, day, int(hour), int(minute), base_second, micro)
        if candidate > now + timedelta(days=2):
            candidate = candidate.replace(year=year - 1)
        return candidate.timestamp()
    except Exception:
        return 0.0


def _short_text(text: str, limit: int = 230) -> str:
    cleaned = re.sub(r"\s+", " ", text.replace("\x00", "")).strip()
    if len(cleaned) > limit:
        return cleaned[: limit - 3] + "..."
    return cleaned


def _put_evidence(bucket: List[Dict[str, str]], key: str, text: str) -> None:
    for item in bucket:
        if item["key"] == key:
            item["text"] = text
            return
    bucket.append({"key": key, "text": _short_text(text)})
    if len(bucket) > MAX_EVIDENCE:
        del bucket[0]


@dataclass
class ExportTask:
    id: str
    pid: int
    started_text: str
    started_epoch: float
    started_iso: str
    status: str = "running"
    finished_epoch: Optional[float] = None
    last_seen_epoch: float = 0.0
    last_clock: str = ""
    request: Dict[str, Any] = field(default_factory=dict)
    clips: List[str] = field(default_factory=list)
    clip_count: Optional[int] = None
    resolution: Optional[List[int]] = None
    resolution_final: bool = False
    fps: Optional[float] = None
    bitrate_bps: Optional[int] = None
    progress: Optional[float] = None
    progress_seen: bool = False
    progress_rate_ema: Optional[float] = None
    progress_last_value: Optional[float] = None
    progress_last_epoch: Optional[float] = None
    has_performance: bool = False
    end_count: int = 0
    performance_filters: List[str] = field(default_factory=list)
    post_filters: List[str] = field(default_factory=list)
    applied_post_count: Optional[int] = None
    denoise_gate: bool = False
    denoise_init: bool = False
    denoise_mapper: bool = False
    denoise_perf_frames: int = 0
    denoise_perf_time_ms: float = 0.0
    lut_attached: bool = False
    lut_executed: bool = False
    lut_pass: Optional[int] = None
    flowstate_on: bool = False
    flowstate_off: bool = False
    flowstate_line: str = ""
    stabilizer_attached: bool = False
    stabilizer_explicit_off: bool = False
    stabilizer_types: Dict[str, int] = field(default_factory=dict)
    stabilizer_order: List[str] = field(default_factory=list)
    preferred_stab_type: Optional[str] = None
    footage_filter: str = ""
    project_type: Optional[int] = None
    evidence_denoise: List[Dict[str, str]] = field(default_factory=list)
    evidence_lut: List[Dict[str, str]] = field(default_factory=list)
    evidence_stab: List[Dict[str, str]] = field(default_factory=list)
    evidence_other: List[Dict[str, str]] = field(default_factory=list)
    raw_tail: List[str] = field(default_factory=list)
    raw_count: int = 0
    optional_other: Set[str] = field(default_factory=set)

    def add_raw(self, line: str) -> None:
        self.raw_count += 1
        self.raw_tail.append(line)
        if len(self.raw_tail) > MAX_RAW_TAIL:
            del self.raw_tail[: len(self.raw_tail) - MAX_RAW_TAIL]

    def add_clip(self, value: str) -> None:
        value = value.strip().strip('"')
        if value and value not in self.clips:
            self.clips.append(value)

    def title(self) -> str:
        if self.clips:
            base = os.path.basename(self.clips[0].replace("\\", "/"))
            if len(self.clips) > 1:
                return f"{base} +{len(self.clips) - 1} clips"
            if self.clip_count and self.clip_count > 1:
                return f"{base} · {self.clip_count}-clip project"
            return base
        if self.clip_count and self.clip_count > 1:
            return f"{self.clip_count}-clip project export"
        return "Preparing export..."

    def duration_seconds(self) -> float:
        end = self.finished_epoch if self.finished_epoch else self.last_seen_epoch
        return max(0.0, (end or self.started_epoch) - self.started_epoch)

    def eta_seconds(self) -> Optional[float]:
        if self.status in ("completed", "cancelled"):
            return 0.0
        if (
            self.progress is None
            or self.progress >= 100.0
            or self.progress_rate_ema is None
            or self.progress_rate_ema <= 0.0
            or self.progress_last_value is None
            or self.progress_last_epoch is None
        ):
            return None
        base_eta = (100.0 - self.progress_last_value) / self.progress_rate_ema
        since_update = max(0.0, self.last_seen_epoch - self.progress_last_epoch)
        return max(0.0, base_eta - since_update)

    def _stab_choice(self) -> Optional[str]:
        if self.preferred_stab_type:
            return self.preferred_stab_type
        for name in reversed(self.stabilizer_order):
            if name not in IGNORED_STAB_TYPES:
                return name
        if self.stabilizer_order:
            return self.stabilizer_order[-1]
        return None

    def _denoise_check(self) -> Dict[str, Any]:
        requested = self.request.get("denoise_requested")
        started = self.denoise_gate or self.denoise_init
        executed = self.denoise_perf_time_ms > 0
        actual = started or executed
        terminal = self.status in ("completed", "cancelled")
        if executed:
            engine = (
                f"block_denoise_filter ran · {self.denoise_perf_frames:,} frames · "
                f"{self.denoise_perf_time_ms / max(1, self.denoise_perf_frames):.1f} ms/frame avg"
            )
        elif started:
            engine = "Denoise gate accepted; renderer is preparing the block denoiser"
        elif self.denoise_mapper:
            engine = "Only the post-denoise frame mapper appeared; no denoiser was created"
        else:
            engine = "No denoiser evidence yet"

        if requested is True:
            if executed:
                state = "pass"
                label = "ON · Rendered"
                verdict = "Verified ON"
            elif terminal and started:
                state = "warn"
                label = "ON · Started, no filter timing"
                verdict = "Unconfirmed"
            elif terminal:
                state = "fail"
                label = "ON · Denoiser never ran"
                verdict = "Mismatch"
            elif started:
                state = "pending"
                label = "ON · Denoiser started, awaiting frames"
                verdict = "Starting"
            else:
                state = "pending"
                label = "ON · Waiting for renderer"
                verdict = "Pending"
        elif requested is False:
            if actual:
                state = "fail"
                label = "OFF · Denoiser ran anyway"
                verdict = "Mismatch"
            elif terminal:
                state = "pass"
                label = "OFF · Skipped"
                verdict = "Verified OFF"
            else:
                state = "pending"
                label = "OFF · Awaiting skip confirmation"
                verdict = "Pending"
        else:
            if executed:
                state = "info"
                label = "ON · Observed"
                verdict = "Observed ON"
            elif started and terminal:
                state = "warn"
                label = "Denoiser started, no filter timing"
                verdict = "Unconfirmed"
            elif started:
                state = "pending"
                label = "Denoiser starting"
                verdict = "Starting"
            elif terminal:
                state = "info"
                label = "OFF · Observed"
                verdict = "Observed OFF"
            else:
                state = "pending"
                label = "Awaiting evidence"
                verdict = "Pending"
        return {
            "state": state,
            "verdict": verdict,
            "label": label,
            "requested": requested,
            "observed": True if actual else (False if terminal else None),
            "engine": engine,
            "mapper_only": self.denoise_mapper and not actual,
            "started": started,
            "executed": executed,
            "perf": {
                "frames": self.denoise_perf_frames,
                "sum_ms": round(self.denoise_perf_time_ms, 2),
            }
            if self.denoise_perf_time_ms > 0
            else None,
        }

    def _lut_check(self) -> Dict[str, Any]:
        terminal = self.status in ("completed", "cancelled")
        look_name = self.request.get("look_name") or "Not captured"
        if self.lut_attached and self.lut_executed:
            state = "pass"
            label = "ON · Rendered"
            verdict = "Verified ON"
        elif self.lut_attached:
            if terminal:
                state = "warn"
                label = "Attached · no pass log"
                verdict = "Attached"
            else:
                state = "pending"
                label = "Attached · render starting"
                verdict = "Pending"
        elif terminal:
            state = "off"
            label = "OFF · No LUT filter attached"
            verdict = "Observed OFF"
        else:
            state = "pending"
            label = "Waiting for render model"
            verdict = "Pending"
        if self.post_filters:
            filters_text = ", ".join(self.post_filters)
            engine = f"Post filters: {filters_text}"
        else:
            engine = "No post-filter list captured yet"
        return {
            "state": state,
            "verdict": verdict,
            "label": label,
            "look_name": look_name,
            "look_file": self.request.get("look_file") or "",
            "attached": self.lut_attached,
            "executed": self.lut_executed,
            "pass": self.lut_pass,
            "engine": engine,
        }

    def _stab_check(self) -> Dict[str, Any]:
        terminal = self.status in ("completed", "cancelled")
        choice = self._stab_choice()
        on = self.stabilizer_attached or self.flowstate_on
        if on:
            state = "pass"
            label = "ON · FlowState"
            verdict = "ON"
        elif self.stabilizer_explicit_off or self.flowstate_off:
            state = "off"
            label = "OFF · Disabled by renderer"
            verdict = "Observed OFF"
        elif terminal:
            state = "off"
            label = "OFF · No stabilizer attached"
            verdict = "Observed OFF"
        else:
            state = "pending"
            label = "Waiting for stabilizer"
            verdict = "Pending"

        mode_parts = []
        if self.flowstate_on:
            mode_parts.append("FlowState gyro")
        if "single stabilizer" in self.flowstate_line:
            mode_parts.append("single stabilizer")
        compute_match = re.search(r"compute type:\s*([A-Za-z0-9_]+)", self.flowstate_line)
        if compute_match:
            mode_parts.append(compute_match.group(1))
        mode = " · ".join(dict.fromkeys(mode_parts)) if mode_parts else ("Not attached" if not on else "Stabilizer attached")
        return {
            "state": state,
            "verdict": verdict,
            "label": label,
            "attached": bool(on),
            "mode": mode,
            "engine_type": choice or "",
            "engine_type_label": friendly_stab_type(choice),
            "footage_filter": self.footage_filter,
            "project_type": self.project_type,
            "types_seen": [
                {"name": name, "count": self.stabilizer_types.get(name, 0)}
                for name in self.stabilizer_order
            ],
            "flowstate_line": _short_text(self.flowstate_line, 180),
        }

    def _binary_alert(self) -> Optional[Dict[str, str]]:
        state = self.request.get("binary_state") or {}
        if not state:
            return None
        exe_ok = bool(state.get("exe_patched"))
        worker_ok = bool(state.get("worker_patched"))
        if exe_ok and worker_ok:
            return None
        return {
            "level": "error",
            "text": (
                "This export ran with a mixed build: main app "
                f"{'patched' if exe_ok else 'STOCK/UNPATCHED'}, worker "
                f"{'patched' if worker_ok else 'STOCK/UNPATCHED'}. "
                "Restore/tweaks may have swapped only one binary while the exporter stayed alive. "
                "Fully exit Studio and re-apply tweaks."
            ),
        }

    def summary(self) -> Dict[str, Any]:
        dc = self._denoise_check()
        lc = self._lut_check()
        sc = self._stab_check()
        alerts = []
        if dc["state"] == "fail":
            alerts.append(
                "Noise Reduction was requested ON, but the renderer completed without instantiating the denoiser."
                if dc["requested"] is True
                else "Noise Reduction was requested OFF, but the denoiser still executed."
            )
        binary_alert = self._binary_alert()
        if binary_alert:
            alerts.append(binary_alert["text"])
        return {
            "id": self.id,
            "short_id": self.id.split("-")[0],
            "pid": self.pid,
            "title": self.title(),
            "started": self.started_text,
            "started_iso": self.started_iso,
            "status": self.status,
            "duration_s": round(self.duration_seconds(), 2),
            "eta_s": None if self.eta_seconds() is None else round(self.eta_seconds(), 1),
            "resolution": self.resolution,
            "progress": self.progress,
            "denoise": {
                "state": dc["state"],
                "verdict": dc["verdict"],
                "label": dc["label"],
                "requested": dc["requested"],
            },
            "lut": {"state": lc["state"], "verdict": lc["verdict"], "label": lc["label"]},
            "stabilization": {"state": sc["state"], "verdict": sc["verdict"], "label": sc["label"]},
            "alert_count": len(alerts),
        }

    def detail(self) -> Dict[str, Any]:
        dc = self._denoise_check()
        lc = self._lut_check()
        sc = self._stab_check()
        alerts = []
        if dc["state"] == "fail":
            alerts.append(
                {
                    "level": "error",
                    "text": (
                        "Noise Reduction was requested ON, but the renderer completed without instantiating the denoiser."
                        if dc["requested"] is True
                        else "Noise Reduction was requested OFF, but the denoiser still executed."
                    ),
                }
            )
        elif dc["state"] == "warn":
            alerts.append(
                {
                    "level": "warn",
                    "text": "The denoiser started, but no block_denoise_filter timing was reported before the task ended.",
                }
            )
        if lc["state"] == "warn":
            alerts.append(
                {
                    "level": "warn",
                    "text": "A LUT filter was attached to the render model, but no LutFilter execution pass was logged.",
                }
            )
        if self.denoise_mapper and not (self.denoise_gate or self.denoise_init or self.denoise_perf_time_ms > 0):
            alerts.append(
                {
                    "level": "warn",
                    "text": "Only the block-denoise frame mapper is present. That is not proof that noise reduction ran.",
                }
            )
        binary_alert = self._binary_alert()
        if binary_alert:
            alerts.insert(0, binary_alert)
        return {
            **self.summary(),
            "request": self.request,
            "clip_count": self.clip_count or len(self.clips) or 1,
            "clips": self.clips,
            "fps": self.fps,
            "bitrate_bps": self.bitrate_bps,
            "has_performance": self.has_performance,
            "performance_filters": self.performance_filters,
            "post_filters": self.post_filters,
            "applied_post_filters": self.applied_post_count,
            "denoise": {**dc, "evidence": self.evidence_denoise},
            "lut": {**lc, "evidence": self.evidence_lut},
            "stabilization": {**sc, "evidence": self.evidence_stab},
            "other_evidence": self.evidence_other,
            "raw_tail": self.raw_tail,
            "raw_count": self.raw_count,
            "alerts": alerts,
        }


def friendly_stab_type(value: Optional[str]) -> str:
    if not value:
        return ""
    mapping = {
        "INS_ABSOLUTE_HORIZON_LINE_REFINE": "Absolute Horizon + Line Refine",
        "kStill": "Still",
    }
    return mapping.get(value, value.replace("_", " ").title())


class ExportDebugStore:
    """Incrementally parses export_debug.log into task records."""

    def __init__(
        self,
        log_path: str = DEBUG_LOG,
        snapshot_provider: Optional[Callable[[], Dict[str, Any]]] = None,
        state_file: str = STATE_FILE,
    ) -> None:
        self.log_path = log_path
        self.snapshot_provider = snapshot_provider
        self.state_file = state_file
        self.tasks: "OrderedDict[str, ExportTask]" = OrderedDict()
        self.current_by_pid: Dict[int, ExportTask] = {}
        self._prestart: Dict[int, List[Tuple[str, str, float]]] = {}
        self._last_pid: Optional[int] = None
        self._offset = 0
        self._snapshots: Dict[str, Dict[str, Any]] = self._load_snapshots()
        self._lock = threading.RLock()

    def _load_snapshots(self) -> Dict[str, Dict[str, Any]]:
        try:
            with open(self.state_file, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict):
                return data
        except Exception:
            pass
        return {}

    def _save_snapshots(self) -> None:
        try:
            tmp = self.state_file + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._snapshots, fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self.state_file)
        except Exception:
            pass

    def reset(self) -> None:
        with self._lock:
            self.tasks.clear()
            self.current_by_pid.clear()
            self._prestart.clear()
            self._last_pid = None
            self._offset = 0

    def clear_all(self) -> None:
        with self._lock:
            self.reset()
            self._snapshots.clear()
            self._save_snapshots()

    def update(self, live: bool = True) -> List[str]:
        """Read appended log bytes and return IDs of any newly seen tasks."""
        new_ids: List[str] = []
        with self._lock:
            try:
                size = os.path.getsize(self.log_path)
            except OSError:
                return new_ids
            if size < self._offset:
                self.reset()
            if size == self._offset:
                return new_ids
            try:
                with open(self.log_path, "rb") as fh:
                    fh.seek(self._offset)
                    chunk = fh.read()
                    self._offset = fh.tell()
            except OSError:
                return new_ids

            for raw in chunk.split(b"\n"):
                if not raw:
                    continue
                line = raw.decode("utf-8", errors="replace").replace("\x00", "").rstrip("\r\n")
                if not line.strip():
                    continue
                created = self._ingest_line(line, live=live)
                if created:
                    new_ids.append(created)
        return new_ids

    def _ingest_line(self, line: str, live: bool) -> Optional[str]:
        match = LINE_RE.match(line)
        if not match:
            # Stack traces / pretty-printed JSON are continuation lines from the
            # worker that most recently spoke. Attach them for the raw console.
            if self._last_pid is not None:
                task = self.current_by_pid.get(self._last_pid)
                if task:
                    task.add_raw(line)
            return None

        month_day, clock, pid_text, _tid_text, message = match.groups()
        pid = int(pid_text)
        self._last_pid = pid
        epoch = _local_epoch(month_day, clock)

        start = TASK_START_RE.search(message)
        if not start and "service::LogExportParams" in message:
            # Studio prints ExporterInfo2 / clip list a few milliseconds before
            # ProjectExporter2::Start emits the task id. Hold these lines so
            # they attach to the incoming export, not the previous task.
            self._prestart.setdefault(pid, []).append((line, message, epoch))
            return None
        created: Optional[str] = None
        if start:
            task_id = start.group(1)
            previous = self.current_by_pid.get(pid)
            if previous and previous.id != task_id:
                self._finalize(previous)
            task = self.tasks.get(task_id)
            if task is None:
                started = datetime.fromtimestamp(epoch) if epoch else datetime.now()
                snapshot = self._snapshots.get(task_id)
                if snapshot is None and live and self.snapshot_provider:
                    try:
                        raw_snap = self.snapshot_provider() or {}
                        snapshot = {
                            "denoise_requested": bool(raw_snap.get("denoise_flag")),
                            "nothumb_flag": bool(raw_snap.get("nothumb_flag")),
                            "look_name": raw_snap.get("look_name") or "Unknown",
                            "look_file": raw_snap.get("look_file") or "",
                            "binary_state": raw_snap.get("binary_state") or {},
                            "captured_at": started.isoformat(timespec="seconds"),
                        }
                    except Exception:
                        snapshot = None
                    if snapshot is not None:
                        self._snapshots[task_id] = snapshot
                        self._save_snapshots()
                task = ExportTask(
                    id=task_id,
                    pid=pid,
                    started_text=f"{month_day} {clock[:12]}",
                    started_epoch=epoch,
                    started_iso=started.isoformat(timespec="seconds"),
                    request=dict(snapshot or {}),
                )
                self.tasks[task_id] = task
                while len(self.tasks) > MAX_TASKS:
                    old_id, _ = self.tasks.popitem(last=False)
                    self._snapshots.pop(old_id, None)
                created = task_id
                for pending_line, pending_msg, pending_epoch in self._prestart.pop(pid, []):
                    task.add_raw(pending_line)
                    task.last_seen_epoch = max(task.last_seen_epoch, pending_epoch)
                    self._parse_message(task, pending_msg, pending_epoch)
            else:
                self._prestart.pop(pid, None)
            self.current_by_pid[pid] = task
        else:
            task = self.current_by_pid.get(pid)

        if task is None:
            return created

        task.last_seen_epoch = max(task.last_seen_epoch, epoch)
        task.last_clock = clock
        task.add_raw(line)
        self._parse_message(task, message, epoch)
        return created

    def _finalize(self, task: ExportTask) -> None:
        if task.status == "running":
            if task.has_performance or task.end_count > 0:
                task.status = "completed"
            else:
                task.status = "incomplete"
            task.finished_epoch = task.last_seen_epoch or None

    def _parse_message(self, task: ExportTask, message: str, epoch: float) -> None:
        if task.status == "completed" and PROGRESS_RE.search(message):
            task.status = "running"
            task.finished_epoch = None

        m = CLIP_COUNT_RE.search(message)
        if m:
            task.clip_count = max(task.clip_count or 0, int(m.group(1)))
        m = CLIP_URL_RE.search(message)
        if m:
            for value in m.group(1).split(";"):
                if value.strip():
                    task.add_clip(value)
        m = CLIP_RESOURCE_RE.search(message)
        if m:
            task.add_clip(m.group(1))

        m = VENC_RE.search(message)
        if m:
            if not task.resolution_final:
                task.resolution = [int(m.group(1)), int(m.group(2))]
                task.fps = float(m.group(3))
            task.bitrate_bps = int(m.group(4))
        m = RESOLUTION_RE.search(message)
        if m:
            task.resolution = [int(m.group(1)), int(m.group(2))]
            task.resolution_final = True

        m = PROGRESS_RE.search(message)
        if m and m.group(1) == task.id:
            new_prog = float(m.group(2))
            now_epoch = epoch or task.last_seen_epoch
            if task.progress_last_value is None or task.progress_last_epoch is None:
                task.progress_last_value = new_prog
                task.progress_last_epoch = now_epoch
            else:
                delta_p = new_prog - task.progress_last_value
                delta_t = now_epoch - task.progress_last_epoch
                if delta_p < -1.0:
                    # Progress reset (e.g. new phase/clip); re-anchor cleanly.
                    task.progress_last_value = new_prog
                    task.progress_last_epoch = now_epoch
                    task.progress_rate_ema = None
                elif delta_p >= 0.2 and delta_t >= 0.4:
                    inst_rate = delta_p / delta_t
                    if task.progress_rate_ema is None:
                        task.progress_rate_ema = inst_rate
                    else:
                        alpha = 0.25
                        task.progress_rate_ema = (alpha * inst_rate) + ((1.0 - alpha) * task.progress_rate_ema)
                    task.progress_last_value = new_prog
                    task.progress_last_epoch = now_epoch
            task.progress = new_prog
            task.progress_seen = True
        m = CANCEL_RE.search(message)
        if m and m.group(1) == task.id:
            task.status = "cancelled"
            task.finished_epoch = epoch or task.last_seen_epoch

        m = POST_FILTERS_RE.search(message)
        if m:
            filters = [part.strip() for part in m.group(1).split(",") if part.strip()]
            if filters:
                task.post_filters = filters
                if any("LutFilter" in part for part in filters):
                    task.lut_attached = True
                    _put_evidence(
                        task.evidence_lut,
                        "attached",
                        "Render model post filters: " + ", ".join(filters),
                    )
                else:
                    _put_evidence(
                        task.evidence_other,
                        "post_filters",
                        "Render model post filters: " + ", ".join(filters),
                    )
        m = APPLIED_POST_RE.search(message)
        if m:
            task.applied_post_count = max(task.applied_post_count or 0, int(m.group(1)))
        m = LUT_PASS_RE.search(message)
        if m:
            task.lut_executed = True
            task.lut_pass = int(m.group(1))
            _put_evidence(task.evidence_lut, "executed", f"LutFilter executed in pass {task.lut_pass}")

        if "blockDenoiseMapper set frame mapper" in message:
            task.denoise_mapper = True
        if DENOISE_GATE_RE.search(message) or "Export2: enable block denoiser" in message:
            task.denoise_gate = True
            gm = DENOISE_GATE_RE.search(message)
            if gm:
                _put_evidence(
                    task.evidence_denoise,
                    "gate",
                    f"Denoise gate accepted clip {gm.group(1)} (map {gm.group(2)})",
                )
            else:
                _put_evidence(task.evidence_denoise, "gate", "Denoise gate accepted the task")
        m = DENOISE_VERSION_RE.search(message)
        if m:
            _put_evidence(task.evidence_denoise, "version", f"Block denoiser model {m.group(1)}")
        m = DENOISE_INIT_RE.search(message)
        if m:
            task.denoise_init = True
            _put_evidence(
                task.evidence_denoise,
                "init",
                f"Block denoiser initialized at {m.group(1)}x{m.group(2)} (type {m.group(3)})",
            )
        if "Clip perfromanceDataList:" in message:
            task.has_performance = True
            payload = message.split("Clip perfromanceDataList:", 1)[1].strip()
            try:
                items = json.loads(payload)
            except Exception:
                items = []
            if isinstance(items, list):
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    name = item.get("name")
                    if name and name not in task.performance_filters:
                        task.performance_filters.append(name)
                    if name == "block_denoise_filter":
                        frames = int(item.get("frameCount") or 0)
                        total_ms = float(item.get("sumTimeMs") or 0)
                        task.denoise_perf_frames += frames
                        task.denoise_perf_time_ms += total_ms
                if task.denoise_perf_time_ms > 0:
                    mean = task.denoise_perf_time_ms / max(1, task.denoise_perf_frames)
                    _put_evidence(
                        task.evidence_denoise,
                        "perf",
                        f"block_denoise_filter ran on {task.denoise_perf_frames:,} frames "
                        f"({mean:.1f} ms/frame avg, {task.denoise_perf_time_ms / 1000:.1f}s total)",
                    )

        m = SPHERE_STABILIZER_RE.search(message)
        if m:
            value = m.group(1)
            if value.lower() == "null":
                task.stabilizer_explicit_off = True
                _put_evidence(task.evidence_stab, "sphere_null", "Sphere render model: stabilizer is null")
            else:
                task.stabilizer_attached = True
                task.stabilizer_explicit_off = False
                _put_evidence(
                    task.evidence_stab,
                    "sphere_attached",
                    f"Sphere render model attached stabilizer {value}",
                )
        m = FLOWSTATE_RE.search(message)
        if m:
            line = m.group(1)
            task.flowstate_line = line
            if re.search(r"flowstate\s+ON\b", line, re.IGNORECASE):
                task.flowstate_on = True
                task.flowstate_off = False
                _put_evidence(task.evidence_stab, "flowstate", "FlowState: " + line)
            elif re.search(r"flowstate\s+OFF\b", line, re.IGNORECASE):
                task.flowstate_off = True
                task.flowstate_on = False
                _put_evidence(task.evidence_stab, "flowstate", "FlowState: " + line)
        m = FOOTAGE_FILTER_RE.search(message)
        if m:
            task.footage_filter = m.group(1).strip()
        m = PROJECT_TYPE_RE.search(message)
        if m:
            task.project_type = int(m.group(1))

        stab_value = None
        sm = STAB_TYPE_RELOAD_RE.search(message) or STAB_TYPE_RE.search(message)
        if sm:
            stab_value = sm.group(1)
        if stab_value:
            if stab_value not in task.stabilizer_types:
                task.stabilizer_order.append(stab_value)
            task.stabilizer_types[stab_value] = task.stabilizer_types.get(stab_value, 0) + 1
            if stab_value not in IGNORED_STAB_TYPES:
                task.preferred_stab_type = stab_value
            _put_evidence(
                task.evidence_stab,
                "stab_type",
                f"Engine mode: {stab_value} ({friendly_stab_type(stab_value)})",
            )

        if MOTION_RE.search(message) and "MotionBlurSetting" not in message:
            _put_evidence(task.evidence_other, "motion_nd", "Motion ND reference: " + _short_text(message, 180))

        if "RenderExporter2Render::End" in message:
            task.end_count += 1
            if task.status == "running" and task.has_performance and task.end_count >= 2:
                task.status = "completed"
                task.finished_epoch = epoch or task.last_seen_epoch

    def latest_id(self) -> Optional[str]:
        with self._lock:
            if not self.tasks:
                return None
            return next(reversed(self.tasks))

    def get_task(self, task_id: Optional[str]) -> Optional[ExportTask]:
        with self._lock:
            if not task_id:
                return None
            return self.tasks.get(task_id)

    def task_summaries(self) -> List[Dict[str, Any]]:
        with self._lock:
            tasks = list(self.tasks.values())
        return [task.summary() for task in reversed(tasks)]

    def snapshot(self, task_id: Optional[str] = None) -> Dict[str, Any]:
        with self._lock:
            summaries = [task.summary() for task in reversed(list(self.tasks.values()))]
            latest = next(reversed(self.tasks)) if self.tasks else None
            chosen = self.tasks.get(task_id) if task_id else (self.tasks.get(latest) if latest else None)
            detail = chosen.detail() if chosen else None
            return {
                "generated_at": time.time(),
                "latest_task_id": latest,
                "task_count": len(self.tasks),
                "tasks": summaries,
                "selected_task": detail,
            }


class DebugRuntime:
    """Owns the capture flag, background log reader, and auto-open behaviour."""

    def __init__(
        self,
        store: ExportDebugStore,
        snapshot_provider: Callable[[], Dict[str, Any]],
        port: int = 8999,
        open_browser: Optional[Callable[[str], Any]] = None,
        logger: Optional[Callable[[str], None]] = None,
        flag_path: str = DEBUG_FLAG,
        log_path: str = DEBUG_LOG,
    ) -> None:
        self.store = store
        self.snapshot_provider = snapshot_provider
        self.port = port
        self.open_browser = open_browser or webbrowser.open_new_tab
        self.logger = logger or (lambda _msg: None)
        self.flag_path = flag_path
        self.log_path = log_path
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._last_client_at = 0.0
        self._last_seen_latest: Optional[str] = None
        self._last_opened_task: Optional[str] = None
        self._started_at = time.time()
        self._auto_open_enabled = True

    def start(self, background: bool = True) -> None:
        if self._thread and self._thread.is_alive():
            return
        self.set_capture(True, announce=False)
        self.store.update(live=False)
        self._last_seen_latest = self.store.latest_id()
        self._last_opened_task = self._last_seen_latest
        if not background:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch_loop, name="export-debug-watch", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)

    @property
    def capturing(self) -> bool:
        return os.path.exists(self.flag_path)

    def set_capture(self, enabled: bool, announce: bool = True) -> bool:
        try:
            if enabled:
                if not os.path.exists(self.flag_path):
                    with open(self.flag_path, "w", encoding="ascii") as fh:
                        fh.write("1")
                    if announce:
                        self.logger("Export Debug Capture ENABLED")
            else:
                if os.path.exists(self.flag_path):
                    os.remove(self.flag_path)
                    if announce:
                        self.logger("Export Debug Capture DISABLED")
        except Exception as exc:
            self.logger(f"Debug capture toggle error: {exc}")
        return self.capturing

    def note_client(self, client_id: str = "") -> None:
        with self._lock:
            self._last_client_at = time.monotonic()

    def should_auto_open(self, lag_seconds: float = 3.5) -> bool:
        with self._lock:
            return (time.monotonic() - self._last_client_at) > lag_seconds

    def clear(self) -> None:
        self.set_capture(True, announce=False)
        with open(self.log_path, "wb"):
            pass
        self.store.clear_all()
        self._last_seen_latest = None
        self._last_opened_task = None

    def debug_url(self, task_id: Optional[str] = None) -> str:
        url = f"http://127.0.0.1:{self.port}/debug"
        if task_id:
            url += "?task=" + task_id
        return url

    def _watch_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.scan_once()
            except Exception as exc:
                self.logger(f"Export debug watcher error: {exc}")
            self._stop.wait(0.35)

    def should_auto_open_locked(self, lag_seconds: float = 3.5) -> bool:
        return (time.monotonic() - self._last_client_at) > lag_seconds

    def scan_once(self) -> Optional[str]:
        """Run one background scan; return a task id when a browser was opened."""
        self.store.update(live=True)
        opened: Optional[str] = None
        with self._lock:
            latest = self.store.latest_id()
            if latest and latest != self._last_seen_latest:
                self._last_seen_latest = latest
                if (
                    self._auto_open_enabled
                    and self.capturing
                    and latest != self._last_opened_task
                    and self.should_auto_open_locked()
                ):
                    self._last_opened_task = latest
                    opened = latest
        if opened:
            self.open_browser(self.debug_url(opened))
        return opened

    def payload(self, task_id: Optional[str] = None, client_id: str = "") -> Dict[str, Any]:
        if client_id:
            self.note_client(client_id)
        data = self.store.snapshot(task_id)
        flags = {}
        try:
            flags = self.snapshot_provider() or {}
        except Exception:
            pass
        data.update(
            {
                "capturing": self.capturing,
                "denoise_flag": bool(flags.get("denoise_flag")),
                "nothumb_flag": bool(flags.get("nothumb_flag")),
                "active_look": flags.get("look_name") or "Unknown",
                "active_look_file": flags.get("look_file") or "",
                "binary_state": flags.get("binary_state") or {},
                "log_exists": os.path.exists(self.store.log_path),
                "service_uptime_s": round(time.time() - self._started_at, 1),
                "auto_open": self._auto_open_enabled,
            }
        )
        return data


def render_debug_html() -> str:
    with open(DEBUG_HTML_FILE, "r", encoding="utf-8") as fh:
        return fh.read()
