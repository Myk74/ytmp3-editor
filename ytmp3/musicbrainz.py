"""Stufe 3 – Abgleich mit der Musikdatenbank MusicBrainz (Titel, Längen, Jahr, Genre, Cover).

Nutzt die öffentliche JSON-Schnittstelle (ws/2) mit höchstens einer Anfrage pro Sekunde, wie von
MusicBrainz verlangt. Cover kommen aus dem Cover Art Archive.
"""
from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from . import __version__
from .errors import AppError
from .tracklist import Track, TracklistResult

API = "https://musicbrainz.org/ws/2"
CAA = "https://coverartarchive.org"
_lock = threading.Lock()
_last = 0.0


def _user_agent(contact: str = "") -> str:
    contact = re.sub(r"[^\w@.:/+\- ]", "", contact or "").strip()
    return f"YTMP3Editor/{__version__} ( {contact or 'lokale Desktop-Anwendung'} )"


def _get(url: str, contact: str = "", binary: bool = False, timeout: float = 20.0) -> Any:
    global _last
    with _lock:
        wait = 1.1 - (time.monotonic() - _last)
        if wait > 0:
            time.sleep(wait)
        _last = time.monotonic()
    req = urllib.request.Request(url, headers={"User-Agent": _user_agent(contact), "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        if exc.code in (429, 503):
            raise AppError("MusicBrainz ist gerade ausgelastet – bitte gleich noch einmal versuchen.", str(exc)) from exc
        raise AppError(f"MusicBrainz meldet einen Fehler ({exc.code}).", str(exc)) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AppError("MusicBrainz ist nicht erreichbar – Internetverbindung prüfen.", str(exc)) from exc
    return data if binary else json.loads(data.decode("utf-8"))


def _credit(ac: list[dict] | None) -> str:
    return "".join((c.get("name") or c.get("artist", {}).get("name", "")) + (c.get("joinphrase") or "") for c in ac or []).strip()


def _lucene(text: str) -> str:
    return re.sub(r'([+\-&|!(){}\[\]^"~*?:\\/])', r"\\\1", text or "").strip()


def search(album: str, artist: str = "", limit: int = 10, contact: str = "") -> list[dict[str, Any]]:
    """Sucht Veröffentlichungen nach Album- und Künstlername."""
    if not (album or "").strip():
        raise AppError("Für die Suche wird mindestens ein Albumname benötigt.")
    q = f'release:"{_lucene(album)}"'
    if artist.strip():
        q += f' AND artist:"{_lucene(artist)}"'
    url = f"{API}/release/?{urllib.parse.urlencode({'query': q, 'fmt': 'json', 'limit': limit})}"
    data = _get(url, contact) or {}
    out = []
    for r in data.get("releases", []):
        media = r.get("media") or []
        out.append(
            {
                "id": r["id"],
                "score": int(r.get("score") or 0),
                "title": r.get("title", ""),
                "artist": _credit(r.get("artist-credit")),
                "date": r.get("date", ""),
                "year": (r.get("date") or "")[:4],
                "country": r.get("country", ""),
                "status": r.get("status", ""),
                "track_count": r.get("track-count") or sum(m.get("track-count", 0) for m in media),
                "format": ", ".join(sorted({m.get("format") or "?" for m in media})) if media else "",
                "type": (r.get("release-group") or {}).get("primary-type", ""),
            }
        )
    return out


def release(mbid: str, contact: str = "") -> dict[str, Any]:
    """Details einer Veröffentlichung inkl. Tracks mit Längen."""
    if not re.fullmatch(r"[0-9a-f-]{36}", mbid or ""):
        raise AppError("Ungültige MusicBrainz-ID.")
    url = f"{API}/release/{mbid}?{urllib.parse.urlencode({'inc': 'recordings artist-credits genres release-groups', 'fmt': 'json'})}"
    r = _get(url, contact)
    if not r:
        raise AppError("Diese Veröffentlichung wurde bei MusicBrainz nicht gefunden.")
    album_artist = _credit(r.get("artist-credit"))
    tracks = []
    for medium in r.get("media") or []:
        for t in medium.get("tracks") or []:
            length = t.get("length") or (t.get("recording") or {}).get("length")
            artist = _credit(t.get("artist-credit")) or album_artist
            tracks.append(
                {
                    "disc": medium.get("position", 1),
                    "number": t.get("number") or str(t.get("position", "")),
                    "title": t.get("title", ""),
                    "artist": artist if artist != album_artist else "",
                    "length": (length or 0) / 1000.0 if length else None,
                }
            )
    genres = sorted(r.get("genres") or [], key=lambda g: -(g.get("count") or 0))
    if not genres:
        genres = sorted((r.get("release-group") or {}).get("genres") or [], key=lambda g: -(g.get("count") or 0))
    first = (r.get("release-group") or {}).get("first-release-date") or r.get("date") or ""
    discs = len(r.get("media") or [])
    return {
        "id": r["id"],
        "title": r.get("title", ""),
        "artist": album_artist,
        "year": first[:4],
        "genre": genres[0]["name"].title() if genres else "",
        "tracks": tracks,
        "discs": discs,
        "total": sum(t["length"] or 0 for t in tracks),
        "has_cover": bool((r.get("cover-art-archive") or {}).get("front")),
        "url": f"https://musicbrainz.org/release/{r['id']}",
    }


def cover(mbid: str, contact: str = "") -> bytes | None:
    if not re.fullmatch(r"[0-9a-f-]{36}", mbid or ""):
        return None
    try:
        return _get(f"{CAA}/release/{mbid}/front-1200", contact, binary=True, timeout=40)
    except AppError:
        return None


def best_match(
    album: str,
    artist: str,
    duration: float | None,
    track_count: int | None = None,
    contact: str = "",
    min_score: int = 90,
) -> dict[str, Any] | None:
    """Wählt automatisch eine Veröffentlichung, wenn Suchtreffer, Trackanzahl und Gesamtlänge passen."""
    try:
        hits = search(album, artist, limit=8, contact=contact)
    except AppError:
        return None
    for h in hits:
        if h["score"] < min_score:
            break
        if track_count and h["track_count"] != track_count:
            continue
        try:
            rel = release(h["id"], contact)
        except AppError:
            continue
        if not rel["tracks"] or any(t["length"] is None for t in rel["tracks"]):
            continue
        if duration and rel["total"] and abs(rel["total"] - duration) > max(30.0, 0.05 * duration):
            continue
        return rel
    return None


def to_tracklist(rel: dict[str, Any]) -> TracklistResult:
    """Tracks mit Längen → Trackliste vom Typ „Dauern“ (Schnittpunkte richtet die Analyse aus)."""
    res = TracklistResult(source="musicbrainz", kind="durations")
    acc = 0.0
    for t in rel["tracks"]:
        res.tracks.append(Track(title=t["title"], start=acc, artist=t["artist"] or None))
        res.durations.append(float(t["length"] or 0))
        acc += t["length"] or 0
    res.album = {k: v for k, v in (("album", rel["title"]), ("albumartist", rel["artist"]), ("year", rel["year"]), ("genre", rel["genre"])) if v}
    return res
