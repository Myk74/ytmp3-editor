"""Lokaler HTTP-Dienst (FastAPI) – Schnittstelle zwischen Oberfläche und Python-Kern."""
from __future__ import annotations

import hmac
import mimetypes
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import APP_NAME, __version__, ai, analysis, cutter, dialogs, downloader, duplicates, musicbrainz, pipeline, tracklist
from .config import SettingsStore
from .errors import AppError
from .ffmpeg_util import ffmpeg_version, find_ffmpeg, set_ffmpeg_override
from .history import History
from .jobs import STEPS, JobManager
from .paths import THIS_PC, app_data_dir, container_to_host, default_music_dir, drive_label, host_root, host_to_container, local_data_dir, logs_dir, web_dir
from .tagger import FIELD_KEYS, FIELD_LABELS
from .tagtools import ToolSession, scan_folder, transform_texts
from .templates import PLACEHOLDERS, unknown_placeholders
from .textclean import clean_channel

mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("audio/webm", ".webm")
mimetypes.add_type("audio/ogg", ".opus")
mimetypes.add_type("audio/mp4", ".m4a")


class AppState:
    def __init__(self, settings: SettingsStore | None = None, start_worker: bool = True):
        self.settings = settings or SettingsStore()
        set_ffmpeg_override(self.settings.get()["general"].get("ffmpeg_path"))
        self.history = History()
        self.jobs = JobManager(self.settings, self.history, start_worker=start_worker)
        self.tools = ToolSession(local_data_dir() / "undo")
        self.dupes = duplicates.DuplicateFinder()
        self.update_state: dict[str, Any] = {"running": False, "result": None, "error": None}

    def auto_update_ytdlp(self) -> None:
        s = self.settings.get()["general"]
        if not s.get("auto_update_ytdlp"):
            return
        if time.time() - float(s.get("last_update_check") or 0) < 86400:
            return
        threading.Thread(target=self.run_update, daemon=True).start()

    def run_update(self) -> None:
        if self.update_state["running"]:
            return
        self.update_state = {"running": True, "result": None, "error": None}
        try:
            res = downloader.update_ytdlp()
            self.update_state = {"running": False, "result": res, "error": None}
        except Exception as exc:
            self.update_state = {"running": False, "result": None, "error": str(getattr(exc, "message", exc))}
        self.settings.update({"general": {"last_update_check": time.time()}})


def _err(status: int, message: str, detail: str = "") -> JSONResponse:
    return JSONResponse({"error": message, "detail": detail}, status_code=status)


def _browse_root() -> Path | None:
    root = os.environ.get("YTMP3_BROWSE_ROOT")
    return Path(root).resolve() if root else None


