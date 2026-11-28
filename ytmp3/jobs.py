"""Auftrags-Warteschlange: Aufträge laufen nacheinander in einem Hintergrund-Thread."""
from __future__ import annotations

import json
import queue
import shutil
import threading
import time
import traceback
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .config import SettingsStore
from .errors import AppError, Cancelled
from .history import History
from .paths import default_temp_dir, logs_dir

STEPS: list[tuple[str, str, float, float]] = [
    ("queued", "Wartet", 0.0, 0.0),
    ("probe", "URL prüfen", 0.0, 0.04),
    ("download", "Herunterladen", 0.04, 0.45),
    ("tracklist", "Trackliste", 0.45, 0.5),
    ("analyze", "Analyse", 0.5, 0.65),
    ("review", "Prüfung", 0.65, 0.65),
    ("cut", "Schneiden", 0.65, 0.88),
    ("tag", "Taggen", 0.88, 0.94),
    ("save", "Speichern", 0.94, 1.0),
    ("done", "Fertig", 1.0, 1.0),
]
_STEP_RANGE = {s[0]: (s[2], s[3]) for s in STEPS}
STEP_LABELS = {s[0]: s[1] for s in STEPS}

SUMMARY_FIELDS = (
    "id", "kind", "mode", "url", "input_path", "status", "phase", "step", "progress", "message", "title",
    "created", "updated", "error", "needs_review", "tracklist_source", "duration",
)


@dataclass
class Job:
    id: str
    kind: str  # auto | download | split
    mode: str = "auto"  # auto | step
    url: str = ""
    input_path: str = ""
    tracklist_text: str = ""
    expected_tracks: int | None = None
    status: str = "queued"  # queued | running | review | done | error | cancelled
    phase: str = "prepare"  # prepare | finish
    step: str = "queued"
    progress: float = 0.0
    message: str = ""
    title: str = ""
    created: float = field(default_factory=time.time)
    updated: float = field(default_factory=time.time)
    workdir: str = ""
    source_path: str = ""
    source_codec: str = ""
    preview_path: str = ""
    thumbnail_path: str = ""
    cover_path: str = ""
    cover_enabled: bool = True
    info: dict = field(default_factory=dict)
    album: dict = field(default_factory=dict)
    tracks: list = field(default_factory=list)
    end: float | None = None
    duration: float | None = None
    candidates: dict = field(default_factory=dict)
    tracklist_source: str = ""
    silences: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    review_reasons: list = field(default_factory=list)
    error: str = ""
    error_detail: str = ""
    outputs: list = field(default_factory=list)
    extra_outputs: list = field(default_factory=list)
    needs_review: bool = False
    suggested: list = field(default_factory=list)
    metadata_match: dict = field(default_factory=dict)  # MusicBrainz-Treffer (id, url, title, artist)

    def to_dict(self, full: bool = True) -> dict[str, Any]:
        if not full:
            d = {k: getattr(self, k) for k in SUMMARY_FIELDS}
            d["track_count"] = len(self.tracks)
            d["output_count"] = len(self.outputs)
            d["has_cover"] = bool(self.cover_path) and Path(self.cover_path).exists() and self.cover_enabled
            d["warning_count"] = len(self.warnings)
            d["channel"] = self.info.get("channel") or self.info.get("uploader") or ""
        else:
            d = asdict(self)
            d["has_cover"] = bool(self.cover_path) and Path(self.cover_path).exists() and self.cover_enabled
            d["has_source"] = bool(self.source_path) and Path(self.source_path).exists()
            d["description"] = (self.info.get("description") or "")[:5000]
            d.pop("info", None)
            d["info"] = {k: self.info.get(k) for k in ("title", "channel", "uploader", "duration", "webpage_url", "upload_date", "id")}
        d["step_label"] = STEP_LABELS.get(self.step, self.step)
        return d


