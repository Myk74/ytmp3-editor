"""Gesamtablauf: URL → Download → Trackliste → Analyse → (Prüfung) → Schneiden → Taggen → Speichern."""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import ai, analysis, cutter, downloader, musicbrainz, storage, tagger, tracklist
from .cover import make_cover
from .errors import AppError
from .ffmpeg_util import probe as media_probe
from .paths import app_data_dir
from .templates import format_duration
from .textclean import apply_case, apply_cleanup, clean_channel, split_artist_title

if TYPE_CHECKING:
    from .jobs import Job, JobManager

PLAYABLE = {".mp3", ".m4a", ".mp4", ".aac", ".webm", ".opus", ".ogg", ".oga", ".flac", ".wav"}
ALBUM_KEYS = ("album", "albumartist", "year", "genre", "composer", "disc")


# =============================================================================== Hilfen
def _features(mgr: "JobManager", job: "Job", progress: bool = True) -> analysis.Features:
    cache = Path(job.workdir) / "features.npz"
    if cache.exists():
        try:
            return analysis.Features.load(cache)
        except Exception:
            cache.unlink(missing_ok=True)
    cb = (lambda f: mgr.progress(job, f)) if progress else None
    feats = analysis.compute_features(job.source_path, job.duration, cb, mgr.cancel_event(job.id))
    feats.save(cache)
    return feats


def _corrections_path() -> Path:
    return app_data_dir() / "corrections.json"