def _list_dirs(path: str) -> dict[str, Any]:
    """Unterordner für den Ordner-Auswahldialog der Oberfläche (Rückfall ohne nativen Dialog).

    Im Docker-Container sind die Laufwerke des Rechners unter /host eingebunden; nach außen
    erscheinen sie als Windows-Pfade (F:\\Musik), eingegebene Windows-Pfade werden übersetzt.
    """
    hroot = host_root()
    root = _browse_root()
    if hroot is not None:
        path = host_to_container(path)
    roots: list[dict[str, str]] = []
    if hroot is not None:
        base = Path(str(hroot))
        drives = sorted(d.name for d in base.iterdir() if d.is_dir()) if base.is_dir() else []
        roots = [{"name": drive_label(d), "path": f"{d}:\\"} for d in drives]
        music = os.environ.get("YTMP3_MUSIC_DIR")
        if music and Path(music).parent.is_dir():
            roots.insert(0, {"name": "Musik", "path": container_to_host(str(Path(music).parent))})
        roots.insert(0, {"name": THIS_PC, "path": ""})
    elif root is not None:
        roots = [{"name": str(root), "path": str(root)}]
    elif os.environ.get("YTMP3_CONTAINER") == "1":
        # Docker: normale Linux-Pfade, Start im Musikordner (/music)
        music = default_music_dir()
        roots = ([{"name": "Musik", "path": str(music)}] if music.is_dir() else []) + [{"name": "/", "path": "/"}]
    elif os.name == "nt":
        import string

        roots = [{"name": f"{d}:\\", "path": f"{d}:\\"} for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
        roots.insert(0, {"name": "Musik", "path": str(Path.home() / "Music")})
    else:
        roots = [{"name": "Persönlicher Ordner", "path": str(Path.home())}, {"name": "/", "path": "/"}]
    if not path:
        path = roots[0]["path"] if roots and hroot is None else str(hroot or Path.home())
    p = Path(path).expanduser()
    try:
        p = p.resolve()
    except OSError:
        pass
    if root is not None and p != root and root not in p.parents:
        p = root
    if not p.is_dir():
        raise AppError(f"Der Ordner „{container_to_host(str(p)) or path}“ existiert nicht.")
    dirs = []
    audio = 0
    try:
        for e in sorted(p.iterdir(), key=lambda e: e.name.lower()):
            try:
                if e.is_dir():
                    if not e.name.startswith((".", "$")) and e.name != "System Volume Information":
                        name = drive_label(e.name) if hroot is not None and p == Path(str(hroot)) else e.name
                        dirs.append({"name": name, "path": container_to_host(str(e))})
                elif e.suffix.lower() in duplicates.ALL_EXTS:
                    audio += 1
            except OSError:
                continue
    except PermissionError as exc:
        raise AppError("Auf diesen Ordner besteht kein Zugriff.") from exc
    parent = None
    if p.parent != p and (root is None or p != root):
        parent = container_to_host(str(p.parent))
    shown = container_to_host(str(p))
    return {"path": shown, "label": shown or THIS_PC, "parent": parent, "dirs": dirs, "audio_files": audio, "roots": roots}

_SKIP_DIRS = {"windows", "program files", "program files (x86)", "programdata", "appdata", "$recycle.bin",
              "system volume information", "node_modules", "__pycache__", "site-packages", ".git", ".venv", "venv"}


def _fold(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).casefold()


def _search_dirs(query: str, path: str = "", budget: float = 8.0, limit: int = 60) -> dict[str, Any]:
    """Sucht Ordner nach Namen (wie die Windows-Suche) – Breitensuche, flache Treffer zuerst, mit Zeitlimit."""
    from collections import deque

    words = [_fold(w) for w in (query or "").split() if w.strip()]
    if not words:
        raise AppError("Bitte einen Suchbegriff eingeben.")
    hroot = host_root()
    broot = _browse_root()
    if hroot is not None:
        base = Path(host_to_container(path))
    elif path:
        base = Path(path)
    elif os.name == "nt":
        import string

        base = None
    else:
        base = Path.home()
    if base is not None:
        if broot is not None and base != broot and broot not in base.parents:
            base = broot
        if not base.is_dir():
            raise AppError("Der Suchbereich existiert nicht.")
        starts = [base]
    else:
        starts = [Path(f"{d}:\\") for d in string.ascii_uppercase if Path(f"{d}:\\").exists()]
    queue = deque((s, 0) for s in starts)
    results: list[dict[str, str]] = []
    deadline = time.monotonic() + budget
    timed_out = False
    while queue:
        if time.monotonic() > deadline:
            timed_out = True
            break
        d, depth = queue.popleft()
        try:
            entries = sorted(os.scandir(d), key=lambda e: e.name.lower())
        except OSError:
            continue
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            name = e.name
            if name.startswith((".", "$")) or name.lower() in _SKIP_DIRS:
                continue
            folded = _fold(name)
            if all(w in folded for w in words):
                shown = container_to_host(e.path)
                results.append({"name": name, "path": shown, "parent": container_to_host(str(Path(e.path).parent))})
                if len(results) >= limit:
                    return {"results": results, "truncated": True, "timed_out": False}
            if depth < 14:
                queue.append((Path(e.path), depth + 1))
    return {"results": results, "truncated": False, "timed_out": timed_out}


LOCAL_HOSTS = ("127.0.0.1", "localhost")


def allowed_hosts_for(bind_host: str) -> tuple[str, ...]:
    """Erlaubte Host-Namen je nach Betriebsart. Leeres Tupel = keine Prüfung.

    - Desktop-Programm (Dienst nur auf 127.0.0.1): nur 127.0.0.1/localhost – schützt davor, dass fremde
      Webseiten über DNS-Rebinding die lokale App fernsteuern.
    - Server/Container (z. B. --host 0.0.0.0 auf einem NAS): keine Einschränkung, damit Zugriff über IP,
      Gerätenamen, Handy und Reverse-Proxy funktioniert. Optional mit YTMP3_ALLOWED_HOSTS einschränkbar.
    """
    extra = os.environ.get("YTMP3_ALLOWED_HOSTS", "").replace(";", ",").replace(" ", ",")
    listed = tuple(h.strip().lower().strip("[]") for h in extra.split(",") if h.strip())
    if bind_host in ("127.0.0.1", "localhost", "::1"):
        return LOCAL_HOSTS + listed
    if not listed or "*" in listed:
        return ()
    return LOCAL_HOSTS + listed


def create_app(state: AppState, token: str, allowed_hosts: tuple[str, ...] = LOCAL_HOSTS) -> FastAPI:
    app = FastAPI(title=APP_NAME, version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    web = web_dir()

    @app.middleware("http")
    async def guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
        if allowed_hosts and host not in allowed_hosts:
            return Response("Forbidden", status_code=403)
        if request.url.path.startswith("/api/"):
            supplied = request.headers.get("x-app-token") or request.query_params.get("t") or ""
            if not hmac.compare_digest(supplied, token):
                return _err(401, "Nicht autorisiert")
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):  # type: ignore[no-untyped-def]
        return _err(400, exc.message, exc.detail)

    @app.exception_handler(KeyError)
    async def key_error(_request: Request, exc: KeyError):  # type: ignore[no-untyped-def]
        return _err(404, "Auftrag nicht gefunden", str(exc))

    app.mount("/static", StaticFiles(directory=str(web)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        html = (web / "index.html").read_text(encoding="utf-8")
        html = html.replace("{{TOKEN}}", token).replace("{{VERSION}}", __version__)
        html = html.replace("{{CONTAINER}}", "true" if duplicates.in_container() else "false")
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    # ============================================================ System
    @app.get("/api/system/info")
    def system_info() -> dict:
        try:
            ff = find_ffmpeg()
        except AppError:
            ff = ""
        return {
            "app": APP_NAME,
            "version": __version__,
            "ytdlp": downloader.ytdlp_version(),
            "ffmpeg": ffmpeg_version() if ff else "nicht gefunden",
            "ffmpeg_path": ff,
            "data_dir": str(app_data_dir()),
            "logs_dir": str(logs_dir()),
            "temp_dir": str(state.jobs.temp_root),
            "python": sys.version.split()[0],
            "container": duplicates.in_container(),
            "update": state.update_state,
            "steps": [{"id": s[0], "label": s[1]} for s in STEPS],
            "placeholders": [{"name": n, "desc": d} for n, d in PLACEHOLDERS],
            "tag_fields": [{"key": k, "label": FIELD_LABELS[k]} for k in [*FIELD_KEYS, "cover"]],
            "formats": [{"id": k, "label": v["label"]} for k, v in cutter.FORMATS.items()],
        }

    @app.post("/api/system/update-ytdlp")
    def update_ytdlp() -> dict:
        threading.Thread(target=state.run_update, daemon=True).start()
        return {"started": True}

    @app.post("/api/system/open")
    def open_path(payload: dict = Body(...)) -> dict:
        p = Path(payload.get("path") or "")
        if not p.exists():
            raise AppError("Der Pfad existiert nicht (mehr).")
        if os.name == "nt":
            if p.is_file() or payload.get("select"):
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                os.startfile(str(p))  # type: ignore[attr-defined]
        else:  # pragma: no cover
            subprocess.Popen(["xdg-open" if sys.platform != "darwin" else "open", str(p if p.is_dir() else p.parent)])
        return {"ok": True}

    @app.post("/api/dialog/open")
    def dialog_open(payload: dict = Body(...)) -> dict:
        kind = payload.get("kind", "audio")
        if kind == "folder":
            folder = dialogs.open_folder()
            return {"paths": [folder] if folder else []}
        return {"paths": dialogs.open_files(kind, bool(payload.get("multiple", True)))}

    @app.get("/api/clipboard")
    def clipboard() -> dict:
        return {"text": dialogs.read_clipboard()}

    @app.post("/api/files/read-text")
    def read_text_file(payload: dict = Body(...)) -> dict:
        p = Path(payload.get("path") or "")
        if not p.is_file() or p.stat().st_size > 2_000_000:
            raise AppError("Die Textdatei kann nicht gelesen werden.")
        raw = p.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return {"text": raw.decode(enc)}
            except UnicodeDecodeError:
                continue
        return {"text": raw.decode("utf-8", "replace")}

    @app.post("/api/files/scan")
    def scan(payload: dict = Body(...)) -> dict:
        return {"paths": scan_folder(host_to_container(payload.get("folder") or ""), bool(payload.get("recursive", True)))}

    # ============================================================ Einstellungen
    @app.get("/api/settings")
    def get_settings() -> dict:
        return state.settings.get()

    @app.put("/api/settings")
    def put_settings(payload: dict = Body(...)) -> dict:
        # Zustimmung zur Cloud-KI nur über den eigenen Dialog (/api/ai/consent)
        if isinstance(payload.get("detection"), dict):
            payload["detection"].pop("ai_cloud_consent", None)
            payload["detection"].pop("ai_consent_date", None)
        data = state.settings.update(payload)
        if "general" in payload and "ffmpeg_path" in payload["general"]:
            set_ffmpeg_override(data["general"].get("ffmpeg_path"))
        return data

    @app.post("/api/settings/reset")
    def reset_settings() -> dict:
        return state.settings.reset()

    @app.post("/api/settings/validate-template")
    def validate_template(payload: dict = Body(...)) -> dict:
        from .storage import build_path

        tpl = payload.get("template") or ""
        sample = {
            "title": "Bohemian Rhapsody", "artist": "Queen", "album": "A Night at the Opera",
            "albumartist": "Queen", "year": "1975", "genre": "Rock", "track": 11, "tracktotal": 12,
            "disc": 1, "composer": "Freddie Mercury", "video_title": "Queen - A Night at the Opera (Full Album)",
            "channel": "Queen Official", "url": "https://www.youtube.com/watch?v=…", "date": "2019-05-03",
            "duration": "5:55", "video_id": "abc123",
        }
        s = state.settings.get()
        ext = cutter.extension(s["audio"])
        example = ""
        if payload.get("path", True):
            try:
                example = str(build_path(s["storage"]["target_dir"], tpl, sample, ext))
            except Exception:
                example = ""
        else:
            from .templates import render

            example = render(tpl, sample)
        return {"unknown": unknown_placeholders(tpl), "example": example}

    @app.get("/api/profiles")
    def profiles() -> dict:
        return {"profiles": state.settings.list_profiles(), "active": state.settings.get()["general"].get("active_profile")}

    @app.post("/api/profiles")
    def save_profile(payload: dict = Body(...)) -> dict:
        try:
            name = state.settings.save_profile(payload.get("name") or "")
        except ValueError as exc:
            raise AppError(str(exc)) from exc
        return {"name": name}

    @app.post("/api/profiles/{name}/load")
    def load_profile(name: str) -> dict:
        try:
            return state.settings.load_profile(name)
        except (FileNotFoundError, ValueError) as exc:
            raise AppError(str(exc)) from exc

    @app.delete("/api/profiles/{name}")
    def delete_profile(name: str) -> dict:
        state.settings.delete_profile(name)
        return {"ok": True}

    # ============================================================ KI (Stufe 3)
    @app.get("/api/ai/status")
    def ai_status() -> dict:
        return ai.status(state.settings.get())

    @app.post("/api/ai/key")
    def ai_set_key(payload: dict = Body(...)) -> dict:
        ai.set_key(payload.get("key") or "")
        return ai.status(state.settings.get())

    @app.delete("/api/ai/key")
    def ai_delete_key() -> dict:
        ai.delete_key()
        return ai.status(state.settings.get())

    @app.post("/api/ai/test")
    def ai_test() -> dict:
        return ai.test_connection(state.settings.get())

    @app.post("/api/ai/consent")
    def ai_consent(payload: dict = Body(...)) -> dict:
        from datetime import datetime

        if payload.get("accept"):
            state.settings.update({"detection": {"ai_enabled": True, "ai_mode": "cloud", "ai_cloud_consent": True, "ai_consent_date": datetime.now().isoformat(timespec="seconds")}})
        else:
            state.settings.update({"detection": {"ai_mode": "local", "ai_cloud_consent": False, "ai_consent_date": ""}})
        return {"settings": state.settings.get(), "status": ai.status(state.settings.get())}

    @app.post("/api/jobs/{job_id}/ai-tracklist")
    def job_ai_tracklist(job_id: str) -> dict:
        job = _editable(job_id)
        pipeline.ai_tracklist(state.jobs, job)
        state.jobs.save(job)
        return state.jobs.snapshot(job_id)

    # ============================================================ MusicBrainz (Stufe 3)
    @app.post("/api/musicbrainz/search")
    def mb_search(payload: dict = Body(...)) -> dict:
        contact = state.settings.get()["metadata"].get("musicbrainz_contact", "")
        return {"results": musicbrainz.search(payload.get("album") or "", payload.get("artist") or "", contact=contact)}

    @app.get("/api/musicbrainz/release/{mbid}")
    def mb_release(mbid: str) -> dict:
        return musicbrainz.release(mbid, state.settings.get()["metadata"].get("musicbrainz_contact", ""))

    @app.post("/api/jobs/{job_id}/musicbrainz")
    def job_musicbrainz(job_id: str, payload: dict = Body(...)) -> dict:
        job = _editable(job_id)
        pipeline.apply_musicbrainz(state.jobs, job, payload)
        return state.jobs.snapshot(job_id)

    # ============================================================ URL prüfen
    @app.post("/api/probe")
    def probe(payload: dict = Body(...)) -> dict:
        url = (payload.get("url") or "").strip()
        info = downloader.probe(url, bool(payload.get("playlist")))
        dup = state.history.find(url) if info["type"] == "video" else None
        info["duplicate"] = dup
        info["channel"] = clean_channel(info.get("channel"))
        return info

    # ============================================================ Aufträge
    @app.get("/api/jobs")
    def list_jobs() -> dict:
        return {"jobs": state.jobs.list(), "current": state.jobs.current}

    @app.post("/api/jobs")
    def create_jobs(payload: dict = Body(...)) -> dict:
        kind = payload.get("kind", "auto")
        mode = payload.get("mode", "auto")
        if kind not in ("auto", "download", "split"):
            raise AppError("Unbekannte Auftragsart")
        created = []
        if kind == "split":
            paths = payload.get("paths") or ([payload["path"]] if payload.get("path") else [])
            if not paths:
                raise AppError("Bitte eine Audiodatei auswählen.")
            for p in paths:
                if not Path(p).is_file():
                    raise AppError(f"Die Datei „{p}“ wurde nicht gefunden.")
                job = state.jobs.create(
                    "split",
                    mode=mode,
                    input_path=p,
                    tracklist_text=payload.get("tracklist_text") or "",
                    expected_tracks=int(payload["expected_tracks"]) if payload.get("expected_tracks") else None,
                )
                created.append(job.id)
        else:
            urls = payload.get("urls") or ([payload["url"]] if payload.get("url") else [])
            urls = [u.strip() for u in urls if u and u.strip()]
            if not urls:
                raise AppError("Bitte eine URL eingeben.")
            for u in urls:
                if not u.lower().startswith(("http://", "https://")):
                    raise AppError(f"„{u}“ ist keine gültige URL.")
            titles = payload.get("titles") or []
            for i, u in enumerate(urls):
                job = state.jobs.create(
                    kind,
                    mode=mode,
                    url=u,
                    title=titles[i] if i < len(titles) and titles[i] else u,
                    tracklist_text=payload.get("tracklist_text") or "",
                )
                created.append(job.id)
        return {"ids": created}

    @app.post("/api/jobs/clear-finished")
    def clear_finished() -> dict:
        return {"removed": state.jobs.clear_finished()}

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str) -> dict:
        return state.jobs.snapshot(job_id)

    @app.delete("/api/jobs/{job_id}")
    def delete_job(job_id: str) -> dict:
        state.jobs.remove(job_id)
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str) -> dict:
        state.jobs.cancel(job_id)
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/retry")
    def retry_job(job_id: str) -> dict:
        state.jobs.retry(job_id)
        return {"ok": True}

    def _editable(job_id: str):  # type: ignore[no-untyped-def]
        job = state.jobs.get(job_id)
        if job.status in ("running", "queued"):
            raise AppError("Der Auftrag wird gerade bearbeitet – bitte warten.")
        return job

    @app.put("/api/jobs/{job_id}/edit")
    def edit_job(job_id: str, payload: dict = Body(...)) -> dict:
        job = _editable(job_id)
        pipeline.update_from_editor(job, payload)
        state.jobs.save(job)
        return state.jobs.snapshot(job_id)

    @app.post("/api/jobs/{job_id}/confirm")
    def confirm_job(job_id: str, payload: dict = Body(...)) -> dict:
        job = _editable(job_id)
        pipeline.confirm(state.jobs, job, payload)
        return {"ok": True}

    @app.post("/api/jobs/{job_id}/preview")
    def preview_job(job_id: str, payload: dict = Body(default={})) -> dict:
        job = state.jobs.get(job_id)
        if payload:
            import copy

            tmp = copy.copy(job)
            tmp.album = dict(job.album)
            pipeline.update_from_editor(tmp, payload)
            return pipeline.preview(tmp, state.settings.get())
        return pipeline.preview(job, state.settings.get())

    @app.post("/api/jobs/{job_id}/reanalyze")
    def reanalyze_job(job_id: str, payload: dict = Body(default={})) -> dict:
        job = _editable(job_id)
        pipeline.reanalyze(state.jobs, job, payload)
        return state.jobs.snapshot(job_id)

    @app.post("/api/jobs/{job_id}/tracklist")
    def job_tracklist(job_id: str, payload: dict = Body(...)) -> dict:
        job = _editable(job_id)
        pipeline.apply_tracklist_text(state.jobs, job, payload.get("text") or "")
        state.jobs.save(job)
        return state.jobs.snapshot(job_id)

    @app.post("/api/jobs/{job_id}/undo")
    def undo_job(job_id: str) -> dict:
        job = _editable(job_id)
        removed = pipeline.undo_outputs(state.jobs, job)
        return {"removed": removed}

    @app.post("/api/jobs/{job_id}/cover")
    def job_cover(job_id: str, payload: dict = Body(...)) -> dict:
        job = _editable(job_id)
        if payload.get("remove"):
            pipeline.set_cover_from_file(job, state.settings.get(), None)
        else:
            pipeline.set_cover_from_file(job, state.settings.get(), payload.get("path"))
        state.jobs.save(job)
        return {"ok": True, "has_cover": job.cover_enabled}

    @app.get("/api/jobs/{job_id}/peaks")
    def job_peaks(job_id: str) -> dict:
        job = state.jobs.get(job_id)
        cache = Path(job.workdir) / "features.npz"
        if not cache.exists():
            raise AppError("Für diesen Auftrag liegt noch keine Analyse vor.")
        feats = analysis.Features.load(cache)
        return {**analysis.peaks_payload(feats), "silences": job.silences}

    @app.get("/api/jobs/{job_id}/audio")
    def job_audio(job_id: str) -> FileResponse:
        job = state.jobs.get(job_id)
        path = job.preview_path or job.source_path
        if not path or not Path(path).exists():
            raise HTTPException(404, "Audio nicht vorhanden")
        media = mimetypes.guess_type(path)[0] or "application/octet-stream"
        if media.startswith("video/"):
            media = "audio/" + media.split("/", 1)[1]
        return FileResponse(path, media_type=media)

    @app.get("/api/jobs/{job_id}/cover")
    def job_cover_image(job_id: str) -> Response:
        job = state.jobs.get(job_id)
        if not job.cover_path or not Path(job.cover_path).exists():
            raise HTTPException(404, "Kein Cover")
        return FileResponse(job.cover_path, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.get("/api/jobs/{job_id}/log")
    def job_log(job_id: str) -> Response:
        job = state.jobs.get(job_id)
        p = state.jobs.log_path(job)
        text = p.read_text(encoding="utf-8") if p.exists() else ""
        return Response(text, media_type="text/plain; charset=utf-8")

    # ============================================================ Trackliste (Einzelfunktion)
    @app.post("/api/tracklist/parse")
    def parse_tracklist(payload: dict = Body(...)) -> dict:
        text = payload.get("text") or ""
        res = tracklist.parse_text(text, payload.get("duration"), source="text")
        if not res.found and payload.get("ai") and text.strip():
            s = state.settings.get()
            res = ai.tracklist_from_metadata({"title": "", "description": text}, payload.get("duration"), s)
        return res.to_dict()

    @app.post("/api/tracklist/from-url")
    def tracklist_from_url(payload: dict = Body(...)) -> dict:
        url = (payload.get("url") or "").strip()
        info = downloader.fetch_info(url)
        cache: dict[str, list] = {}

        def fetcher() -> list:
            if "c" not in cache:
                cache["c"] = downloader.fetch_comments(url)
            return cache["c"]

        use_comments = payload.get("comments", True)
        res = tracklist.resolve(info, info.get("duration"), fetcher if use_comments else None)
        if not res.found and payload.get("ai"):
            res = ai.tracklist_from_metadata(info, info.get("duration"), state.settings.get(), fetcher if use_comments else None)
        out = res.to_dict()
        out["title"] = info.get("title")
        out["duration"] = info.get("duration")
        out["text"] = tracklist.tracks_to_text(out["tracks"])
        return out

    @app.post("/api/tracklist/to-text")
    def tracklist_to_text(payload: dict = Body(...)) -> dict:
        from .storage import cue_text

        tracks = payload.get("tracks") or []
        if payload.get("format") == "cue":
            return {"text": cue_text(payload.get("album") or {}, tracks, payload.get("audio_file") or "audio.mp3")}
        return {"text": tracklist.tracks_to_text(tracks)}

    # ============================================================ Tag-Editor
    @app.post("/api/tags/read")
    def tags_read(payload: dict = Body(...)) -> dict:
        return {"items": state.tools.read(payload.get("paths") or []), "undo_available": state.tools.tag_undo_available}

    @app.get("/api/tags/cover")
    def tags_cover(path: str) -> Response:
        from .tagger import read_cover

        data = read_cover(path)
        if not data:
            raise HTTPException(404, "Kein Cover")
        media = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"
        return Response(data, media_type=media, headers={"Cache-Control": "no-store"})

    @app.post("/api/tags/write")
    def tags_write(payload: dict = Body(...)) -> dict:
        return state.tools.write(payload.get("items") or [], state.settings.get())

    @app.post("/api/tags/undo")
    def tags_undo() -> dict:
        return {"restored": state.tools.undo_tags()}

    @app.post("/api/text/transform")
    def text_transform(payload: dict = Body(...)) -> dict:
        return {
            "results": transform_texts(
                payload.get("op") or "", payload.get("texts") or [], state.settings.get(), payload.get("case_mode")
            )
        }

    # ============================================================ Umbenennen
    @app.post("/api/rename/preview")
    def rename_preview(payload: dict = Body(...)) -> dict:
        return {
            "plan": state.tools.rename_plan(
                payload.get("paths") or [], payload.get("scheme") or "", payload.get("target_dir"), state.settings.get()
            )
        }

    @app.post("/api/rename/apply")
    def rename_apply(payload: dict = Body(...)) -> dict:
        return state.tools.rename_apply(
            payload.get("paths") or [], payload.get("scheme") or "", payload.get("target_dir"), state.settings.get()
        )

    @app.post("/api/rename/undo")
    def rename_undo() -> dict:
        return {"restored": state.tools.rename_undo()}

    # ============================================================ Ordner durchsuchen (ohne nativen Dialog, z. B. im Docker-Container)
    @app.get("/api/fs/list")
    def fs_list(path: str = "") -> dict:
        return _list_dirs(path)

    @app.get("/api/fs/search")
    def fs_search(q: str = "", path: str = "") -> dict:
        return _search_dirs(q, path)

    # ============================================================ Duplikate
    @app.post("/api/duplicates/scan")
    def dupes_scan(payload: dict = Body(...)) -> dict:
        return state.dupes.start(host_to_container(payload.get("folder") or ""), duplicates.Options.from_payload(payload))

    @app.get("/api/duplicates/status")
    def dupes_status() -> dict:
        return state.dupes.status()

    @app.post("/api/duplicates/cancel")
    def dupes_cancel() -> dict:
        state.dupes.cancel()
        return {"ok": True}

    @app.post("/api/duplicates/delete")
    def dupes_delete(payload: dict = Body(...)) -> dict:
        return state.dupes.delete(payload.get("paths") or [], payload.get("mode") or "")

    @app.post("/api/duplicates/undo")
    def dupes_undo() -> dict:
        return state.dupes.undo()

    @app.get("/api/duplicates/audio")
    def dupes_audio(path: str) -> FileResponse:
        if not state.dupes.is_known(path) or not Path(path).is_file():
            raise HTTPException(404, "Datei nicht im Suchergebnis")
        media = mimetypes.guess_type(path)[0] or "audio/mpeg"
        return FileResponse(path, media_type=media)

    # ============================================================ Verlauf
    @app.get("/api/history")
    def history() -> dict:
        return {"items": state.history.list()}

    @app.delete("/api/history")
    def clear_history() -> dict:
        state.history.clear()
        return {"ok": True}

    @app.delete("/api/history/{index}")
    def remove_history(index: int) -> dict:
        state.history.remove(index)
        return {"ok": True}

    return app
