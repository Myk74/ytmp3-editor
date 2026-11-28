"""M1 – Download und Metadaten über yt-dlp."""
from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .errors import AppError, Cancelled
from .ffmpeg_util import NO_WINDOW, find_ffmpeg

LogFn = Callable[[str], None]

INFO_KEYS = (
    "id", "title", "fulltitle", "channel", "uploader", "description", "chapters", "duration",
    "upload_date", "release_year", "webpage_url", "thumbnail", "extractor_key", "artist", "album",
    "track", "genre", "release_date", "is_live", "live_status",
)


class _Logger:
    def __init__(self, log: LogFn | None):
        self.log = log or (lambda _m: None)

    def debug(self, msg: str) -> None:
        if msg.startswith("[download]") or msg.startswith("[debug]"):
            return
        self.log(msg)

    def info(self, msg: str) -> None:
        self.log(msg)

    def warning(self, msg: str) -> None:
        self.log(f"Warnung: {msg}")

    def error(self, msg: str) -> None:
        self.log(f"Fehler: {msg}")


def ytdlp_version() -> str:
    try:
        from yt_dlp.version import __version__

        return __version__
    except Exception:
        return "nicht installiert"


def _base_opts(log: LogFn | None) -> dict[str, Any]:
    return {
        "quiet": True,
        "no_warnings": False,
        "noprogress": True,
        "socket_timeout": 30,
        "retries": 10,
        "fragment_retries": 10,
        "extractor_retries": 3,
        "logger": _Logger(log),
        "ffmpeg_location": find_ffmpeg(),
    }


def friendly_error(exc: BaseException) -> AppError:
    msg = str(exc)
    low = msg.lower()
    table = [
        (("unsupported url",), "Diese URL wird nicht unterstützt. Bitte einen Link zu einem Video oder einer Playlist angeben."),
        (("is not a valid url", "no such host", "name or service not known", "getaddrinfo failed"),
         "Die Adresse ist ungültig oder der Server ist nicht erreichbar."),
        (("private video",), "Das Video ist privat und kann nicht geladen werden."),
        (("confirm your age", "age-restricted", "inappropriate for some users"),
         "Das Video ist altersbeschränkt. Ohne Anmeldung kann es nicht geladen werden."),
        (("not available in your country", "geo restricted", "geo-restricted", "blocked it in your country"),
         "Das Video ist in deinem Land nicht verfügbar (Geo-Sperre)."),
        (("live event", "is live", "premieres in", "this live stream"),
         "Livestreams und angekündigte Premieren können nicht verarbeitet werden."),
        (("members-only", "join this channel", "requires payment", "purchase"),
         "Das Video ist nur für zahlende Mitglieder verfügbar."),
        (("video unavailable", "video is unavailable", "is not available", "has been removed", "does not exist", "http error 404", "incomplete youtube id"),
         "Das Video ist nicht (mehr) verfügbar."),
        (("sign in to confirm you", "not a bot"),
         "Die Plattform verlangt eine Anmeldung (Bot-Schutz). Bitte später erneut versuchen oder yt-dlp aktualisieren."),
        (("drm",), "Der Inhalt ist kopiergeschützt (DRM) und wird nicht unterstützt."),
        (("no space left",), "Der Datenträger ist voll."),
        (("timed out", "connection reset", "temporary failure", "network is unreachable", "http error 5"),
         "Netzwerkfehler – die Verbindung wurde unterbrochen."),
        (("requested format is not available",), "Für dieses Video ist keine Audiospur verfügbar."),
        (("nsig extraction failed", "signature extraction", "unable to extract"),
         "Die Plattform hat ihre Schnittstelle geändert. Bitte yt-dlp in den Einstellungen aktualisieren."),
    ]
    for needles, text in table:
        if any(n in low for n in needles):
            return AppError(text, msg)
    return AppError("Der Download ist fehlgeschlagen.", msg)


def _is_network_error(exc: BaseException) -> bool:
    low = str(exc).lower()
    return any(n in low for n in ("timed out", "connection reset", "temporary failure", "http error 5", "remote end closed"))


def _slim(info: dict[str, Any]) -> dict[str, Any]:
    out = {k: info.get(k) for k in INFO_KEYS if info.get(k) is not None}
    if out.get("chapters"):
        out["chapters"] = [
            {"start_time": c.get("start_time"), "end_time": c.get("end_time"), "title": c.get("title")}
            for c in out["chapters"]
        ]
    return out


def fetch_info(url: str, playlist: bool = False, log: LogFn | None = None) -> dict[str, Any]:
    """Liest Metadaten ohne Download. Für Playlists flach (nur Einträge)."""
    import yt_dlp

    opts = _base_opts(log) | {"skip_download": True, "noplaylist": not playlist, "extract_flat": "in_playlist"}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
            info = ydl.sanitize_info(info)
    except Exception as exc:
        raise friendly_error(exc) from exc
    if info is None:
        raise AppError("Unter dieser URL wurde nichts gefunden.")
    return info