def learned_bias(settings: dict) -> float:
    if not settings["detection"].get("learn_from_corrections"):
        return 0.0
    try:
        d = json.loads(_corrections_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return 0.0
    n = d.get("n", 0)
    if n < 5:
        return 0.0
    mean = d["sum"] / n
    var = max(0.0, d["sumsq"] / n - mean * mean)
    return round(mean, 3) if abs(mean) >= 0.15 and var ** 0.5 < 2.0 else 0.0


def record_corrections(job: "Job", final_starts: list[float], window: float) -> None:
    """Speichert manuelle Verschiebungen von Schnittpunkten ohne Stille (optional, zum Lernen)."""
    if len(final_starts) != len(job.suggested):
        return
    deltas = []
    for i, (s, f) in enumerate(zip(job.suggested, final_starts)):
        reason = job.tracks[i].get("reason") if i < len(job.tracks) else ""
        if i == 0 or reason == "silence":
            continue
        d = f - s
        if 0.05 < abs(d) < window:
            deltas.append(d)
    if not deltas:
        return
    path = _corrections_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {"n": 0, "sum": 0.0, "sumsq": 0.0}
    for d in deltas:
        data["n"] += 1
        data["sum"] += d
        data["sumsq"] += d * d
    path.write_text(json.dumps(data), encoding="utf-8")


def derive_album(job: "Job", s: dict) -> None:
    info = job.info or {}
    rules = s["tags"].get("cleanup_rules")
    vt = tracklist.parse_video_title(info.get("title") or job.title or "", rules)
    channel = clean_channel(info.get("channel") or info.get("uploader"))
    if job.kind == "download":
        album = {"album": info.get("album") or "", "albumartist": info.get("artist") or channel}
    else:
        album = {
            "album": info.get("album") or vt.get("album") or apply_cleanup(job.title, rules),
            "albumartist": info.get("artist") or vt.get("artist") or channel,
        }
    year = info.get("release_year") or vt.get("year") or tracklist.year_from_description(info.get("description"))
    album.update({"year": str(year or ""), "genre": info.get("genre") or "", "composer": "", "disc": ""})
    # vom Benutzer gesetzte Werte haben Vorrang
    for k, v in (job.album or {}).items():
        if v:
            album[k] = v
    job.album = {k: album.get(k, "") for k in ALBUM_KEYS}


def prepare_cover(job: "Job", s: dict, local_cover: bytes | None = None) -> None:
    out = Path(job.workdir) / "cover.jpg"
    if job.cover_path and Path(job.cover_path).exists():
        return
    src: Any = None
    if job.thumbnail_path and Path(job.thumbnail_path).exists():
        src = job.thumbnail_path
    elif local_cover:
        src = local_cover
    if src is None:
        return
    try:
        out.write_bytes(make_cover(src, int(s["tags"].get("cover_size", 800)), bool(s["tags"].get("cover_square", True))))
        job.cover_path = str(out)
    except AppError:
        job.cover_path = ""


def set_cover_from_file(job: "Job", s: dict, image_path: str | None) -> None:
    out = Path(job.workdir) / "cover.jpg"
    if image_path is None:
        job.cover_enabled = False
        return
    data = make_cover(image_path, int(s["tags"].get("cover_size", 800)), bool(s["tags"].get("cover_square", True)))
    out.write_bytes(data)
    job.cover_path = str(out)
    job.cover_enabled = True


def track_context(job: "Job", s: dict, index: int, total: int, track: dict, end: float) -> dict[str, Any]:
    info, album = job.info or {}, job.album or {}
    case = s["tags"].get("case_mode", "none")
    rules = s["tags"].get("cleanup_rules")
    upload = info.get("upload_date") or ""
    if len(upload) == 8 and upload.isdigit():
        upload = f"{upload[:4]}-{upload[4:6]}-{upload[6:]}"
    artist = track.get("artist") or album.get("albumartist") or ""
    return {
        "title": apply_case(apply_cleanup(track.get("title") or f"Track {index:02d}", rules), case),
        "artist": apply_case(artist, case),
        "album": apply_case(album.get("album", ""), case),
        "albumartist": apply_case(album.get("albumartist", ""), case),
        "year": album.get("year", ""),
        "genre": album.get("genre", ""),
        "composer": album.get("composer", ""),
        "disc": album.get("disc", ""),
        "track": index,
        "tracktotal": total,
        "video_title": info.get("title") or job.title,
        "channel": clean_channel(info.get("channel") or info.get("uploader")),
        "url": info.get("webpage_url") or job.url,
        "date": upload,
        "video_id": info.get("id", ""),
        "duration": format_duration(end - float(track.get("start") or 0)),
    }


def plan_outputs(job: "Job", s: dict) -> list[dict[str, Any]]:
    """Geplante Dateien inkl. Tags – Grundlage für Vorschau und Speichern."""
    tracks = sorted(job.tracks, key=lambda t: float(t.get("start") or 0))
    end_all = float(job.end or job.duration or 0)
    ext = cutter.extension(s["audio"])
    scheme = s["storage"]["download_scheme"] if job.kind == "download" else s["storage"]["naming_scheme"]
    target = s["storage"]["target_dir"]
    plan = []
    reserved: set[str] = set()
    total = len(tracks)
    for i, t in enumerate(tracks):
        start = float(t.get("start") or 0)
        end = float(tracks[i + 1]["start"]) if i + 1 < total else end_all
        ctx = track_context(job, s, i + 1, total, t, end)
        path = storage.build_path(target, scheme, ctx, ext, int(s["storage"].get("max_path_length", 240)))
        exists = path.exists() or str(path).lower() in reserved
        reserved.add(str(path).lower())
        plan.append(
            {
                "index": i + 1,
                "start": start,
                "end": end,
                "ctx": ctx,
                "tags": tagger.compute_tags(s["tags"], ctx),
                "path": path,
                "exists": exists,
            }
        )
    return plan


def preview(job: "Job", s: dict) -> dict[str, Any]:
    plan = plan_outputs(job, s)
    mode = s["storage"]["on_conflict"]
    target = Path(s["storage"]["target_dir"])
    items = []
    for p in plan:
        try:
            rel = str(p["path"].relative_to(target))
        except ValueError:
            rel = str(p["path"])
        items.append(
            {
                "index": p["index"],
                "start": p["start"],
                "end": p["end"],
                "path": str(p["path"]),
                "relative": rel,
                "exists": p["exists"],
                "action": ("überschreiben" if mode == "overwrite" else "überspringen" if mode == "skip" else "umbenennen")
                if p["exists"] else "neu",
                "tags": p["tags"],
            }
        )
    return {
        "target_dir": str(target),
        "format": s["audio"]["format"],
        "cover": bool(s["tags"]["fields"].get("cover")) and job.cover_enabled and bool(job.cover_path),
        "items": items,
    }


# =============================================================================== Phase 1
def prepare(mgr: "JobManager", job: "Job") -> None:
    s = mgr.settings.get()
    cancel = mgr.cancel_event(job.id)
    wd = Path(job.workdir)
    local_cover: bytes | None = None

    if job.kind in ("auto", "download"):
        if not (job.source_path and Path(job.source_path).exists()):
            mgr.step(job, "probe", "Metadaten werden gelesen …")
            dup = mgr.history.find(job.url)
            if dup:
                when = datetime.fromtimestamp(dup["date"]).strftime("%d.%m.%Y %H:%M")
                mgr.warn(job, f"Diese URL wurde bereits am {when} verarbeitet ({dup.get('files', 0)} Dateien).")
            mgr.step(job, "download", "Audio wird heruntergeladen …")
            src, thumb, info = downloader.download(
                job.url,
                wd,
                progress=lambda f, m: mgr.progress(job, f, f"Herunterladen … {m}" if m else None),
                cancel=cancel,
                log=lambda m: mgr.log(job, m),
            )
            job.info = info
            job.title = info.get("title") or job.title
            job.source_path = str(src)
            job.thumbnail_path = str(thumb) if thumb else ""
            mgr.log(job, f"Download fertig: {src.name}")
    else:
        src = Path(job.input_path)
        if not src.is_file():
            raise AppError(f"Die Datei „{src}“ wurde nicht gefunden.")
        job.source_path = str(src)
        job.info = job.info or {"title": src.stem}
        if src.suffix.lower() in tagger.AUDIO_EXTS:
            try:
                existing = tagger.read_tags(src)["tags"]
                for k in ALBUM_KEYS:
                    if existing.get(k) and not job.album.get(k):
                        job.album[k] = existing[k]
                local_cover = tagger.read_cover(src)
            except Exception:
                pass

    mi = media_probe(job.source_path)
    job.source_codec = mi.codec or ""
    if mi.duration:
        job.duration = mi.duration
    mgr.log(job, f"Quelle: {Path(job.source_path).name} ({job.source_codec}, {format_duration(job.duration)})")
    derive_album(job, s)
    prepare_cover(job, s, local_cover)

    if job.kind == "download":
        artist, title = split_artist_title(apply_cleanup(job.info.get("title") or job.title, s["tags"].get("cleanup_rules")))
        job.tracks = [{"title": title, "artist": artist or job.album.get("albumartist"), "start": 0.0, "conf": 100, "reason": "start"}]
        job.end = job.duration
        finish(mgr, job)
        return

    # ---------------------------------------------------------------- Trackliste
    mgr.step(job, "tracklist", "Trackliste wird ermittelt …")
    tl, rel = _obtain_tracklist(mgr, job, s)
    _set_candidates(job, s, tl)
    enrich_metadata(mgr, job, s, rel)

    # ---------------------------------------------------------------- Analyse
    mgr.step(job, "analyze", "Audio wird analysiert …")
    if Path(job.source_path).suffix.lower() not in PLAYABLE:
        preview_path = wd / "preview.m4a"
        if not preview_path.exists():
            cutter.make_preview(job.source_path, preview_path, cancel)
        job.preview_path = str(preview_path)
    feats = _features(mgr, job)
    job.duration = feats.duration
    run_analysis(mgr, job, s, feats)
    _decide_review(mgr, job, s)
    if job.needs_review:
        with mgr._lock:
            job.status = "review"
            job.step = "review"
            job.progress = 0.65
            job.message = "Bitte Schnittpunkte prüfen"
        mgr.log(job, "Prüfung erforderlich: " + "; ".join(job.review_reasons))
        mgr.save(job)
        return
    finish(mgr, job)


def _comments_fetcher(mgr: "JobManager", job: "Job", s: dict):  # type: ignore[no-untyped-def]
    """Lädt Kommentare höchstens einmal je Auftrag (für Regeln und KI gemeinsam)."""
    if not job.url or not s["detection"].get("use_comments", True):
        return None
    cache: dict[str, list[dict]] = {}

    def fetch() -> list[dict]:
        if "c" not in cache:
            cache["c"] = downloader.fetch_comments(job.url, log=lambda m: mgr.log(job, m))
        return cache["c"]

    return fetch


def _obtain_tracklist(mgr: "JobManager", job: "Job", s: dict) -> tuple[tracklist.TracklistResult, dict | None]:
    """Gibt (Trackliste, MusicBrainz-Treffer oder None) zurück."""
    log = lambda m: mgr.log(job, m)  # noqa: E731
    rel = None
    fetcher = _comments_fetcher(mgr, job, s)
    if job.tracklist_text.strip():
        tl = tracklist.parse_text(job.tracklist_text, job.duration, source="text")
        if not tl.found:
            mgr.warn(job, "In der angegebenen Trackliste wurden keine Zeitangaben erkannt.")
    elif job.kind == "auto":
        tl = tracklist.resolve(job.info, job.duration, fetcher, log=log)
    else:
        tl = tracklist.TracklistResult(source="none")

    # 4. KI-Auswertung unstrukturierter Beschreibungen (nur mit Zustimmung, nur Text)
    if not tl.found and job.kind == "auto" and (job.info.get("description") or fetcher):
        allowed, reason = ai.cloud_allowed(s)
        if allowed:
            try:
                res = ai.tracklist_from_metadata(job.info, job.duration, s, fetcher, log=log)
                if res.found:
                    tl = res
            except AppError as exc:
                mgr.warn(job, f"KI-Auswertung nicht möglich: {exc.message}")
        elif s["detection"].get("ai_enabled") and s["detection"].get("ai_mode") == "cloud":
            log(f"KI-Auswertung übersprungen: {reason}")

    # 5. Musikdatenbank: Titel und Längen für Aufnahmen ganz ohne Trackliste
    if not tl.found and s["metadata"].get("musicbrainz") and job.kind != "download":
        rel = _musicbrainz_auto(mgr, job, s, track_count=None)
        if rel:
            tl = musicbrainz.to_tracklist(rel)
            log(f"Trackliste von MusicBrainz übernommen: {rel['artist']} – {rel['title']} ({len(rel['tracks'])} Tracks).")
    for w in tl.warnings:
        mgr.warn(job, w)
    return tl, rel


def _musicbrainz_auto(mgr: "JobManager", job: "Job", s: dict, track_count: int | None) -> dict | None:
    album, artist = job.album.get("album", ""), job.album.get("albumartist", "")
    if not album:
        return None
    meta = s["metadata"]
    mgr.log(job, f"MusicBrainz-Suche: „{artist} – {album}“ …")
    try:
        rel = musicbrainz.best_match(
            album, artist, job.duration, track_count, meta.get("musicbrainz_contact", ""), int(meta.get("musicbrainz_min_score", 90))
        )
    except AppError as exc:
        mgr.warn(job, f"MusicBrainz nicht erreichbar: {exc.message}")
        return None
    if not rel:
        mgr.log(job, "MusicBrainz: kein eindeutiger Treffer (Trackanzahl/Gesamtlänge passen nicht).")
        return None
    job.metadata_match = {"id": rel["id"], "url": rel["url"], "title": rel["title"], "artist": rel["artist"]}
    return rel


def enrich_metadata(mgr: "JobManager", job: "Job", s: dict, rel: dict | None = None) -> None:
    """Ergänzt Jahr, Genre (und ggf. Cover) aus der Musikdatenbank, ohne Benutzerangaben zu überschreiben."""
    if rel is None:
        if not s["metadata"].get("musicbrainz") or job.kind == "download":
            return
        rel = _musicbrainz_auto(mgr, job, s, track_count=len(job.candidates.get("titles") or []) or None)
        if not rel:
            return
    filled = []
    for key, value in (("year", rel.get("year")), ("genre", rel.get("genre"))):
        if value and not job.album.get(key):
            job.album[key] = value
            filled.append(key)
    if filled:
        mgr.log(job, f"MusicBrainz ergänzt: {', '.join(filled)}.")
    if s["metadata"].get("musicbrainz_cover") and rel.get("has_cover"):
        data = musicbrainz.cover(rel["id"], s["metadata"].get("musicbrainz_contact", ""))
        if data:
            out = Path(job.workdir) / "cover.jpg"
            out.write_bytes(make_cover(data, int(s["tags"].get("cover_size", 800)), bool(s["tags"].get("cover_square", True))))
            job.cover_path = str(out)
            job.cover_enabled = True
            mgr.log(job, "Cover aus dem Cover Art Archive übernommen.")


def _set_candidates(job: "Job", s: dict, tl: tracklist.TracklistResult, overwrite_album: bool = False) -> None:
    tracklist.apply_artist_split(tl.tracks, bool(s["tags"].get("split_artist_title", True)), s["tags"].get("cleanup_rules"))
    for k, v in tl.album.items():
        if v and k in ALBUM_KEYS and (overwrite_album or not job.album.get(k)):
            job.album[k] = v
    job.candidates = {
        "starts": [t.start for t in tl.tracks],
        "titles": [t.title for t in tl.tracks],
        "artists": [t.artist for t in tl.tracks],
        "durations": list(tl.durations),
        "source": tl.source,
        "kind": tl.kind,
    }
    job.tracklist_source = tl.source


def run_analysis(
    mgr: "JobManager",
    job: "Job",
    s: dict,
    feats: analysis.Features,
    overrides: dict | None = None,
    expected: int | None = None,
    ignore_tracklist: bool = False,
) -> None:
    det = dict(s["detection"])
    det.update({k: v for k, v in (overrides or {}).items() if v is not None})
    params = analysis.Params.from_settings(det, learned_bias(s))
    an = analysis.Analyzer(feats, params)
    cand = job.candidates or {}
    starts = cand.get("starts") or []
    titles = cand.get("titles") or []
    artists = cand.get("artists") or []
    kind = cand.get("kind", "starts")
    durations = cand.get("durations") or []
    ai_seg = bool(det.get("ai_enabled")) and bool(det.get("ai_segmentation", True))
    if starts and not ignore_tracklist and kind == "titles":
        # Nur Titel ohne Zeiten (z. B. aus der KI-Auswertung): Anzahl ist die Randbedingung
        n = len(titles)
        bounds = an.segment_count(n) if ai_seg else an.auto_segment(n)
        how = "globale Segmentierung" if ai_seg else "Pausen/Übergänge"
        mgr.log(job, f"Trackliste ohne Zeitangaben – {n} Tracks per {how} bestimmt.")
        tracks = [
            {
                "title": titles[i] if i < len(titles) else f"Track {i + 1:02d}",
                "artist": artists[i] if i < len(artists) else None,
                "start": b["t"],
                "conf": b["conf"],
                "reason": b["reason"],
            }
            for i, b in enumerate(bounds)
        ]
        if len(bounds) != n:
            mgr.warn(job, f"Es wurden nur {len(bounds)} statt {n} Tracks gefunden – bitte im Editor prüfen.")
    elif starts and not ignore_tracklist:
        if kind == "durations" and ai_seg and len(durations) == len(starts):
            bounds = an.align_durations(durations, starts[0] if starts else 0.0)
            mgr.log(job, "Track-Längen global auf die Aufnahme ausgerichtet (lokale Segmentierung).")
        else:
            bounds = an.refine(starts, cand.get("source", "text"), kind)
        tracks = []
        for i, b in enumerate(bounds):
            tracks.append(
                {
                    "title": titles[i] if i < len(titles) else f"Track {i + 1:02d}",
                    "artist": artists[i] if i < len(artists) else None,
                    "start": b["t"],
                    "conf": b["conf"],
                    "reason": b["reason"],
                }
            )
    else:
        exp = expected or job.expected_tracks
        if exp and exp > 1 and ai_seg:
            bounds = an.segment_count(exp)
            mgr.log(job, f"Globale Segmentierung mit {exp} erwarteten Tracks.")
        else:
            bounds = an.auto_segment(exp)
        keep_titles = len(titles) == len(bounds)
        tracks = [
            {
                "title": titles[i] if keep_titles else f"Track {i + 1:02d}",
                "artist": artists[i] if keep_titles and i < len(artists) else None,
                "start": b["t"],
                "conf": b["conf"],
                "reason": b["reason"],
            }
            for i, b in enumerate(bounds)
        ]
    job.tracks = tracks
    job.end = round(feats.duration, 3)
    job.silences = analysis.silences_payload(an.silences)
    job.suggested = [t["start"] for t in tracks]
    moved = sum(1 for t in tracks if t["reason"] in ("silence", "transition"))
    mgr.log(
        job,
        f"Analyse: {len(an.silences)} Stille-Bereiche, {len(tracks)} Tracks, {moved} Schnittpunkte an Übergänge angepasst.",
    )


def _decide_review(mgr: "JobManager", job: "Job", s: dict) -> None:
    thr = int(s["detection"].get("confidence_threshold", 80))
    reasons = []
    if job.mode == "step":
        reasons.append("Einzelschritt-Modus")
    if s["general"].get("always_review"):
        reasons.append("„Vor dem Speichern immer prüfen“ ist aktiv")
    if job.tracklist_source in ("none", "") or not (job.candidates or {}).get("starts"):
        reasons.append("keine Trackliste gefunden")
    low = [i + 1 for i, t in enumerate(job.tracks) if t.get("conf", 0) < thr]
    if low:
        reasons.append(f"{len(low)} unsichere(r) Schnittpunkt(e): Track {', '.join(map(str, low[:8]))}{' …' if len(low) > 8 else ''}")
    if len(job.tracks) < 2:
        reasons.append("nur ein Track erkannt")
    job.review_reasons = reasons
    job.needs_review = bool(reasons)


# =============================================================================== Benutzeraktionen
def validate_tracks(job: "Job", tracks: list[dict], end: float | None) -> tuple[list[dict], float]:
    dur = float(job.duration or 0)
    clean = []
    for t in tracks:
        try:
            start = float(t.get("start"))
        except (TypeError, ValueError):
            raise AppError("Ungültige Startzeit in der Trackliste.")
        if start < 0 or (dur and start >= dur):
            raise AppError(f"Die Startzeit {tracklist.format_ts(start)} liegt außerhalb der Aufnahme.")
        clean.append(
            {
                "title": str(t.get("title") or "").strip(),
                "artist": (str(t.get("artist")).strip() or None) if t.get("artist") else None,
                "start": round(start, 3),
                "conf": int(t.get("conf", 100)),
                "reason": t.get("reason") or "manual",
            }
        )
    if not clean:
        raise AppError("Es muss mindestens ein Track vorhanden sein.")
    clean.sort(key=lambda t: t["start"])
    for a, b in zip(clean, clean[1:]):
        if b["start"] - a["start"] < 0.5:
            raise AppError("Zwei Schnittpunkte liegen zu dicht beieinander (mindestens 0,5 s Abstand).")
    end_v = float(end) if end is not None else dur
    if dur:
        end_v = min(end_v, dur)
    if end_v - clean[-1]["start"] < 0.5:
        raise AppError("Das Ende liegt vor dem Start des letzten Tracks.")
    for i, t in enumerate(clean, 1):
        if not t["title"]:
            t["title"] = f"Track {i:02d}"
    return clean, round(end_v, 3)


def update_from_editor(job: "Job", payload: dict) -> None:
    if "tracks" in payload:
        job.tracks, job.end = validate_tracks(job, payload["tracks"], payload.get("end", job.end))
    if "album" in payload and isinstance(payload["album"], dict):
        for k in ALBUM_KEYS:
            if k in payload["album"]:
                job.album[k] = str(payload["album"][k] or "").strip()
    if "cover_enabled" in payload:
        job.cover_enabled = bool(payload["cover_enabled"])


def confirm(mgr: "JobManager", job: "Job", payload: dict) -> None:
    if job.status not in ("review", "done", "error", "cancelled"):
        raise AppError("Der Auftrag kann in diesem Zustand nicht bestätigt werden.")
    if not (job.source_path and Path(job.source_path).exists()):
        raise AppError("Die Originaldatei ist nicht mehr vorhanden – bitte den Auftrag neu starten.")
    update_from_editor(job, payload)
    s = mgr.settings.get()
    record_corrections(job, [t["start"] for t in job.tracks], float(s["detection"].get("search_window", 10)))
    mgr.log(job, f"Schnittpunkte bestätigt ({len(job.tracks)} Tracks).")
    job.needs_review = False
    mgr.enqueue(job, "finish")


def apply_tracklist_text(mgr: "JobManager", job: "Job", text: str) -> None:
    s = mgr.settings.get()
    tl = tracklist.parse_text(text, job.duration, source="text")
    if not tl.found:
        raise AppError("In dem Text wurde keine Trackliste mit Zeitangaben erkannt.")
    for w in tl.warnings:
        mgr.warn(job, w)
    job.tracklist_text = text
    _set_candidates(job, s, tl)
    feats = _features(mgr, job, progress=False)
    run_analysis(mgr, job, s, feats)
    _decide_review(mgr, job, s)


def ai_tracklist(mgr: "JobManager", job: "Job") -> None:
    """Editor-Aktion: Trackliste per KI aus Beschreibung (und Kommentaren) ermitteln."""
    s = mgr.settings.get()
    allowed, reason = ai.cloud_allowed(s)
    if not allowed:
        raise AppError(reason)
    if not (job.info.get("description") or job.url):
        raise AppError("Für diesen Auftrag gibt es keine Beschreibung, die ausgewertet werden könnte.")
    res = ai.tracklist_from_metadata(job.info, job.duration, s, _comments_fetcher(mgr, job, s), log=lambda m: mgr.log(job, m))
    if not res.found:
        raise AppError("Die KI hat in Beschreibung und Kommentaren keine Trackliste gefunden.")
    for w in res.warnings:
        mgr.warn(job, w)
    _set_candidates(job, s, res)
    feats = _features(mgr, job, progress=False)
    run_analysis(mgr, job, s, feats)
    _decide_review(mgr, job, s)


def apply_musicbrainz(mgr: "JobManager", job: "Job", payload: dict) -> None:
    """Editor-Aktion: gewählte MusicBrainz-Veröffentlichung übernehmen."""
    s = mgr.settings.get()
    contact = s["metadata"].get("musicbrainz_contact", "")
    rel = musicbrainz.release(payload.get("id") or "", contact)
    use_lengths = bool(payload.get("use_lengths"))
    use_titles = bool(payload.get("use_titles", True))
    use_meta = bool(payload.get("use_meta", True))
    if use_lengths:
        if any(t["length"] is None for t in rel["tracks"]):
            raise AppError("Für diese Veröffentlichung sind nicht alle Track-Längen bekannt.")
        _set_candidates(job, s, musicbrainz.to_tracklist(rel), overwrite_album=use_meta)
        feats = _features(mgr, job, progress=False)
        run_analysis(mgr, job, s, feats)
        _decide_review(mgr, job, s)
    elif use_titles:
        if len(rel["tracks"]) != len(job.tracks):
            raise AppError(
                f"Die Anzahl der Tracks passt nicht ({len(rel['tracks'])} bei MusicBrainz, {len(job.tracks)} im Editor). "
                "Mit „Längen als Schnittpunkte verwenden“ werden die Tracks neu aufgeteilt."
            )
        for t, m in zip(job.tracks, rel["tracks"]):
            t["title"] = m["title"]
            t["artist"] = m["artist"] or None
    if use_meta:
        for key, value in (("album", rel["title"]), ("albumartist", rel["artist"]), ("year", rel["year"]), ("genre", rel["genre"])):
            if value:
                job.album[key] = value
    if payload.get("use_cover") and rel.get("has_cover"):
        enrich_metadata(mgr, job, dict(s, metadata=dict(s["metadata"], musicbrainz_cover=True)), rel)
    job.metadata_match = {"id": rel["id"], "url": rel["url"], "title": rel["title"], "artist": rel["artist"]}
    mgr.log(job, f"MusicBrainz übernommen: {rel['artist']} – {rel['title']} ({'Längen, ' if use_lengths else ''}{'Titel, ' if use_titles else ''}{'Albumdaten' if use_meta else ''}).")
    mgr.save(job)


def reanalyze(mgr: "JobManager", job: "Job", payload: dict) -> None:
    s = mgr.settings.get()
    feats = _features(mgr, job, progress=False)
    overrides = {
        "silence_threshold_db": payload.get("silence_threshold_db"),
        "silence_min_duration": payload.get("silence_min_duration"),
        "search_window": payload.get("search_window"),
        "ai_segmentation": payload.get("ai_segmentation"),
    }
    expected = payload.get("expected_tracks")
    expected = int(expected) if expected else None
    run_analysis(mgr, job, s, feats, overrides, expected, bool(payload.get("ignore_tracklist")))
    _decide_review(mgr, job, s)
    mgr.save(job)


def undo_outputs(mgr: "JobManager", job: "Job") -> int:
    """Löscht die erzeugten Dateien wieder und öffnet den Auftrag erneut zur Prüfung."""
    if job.status != "done":
        raise AppError("Nur abgeschlossene Aufträge können rückgängig gemacht werden.")
    if not (job.source_path and Path(job.source_path).exists()):
        raise AppError("Die Originaldatei ist nicht mehr vorhanden – Rückgängig ist nicht möglich.")
    removed = 0
    for o in list(job.outputs) + list(job.extra_outputs):
        p = Path(o["path"])
        if p.is_file():
            p.unlink()
            removed += 1
            _remove_empty_parents(p.parent, Path(mgr.settings.get()["storage"]["target_dir"]))
    job.outputs, job.extra_outputs = [], []
    job.status = "review"
    job.phase = "finish"
    job.step = "review"
    job.progress = 0.65
    job.message = "Dateien entfernt – Schnittpunkte können neu gesetzt werden"
    mgr.log(job, f"Rückgängig: {removed} Datei(en) gelöscht.")
    mgr.save(job)
    return removed


def _remove_empty_parents(folder: Path, stop: Path) -> None:
    try:
        stop = stop.resolve()
        folder = folder.resolve()
        while folder != stop and stop in folder.parents and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent
    except OSError:
        pass


# =============================================================================== Phase 2
def finish(mgr: "JobManager", job: "Job") -> None:
    s = mgr.settings.get()
    cancel = mgr.cancel_event(job.id)
    audio = s["audio"]
    if not (job.source_path and Path(job.source_path).exists()):
        raise AppError("Die Originaldatei ist nicht mehr vorhanden.")
    target_dir = Path(s["storage"]["target_dir"])
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AppError(f"Der Zielordner „{target_dir}“ kann nicht angelegt werden.", str(exc)) from exc
    plan = plan_outputs(job, s)
    if not plan:
        raise AppError("Es gibt keine Tracks zum Speichern.")

    # ---------------------------------------------------------------- Schneiden
    mgr.step(job, "cut", f"{len(plan)} Track(s) werden geschnitten …")
    out_dir = Path(job.workdir) / "out"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)
    analyzer = None
    if audio.get("trim_silence") and job.kind != "download":
        feats = _features(mgr, job, progress=False)
        analyzer = analysis.Analyzer(feats, analysis.Params.from_settings(s["detection"]))
    ext = cutter.extension(audio)
    copied_any = False
    for i, item in enumerate(plan):
        start, end = item["start"], item["end"]
        if analyzer is not None:
            start, end = analyzer.trim_bounds(start, end, float(audio.get("trim_threshold_db", -50)))
        tmp = out_dir / f"{item['index']:03d}{ext}"
        whole = job.kind == "download"
        copied_any |= cutter.cut(
            job.source_path, tmp, 0 if whole else start, None if whole else end, audio, job.source_codec, cancel
        )
        item["tmp"] = tmp
        item["duration"] = end - start
        mgr.progress(job, (i + 1) / len(plan), f"Geschnitten: {i + 1}/{len(plan)}")
    if copied_any:
        mgr.log(job, "Ohne Neukodierung geschnitten (gleiches Format wie die Quelle) – Fades entfallen dabei.")

    # ---------------------------------------------------------------- Taggen
    mgr.step(job, "tag", "Tags werden geschrieben …")
    cover = None
    if s["tags"]["fields"].get("cover") and job.cover_enabled and job.cover_path and Path(job.cover_path).exists():
        cover = Path(job.cover_path).read_bytes()
    album_rg = None
    if audio.get("replaygain"):
        album_rg = cutter.replaygain(job.source_path, cancel)
    for i, item in enumerate(plan):
        rg = None
        if audio.get("replaygain"):
            tr = cutter.replaygain(item["tmp"], cancel)
            if tr:
                rg = {"REPLAYGAIN_TRACK_GAIN": f"{tr[0]:+.2f} dB", "REPLAYGAIN_TRACK_PEAK": f"{tr[1]:.6f}"}
                if album_rg and job.kind != "download":
                    rg["REPLAYGAIN_ALBUM_GAIN"] = f"{album_rg[0]:+.2f} dB"
                    rg["REPLAYGAIN_ALBUM_PEAK"] = f"{album_rg[1]:.6f}"
        tagger.write_tags(
            item["tmp"],
            item["tags"],
            cover=cover,
            id3_version=s["tags"].get("id3_version", "2.3"),
            encoding=s["tags"].get("encoding", "utf16"),
            replaygain=rg,
            clear=True,
        )
        mgr.progress(job, (i + 1) / len(plan))

    # ---------------------------------------------------------------- Speichern
    mgr.step(job, "save", "Dateien werden gespeichert …")
    mode = s["storage"].get("on_conflict", "rename")
    reserved: set[str] = set()
    outputs = []
    for item in plan:
        dst = storage.resolve_conflict(item["path"], mode, reserved)
        if dst is None:
            mgr.warn(job, f"Übersprungen (existiert bereits): {item['path'].name}")
            continue
        try:
            storage.move_file(item["tmp"], dst, overwrite=(mode == "overwrite"))
        except OSError as exc:
            if "No space" in str(exc) or getattr(exc, "errno", None) == 28:
                raise AppError("Der Datenträger ist voll.", str(exc)) from exc
            raise AppError(f"„{dst.name}“ konnte nicht gespeichert werden.", str(exc)) from exc
        reserved.add(str(dst).lower())
        outputs.append(
            {
                "path": str(dst),
                "title": item["ctx"]["title"],
                "artist": item["ctx"]["artist"],
                "duration": item["duration"],
                "index": item["index"],
            }
        )
        mgr.log(job, f"Gespeichert: {dst}")
    job.outputs = outputs
    job.extra_outputs = []
    if outputs:
        folder = Path(outputs[0]["path"]).parent
        if s["storage"].get("write_m3u") and len(outputs) > 1:
            name = storage.sanitize_component(job.album.get("album") or job.title or "Playlist") or "Playlist"
            m3u = storage.write_m3u(folder / f"{name}.m3u8", outputs)
            job.extra_outputs.append({"path": str(m3u), "title": "Playlist"})
        if s["storage"].get("write_cue") and job.kind != "download":
            name = storage.sanitize_component(job.album.get("album") or job.title or "Album") or "Album"
            tracks = [dict(t, start=float(t["start"])) for t in sorted(job.tracks, key=lambda t: t["start"])]
            cue = folder / f"{name}.cue"
            cue.write_text(storage.cue_text(job.album, tracks, Path(job.source_path).name), encoding="utf-8")
            job.extra_outputs.append({"path": str(cue), "title": "Cue-Sheet"})
    if job.url:
        mgr.history.add(job.url, job.title, str(Path(outputs[0]["path"]).parent) if outputs else "", len(outputs), job.id)
    with mgr._lock:
        job.status = "done"
        job.step = "done"
        job.progress = 1.0
        job.message = f"{len(outputs)} Datei(en) gespeichert"
        job.phase = "finish"
    mgr.log(job, job.message)
    shutil.rmtree(out_dir, ignore_errors=True)
    if int(s["storage"].get("keep_original_days", 7)) <= 0 and job.kind != "split":
        Path(job.source_path).unlink(missing_ok=True)
        (Path(job.workdir) / "features.npz").unlink(missing_ok=True)
    mgr.save(job)