class JobManager:
    def __init__(self, settings: SettingsStore, history: History, start_worker: bool = True):
        self.settings = settings
        self.history = history
        self.jobs: dict[str, Job] = {}
        self._lock = threading.RLock()
        self._queue: "queue.Queue[str | None]" = queue.Queue()
        self._cancel: dict[str, threading.Event] = {}
        self._logs: dict[str, list[str]] = {}
        self.current: str | None = None
        self._restore()
        self._cleanup_old()
        self._worker: threading.Thread | None = None
        if start_worker:
            self._worker = threading.Thread(target=self._run, name="job-worker", daemon=True)
            self._worker.start()

    # ------------------------------------------------------------------ Verzeichnisse
    @property
    def temp_root(self) -> Path:
        custom = self.settings.get()["storage"].get("temp_dir") or ""
        p = Path(custom) if custom else default_temp_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p

    def log_path(self, job: Job) -> Path:
        return logs_dir() / f"{datetime.fromtimestamp(job.created):%Y%m%d-%H%M%S}-{job.id}.log"

    # ------------------------------------------------------------------ Anlegen
    def create(self, kind: str, **kwargs: Any) -> Job:
        job_id = uuid.uuid4().hex[:10]
        job = Job(id=job_id, kind=kind, **kwargs)
        job.workdir = str(self.temp_root / job_id)
        Path(job.workdir).mkdir(parents=True, exist_ok=True)
        if not job.title:
            job.title = Path(job.input_path).stem if job.input_path else job.url
        with self._lock:
            self.jobs[job_id] = job
            self._cancel[job_id] = threading.Event()
        self.log(job, f"Auftrag angelegt ({kind}, Modus {job.mode}).")
        self.save(job)
        self._queue.put(job_id)
        return job

    # ------------------------------------------------------------------ Zustand
    def get(self, job_id: str) -> Job:
        job = self.jobs.get(job_id)
        if job is None:
            raise KeyError(job_id)
        return job

    def list(self) -> list[dict]:
        with self._lock:
            jobs = sorted(self.jobs.values(), key=lambda j: j.created, reverse=True)
            return [j.to_dict(full=False) for j in jobs]

    def snapshot(self, job_id: str) -> dict:
        with self._lock:
            d = self.get(job_id).to_dict(full=True)
            d["log"] = list(self._logs.get(job_id, [])[-300:])
            return d

    def cancel_event(self, job_id: str) -> threading.Event:
        with self._lock:
            return self._cancel.setdefault(job_id, threading.Event())

    def save(self, job: Job) -> None:
        job.updated = time.time()
        try:
            wd = Path(job.workdir)
            wd.mkdir(parents=True, exist_ok=True)
            with self._lock:
                data = asdict(job)
            tmp = wd / "job.json.tmp"
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            tmp.replace(wd / "job.json")
        except OSError:
            pass

    def log(self, job: Job, msg: str) -> None:
        line = f"{datetime.now():%H:%M:%S}  {msg}"
        with self._lock:
            lines = self._logs.setdefault(job.id, [])
            lines.append(line)
            if len(lines) > 1000:
                del lines[:200]
        try:
            with self.log_path(job).open("a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except OSError:
            pass

    def warn(self, job: Job, msg: str) -> None:
        with self._lock:
            if msg not in job.warnings:
                job.warnings.append(msg)
        self.log(job, f"Hinweis: {msg}")

    def step(self, job: Job, step: str, message: str = "") -> None:
        with self._lock:
            job.step = step
            job.progress = _STEP_RANGE.get(step, (job.progress, job.progress))[0]
            if message:
                job.message = message
        if message:
            self.log(job, message)
        self.save(job)

    def progress(self, job: Job, fraction: float | None, message: str | None = None) -> None:
        lo, hi = _STEP_RANGE.get(job.step, (0.0, 1.0))
        with self._lock:
            if fraction is not None:
                job.progress = lo + (hi - lo) * max(0.0, min(1.0, fraction))
            if message is not None:
                job.message = message
            job.updated = time.time()

    # ------------------------------------------------------------------ Aktionen
    def enqueue(self, job: Job, phase: str | None = None) -> None:
        with self._lock:
            if phase:
                job.phase = phase
            job.status = "queued"
            job.error = ""
            job.error_detail = ""
            self._cancel[job.id] = threading.Event()
        self.save(job)
        self._queue.put(job.id)

    def cancel(self, job_id: str) -> None:
        job = self.get(job_id)
        self.cancel_event(job_id).set()
        with self._lock:
            if job.status in ("queued", "review"):
                job.status = "cancelled"
                job.message = "Abgebrochen"
        self.log(job, "Abbruch angefordert.")
        self.save(job)

    def retry(self, job_id: str) -> Job:
        job = self.get(job_id)
        if job.status not in ("error", "cancelled"):
            raise AppError("Nur fehlgeschlagene oder abgebrochene Aufträge können wiederholt werden.")
        phase = job.phase if job.source_path and Path(job.source_path).exists() else "prepare"
        if phase == "finish" and not job.tracks:
            phase = "prepare"
        self.log(job, "Auftrag wird erneut gestartet.")
        self.enqueue(job, phase)
        return job

    def remove(self, job_id: str) -> None:
        job = self.get(job_id)
        if job.status == "running":
            raise AppError("Ein laufender Auftrag kann nicht entfernt werden – bitte zuerst abbrechen.")
        with self._lock:
            self.jobs.pop(job_id, None)
            self._cancel.pop(job_id, None)
        shutil.rmtree(job.workdir, ignore_errors=True)

    def clear_finished(self) -> int:
        removed = 0
        for j in list(self.jobs.values()):
            if j.status in ("done", "cancelled"):
                self.remove(j.id)
                removed += 1
        return removed

    # ------------------------------------------------------------------ Worker
    def _run(self) -> None:
        from . import pipeline

        while True:
            job_id = self._queue.get()
            if job_id is None:
                break
            job = self.jobs.get(job_id)
            if job is None or job.status != "queued":
                continue
            ev = self.cancel_event(job_id)
            if ev.is_set():
                continue
            self.current = job_id
            with self._lock:
                job.status = "running"
                job.error = ""
            self.save(job)
            try:
                if job.phase == "finish":
                    pipeline.finish(self, job)
                else:
                    pipeline.prepare(self, job)
            except Cancelled:
                with self._lock:
                    job.status = "cancelled"
                    job.message = "Abgebrochen"
                self.log(job, "Auftrag abgebrochen.")
            except AppError as exc:
                with self._lock:
                    job.status = "error"
                    job.error = exc.message
                    job.error_detail = exc.detail
                    job.message = exc.message
                self.log(job, f"Fehler: {exc.message}" + (f"\n{exc.detail}" if exc.detail else ""))
            except Exception as exc:  # pragma: no cover - Sicherheitsnetz
                with self._lock:
                    job.status = "error"
                    job.error = f"Unerwarteter Fehler: {exc}"
                    job.error_detail = traceback.format_exc()
                    job.message = job.error
                self.log(job, traceback.format_exc())
            finally:
                self.current = None
                self.save(job)

    def shutdown(self) -> None:
        for ev in self._cancel.values():
            ev.set()
        self._queue.put(None)

    # ------------------------------------------------------------------ Neustart
    def _restore(self) -> None:
        root = self.temp_root
        known = set(Job.__dataclass_fields__)
        for jf in root.glob("*/job.json"):
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
                job = Job(**{k: v for k, v in data.items() if k in known})
            except Exception:
                continue
            if job.status == "running":
                job.status = "error"
                job.error = "Der Auftrag wurde durch das Beenden des Programms unterbrochen."
                job.message = job.error
            self.jobs[job.id] = job
            self._cancel[job.id] = threading.Event()
            if job.status == "queued":
                self._queue.put(job.id)

    def _cleanup_old(self) -> None:
        days = int(self.settings.get()["storage"].get("keep_original_days", 7))
        limit = time.time() - days * 86400
        for job in list(self.jobs.values()):
            if job.status in ("done", "cancelled") and job.updated < limit:
                with self._lock:
                    self.jobs.pop(job.id, None)
                shutil.rmtree(job.workdir, ignore_errors=True)