def probe(url: str, playlist: bool = False) -> dict[str, Any]:
    """Zusammenfassung für die Startseite (Plattform, Playlist oder Einzelvideo, Länge …)."""
    url = (url or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        raise AppError("Bitte eine vollständige URL eingeben (beginnend mit https://).")
    info = fetch_info(url, playlist=playlist)
    has_list_param = "list=" in url
    if info.get("_type") == "playlist" or info.get("entries") is not None:
        entries = []
        for e in info.get("entries") or []:
            if not e:
                continue
            e_url = e.get("url") or e.get("webpage_url")
            if e_url and not e_url.startswith("http") and e.get("ie_key") == "Youtube":
                e_url = f"https://www.youtube.com/watch?v={e_url}"
            if not e_url and e.get("id"):
                e_url = f"https://www.youtube.com/watch?v={e['id']}"
            entries.append({"url": e_url, "title": e.get("title") or e_url, "duration": e.get("duration")})
        return {
            "type": "playlist",
            "title": info.get("title") or "Playlist",
            "channel": info.get("channel") or info.get("uploader") or "",
            "entries": entries,
            "count": len(entries),
            "extractor": info.get("extractor_key") or info.get("extractor"),
            "thumbnail": (info.get("thumbnails") or [{}])[-1].get("url") if info.get("thumbnails") else None,
        }
    if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
        raise AppError("Livestreams und angekündigte Premieren können nicht verarbeitet werden.")
    return {
        "type": "video",
        "title": info.get("title"),
        "channel": info.get("channel") or info.get("uploader") or "",
        "duration": info.get("duration"),
        "thumbnail": info.get("thumbnail"),
        "chapters": len(info.get("chapters") or []),
        "extractor": info.get("extractor_key") or info.get("extractor"),
        "playlist_available": has_list_param,
        "webpage_url": info.get("webpage_url") or url,
    }


def download(
    url: str,
    workdir: Path,
    progress: Callable[[float | None, str], None] | None = None,
    cancel: threading.Event | None = None,
    log: LogFn | None = None,
) -> tuple[Path, Path | None, dict[str, Any]]:
    """Lädt die beste Audiospur (ohne Umwandlung) und das Thumbnail. Wiederaufnahme über .part-Dateien."""
    import yt_dlp
    from yt_dlp.utils import DownloadCancelled

    workdir.mkdir(parents=True, exist_ok=True)

    def hook(d: dict) -> None:
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled("Abgebrochen")
        if progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            done = d.get("downloaded_bytes") or 0
            speed = d.get("speed")
            eta = d.get("eta")
            parts = []
            if speed:
                parts.append(f"{speed / 1024 / 1024:.1f} MB/s")
            if eta:
                parts.append(f"noch {int(eta)} s")
            progress(done / total if total else None, " · ".join(parts))

    opts = _base_opts(log) | {
        "format": "bestaudio/best",
        "outtmpl": {"default": str(workdir / "source.%(ext)s"), "thumbnail": str(workdir / "thumbnail.%(ext)s")},
        "writethumbnail": True,
        "noplaylist": True,
        "continuedl": True,
        "progress_hooks": [hook],
    }
    attempts = 3
    for attempt in range(1, attempts + 1):
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                info = ydl.sanitize_info(info)
            break
        except DownloadCancelled as exc:
            raise Cancelled() from exc
        except Exception as exc:
            if cancel is not None and cancel.is_set():
                raise Cancelled() from exc
            if attempt < attempts and _is_network_error(exc):
                if log:
                    log(f"Netzwerkfehler, neuer Versuch {attempt + 1}/{attempts} …")
                time.sleep(3 * attempt)
                continue
            raise friendly_error(exc) from exc
    if info.get("is_live"):
        raise AppError("Livestreams können nicht verarbeitet werden.")
    files = [d.get("filepath") for d in info.get("requested_downloads") or [] if d.get("filepath")]
    source = Path(files[0]) if files else next(iter(sorted(workdir.glob("source.*"))), None)
    if source is None or not Path(source).exists():
        raise AppError("Die heruntergeladene Datei wurde nicht gefunden.")
    thumbs = [p for p in workdir.glob("thumbnail.*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
    return Path(source), (thumbs[0] if thumbs else None), _slim(info)


def fetch_comments(url: str, max_comments: int = 40, log: LogFn | None = None) -> list[dict]:
    """Top-Kommentare (angepinnte zuerst) – häufig mit Titellisten."""
    import yt_dlp

    opts = _base_opts(log) | {
        "skip_download": True,
        "getcomments": True,
        "noplaylist": True,
        "extractor_args": {"youtube": {"max_comments": [str(max_comments), str(max_comments), "0", "0"], "comment_sort": ["top"]}},
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    comments = [c for c in (info or {}).get("comments") or [] if not c.get("parent") or c.get("parent") == "root"]
    comments.sort(key=lambda c: (not c.get("is_pinned"), not c.get("author_is_uploader"), -(c.get("like_count") or 0)))
    return comments


def update_ytdlp() -> dict[str, str]:
    """Aktualisiert yt-dlp (per pip bzw. in der installierten Version über ytdlp_update). Wirkt nach einem Neustart."""
    if getattr(sys, "frozen", False):
        from . import ytdlp_update

        return ytdlp_update.update()
    before = ytdlp_version()
    proc = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--upgrade", "--disable-pip-version-check", "yt-dlp"],
        capture_output=True,
        text=True,
        timeout=300,
        creationflags=NO_WINDOW,
    )
    if proc.returncode != 0:
        raise AppError("yt-dlp konnte nicht aktualisiert werden.", (proc.stderr or proc.stdout)[-800:])
    after = subprocess.run(
        [sys.executable, "-c", "from yt_dlp.version import __version__ as v; print(v)"],
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=NO_WINDOW,
    ).stdout.strip()
    return {"before": before, "after": after or before, "restart_needed": str(after != before)}
