"""M6 – Tags lesen und schreiben (ID3v2.3/2.4, MP4, Vorbis-Kommentare) mit Feldvorlagen."""
from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import (
    APIC, COMM, ID3, TALB, TBPM, TCOM, TCON, TDRC, TIT2, TPE1, TPE2, TPOS, TRCK, TXXX, WOAS,
    Encoding, ID3NoHeaderError,
)
from mutagen.mp4 import MP4, MP4Cover, MP4FreeForm

from .errors import AppError
from .templates import render

FIELD_KEYS = ["title", "artist", "album", "albumartist", "track", "year", "genre", "comment", "url", "composer", "disc", "bpm"]
FIELD_LABELS = {
    "title": "Titel", "artist": "Interpret", "album": "Album", "albumartist": "Albuminterpret",
    "track": "Tracknummer", "year": "Jahr", "genre": "Genre", "comment": "Kommentar", "url": "Quell-URL",
    "composer": "Komponist", "disc": "Disc-Nummer", "bpm": "BPM", "cover": "Cover",
}
AUDIO_EXTS = {".mp3", ".m4a", ".mp4", ".opus", ".ogg", ".flac"}
KEEP = object()  # Cover unverändert lassen

_ID3_TEXT = {
    "title": TIT2, "artist": TPE1, "album": TALB, "albumartist": TPE2, "track": TRCK,
    "year": TDRC, "genre": TCON, "composer": TCOM, "disc": TPOS, "bpm": TBPM,
}
_MP4_TEXT = {
    "title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "albumartist": "aART",
    "year": "\xa9day", "genre": "\xa9gen", "comment": "\xa9cmt", "composer": "\xa9wrt",
}
_MP4_URL = "----:com.apple.iTunes:WWWAUDIOSOURCE"
_VORBIS = {
    "title": "TITLE", "artist": "ARTIST", "album": "ALBUM", "albumartist": "ALBUMARTIST",
    "year": "DATE", "genre": "GENRE", "comment": "COMMENT", "composer": "COMPOSER", "bpm": "BPM",
    "url": "WWWAUDIOSOURCE",
}


def compute_tags(tag_settings: dict, ctx: dict[str, Any]) -> dict[str, str]:
    """Erzeugt die Tag-Werte aus den Feldvorlagen der Einstellungen."""
    fields = tag_settings.get("fields", {})
    templates = tag_settings.get("templates", {})
    out: dict[str, str] = {}
    for key in FIELD_KEYS:
        if not fields.get(key):
            continue
        value = render(templates.get(key, ""), ctx, require_value=True).strip()
        if key == "track":
            value = value.strip("/ ")
        if value:
            out[key] = value
    return out


def _split_num(value: str | None) -> tuple[int | None, int | None]:
    if not value:
        return None, None
    parts = str(value).split("/")
    try:
        n = int(parts[0]) if parts[0].strip() else None
    except ValueError:
        n = None
    try:
        total = int(parts[1]) if len(parts) > 1 and parts[1].strip() else None
    except ValueError:
        total = None
    return n, total


def _picture(cover: bytes) -> Picture:
    pic = Picture()
    pic.type = 3
    pic.mime = "image/jpeg" if cover[:3] == b"\xff\xd8\xff" else "image/png"
    pic.desc = "Cover"
    pic.data = cover
    return pic


def write_tags(
    path: str | Path,
    tags: dict[str, str],
    cover: Any = KEEP,
    id3_version: str = "2.3",
    encoding: str = "utf16",
    replaygain: dict[str, str] | None = None,
    clear: bool = False,
) -> None:
    """Schreibt *tags* (leere Werte löschen das Feld). cover: bytes, None (entfernen) oder KEEP."""
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".mp3":
            _write_id3(p, tags, cover, id3_version, encoding, replaygain, clear)
        elif ext in (".m4a", ".mp4"):
            _write_mp4(p, tags, cover, replaygain, clear)
        elif ext in (".opus", ".ogg", ".flac"):
            _write_vorbis(p, tags, cover, replaygain, clear)
        else:
            raise AppError(f"Tags für „{ext}“-Dateien werden nicht unterstützt.")
    except AppError:
        raise
    except PermissionError as exc:
        raise AppError(f"Keine Schreibrechte für „{p.name}“ (Datei evtl. in einem anderen Programm geöffnet).") from exc
    except Exception as exc:
        raise AppError(f"Tags konnten nicht in „{p.name}“ geschrieben werden.", str(exc)) from exc


def _write_id3(p, tags, cover, version, encoding, replaygain, clear) -> None:
    try:
        id3 = ID3(p)
    except ID3NoHeaderError:
        id3 = ID3()
    if clear:
        id3.clear()
    v4 = version == "2.4"
    enc = Encoding.UTF8 if (v4 and encoding == "utf8") else Encoding.UTF16
    for key, cls in _ID3_TEXT.items():
        if key in tags:
            id3.delall(cls.__name__)
            if tags[key]:
                id3.add(cls(encoding=enc, text=[tags[key]]))
    if "comment" in tags:
        id3.delall("COMM")
        if tags["comment"]:
            id3.add(COMM(encoding=enc, lang="eng", desc="", text=[tags["comment"]]))
    if "url" in tags:
        id3.delall("WOAS")
        if tags["url"]:
            id3.add(WOAS(url=tags["url"]))
    if replaygain:
        for k, v in replaygain.items():
            id3.delall(f"TXXX:{k}")
            id3.add(TXXX(encoding=enc, desc=k, text=[v]))
    if cover is not KEEP:
        id3.delall("APIC")
        if cover:
            mime = "image/jpeg" if cover[:3] == b"\xff\xd8\xff" else "image/png"
            id3.add(APIC(encoding=Encoding.LATIN1, mime=mime, type=3, desc="Cover", data=cover))
    if v4:
        id3.update_to_v24()
        id3.save(p, v2_version=4)
    else:
        id3.update_to_v23()
        id3.save(p, v2_version=3)


def _write_mp4(p, tags, cover, replaygain, clear) -> None:
    m = MP4(p)
    if m.tags is None:
        m.add_tags()
    t = m.tags
    if clear:
        t.clear()
    for key, atom in _MP4_TEXT.items():
        if key in tags:
            t.pop(atom, None)
            if tags[key]:
                t[atom] = [tags[key]]
    if "track" in tags:
        t.pop("trkn", None)
        n, total = _split_num(tags["track"])
        if n:
            t["trkn"] = [(n, total or 0)]
    if "disc" in tags:
        t.pop("disk", None)
        n, total = _split_num(tags["disc"])
        if n:
            t["disk"] = [(n, total or 0)]
    if "bpm" in tags:
        t.pop("tmpo", None)
        try:
            if tags["bpm"]:
                t["tmpo"] = [int(float(tags["bpm"]))]
        except ValueError:
            pass
    if "url" in tags:
        t.pop(_MP4_URL, None)
        if tags["url"]:
            t[_MP4_URL] = [MP4FreeForm(tags["url"].encode("utf-8"))]
    if replaygain:
        for k, v in replaygain.items():
            t[f"----:com.apple.iTunes:{k.lower()}"] = [MP4FreeForm(v.encode("utf-8"))]
    if cover is not KEEP:
        t.pop("covr", None)
        if cover:
            fmt = MP4Cover.FORMAT_JPEG if cover[:3] == b"\xff\xd8\xff" else MP4Cover.FORMAT_PNG
            t["covr"] = [MP4Cover(cover, imageformat=fmt)]
    m.save()


def _write_vorbis(p, tags, cover, replaygain, clear) -> None:
    f = mutagen.File(p)
    if f is None:
        raise AppError(f"„{p.name}“ ist keine unterstützte Audiodatei.")
    if f.tags is None:
        f.add_tags()
    if clear:
        f.tags.clear()
        if isinstance(f, FLAC):
            f.clear_pictures()

    def setv(key: str, value: str | None) -> None:
        if key in f.tags:
            del f.tags[key]
        if value:
            f.tags[key] = [value]

    for key, name in _VORBIS.items():
        if key in tags:
            setv(name, tags[key])
    if "track" in tags:
        n, total = _split_num(tags["track"])
        setv("TRACKNUMBER", str(n) if n else None)
        setv("TRACKTOTAL", str(total) if total else None)
    if "disc" in tags:
        n, total = _split_num(tags["disc"])
        setv("DISCNUMBER", str(n) if n else None)
        setv("DISCTOTAL", str(total) if total else None)
    if replaygain:
        for k, v in replaygain.items():
            setv(k, v)
    if cover is not KEEP:
        if isinstance(f, FLAC):
            f.clear_pictures()
            if cover:
                f.add_picture(_picture(cover))
        else:
            setv("METADATA_BLOCK_PICTURE", None)
            if cover:
                setv("METADATA_BLOCK_PICTURE", base64.b64encode(_picture(cover).write()).decode("ascii"))
    f.save()


# ------------------------------------------------------------------------------ Lesen
def _first(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value)


def read_tags(path: str | Path) -> dict[str, Any]:
    """Liest die Standardfelder in ein einheitliches Format."""
    p = Path(path)
    out: dict[str, Any] = {k: "" for k in FIELD_KEYS}
    has_cover = False
    duration = None
    ext = p.suffix.lower()
    f = mutagen.File(p)
    if f is None:
        raise AppError(f"„{p.name}“ ist keine unterstützte Audiodatei.")
    if f.info is not None:
        duration = getattr(f.info, "length", None)
    if ext == ".mp3":
        try:
            id3 = ID3(p)
        except ID3NoHeaderError:
            id3 = ID3()
        for key, cls in _ID3_TEXT.items():
            frames = id3.getall(cls.__name__)
            if not frames and key == "year":
                frames = id3.getall("TYER")
            if frames:
                out[key] = _first(frames[0].text)
        comms = [c for c in id3.getall("COMM") if not c.desc]
        if comms:
            out["comment"] = _first(comms[0].text)
        woas = id3.getall("WOAS")
        if woas:
            out["url"] = woas[0].url
        has_cover = bool(id3.getall("APIC"))
    elif ext in (".m4a", ".mp4"):
        t = f.tags or {}
        for key, atom in _MP4_TEXT.items():
            out[key] = _first(t.get(atom))
        if t.get("trkn"):
            n, total = t["trkn"][0]
            out["track"] = f"{n}/{total}" if total else str(n)
        if t.get("disk"):
            n, total = t["disk"][0]
            out["disc"] = f"{n}/{total}" if total else str(n)
        if t.get("tmpo"):
            out["bpm"] = str(t["tmpo"][0])
        if t.get(_MP4_URL):
            out["url"] = bytes(t[_MP4_URL][0]).decode("utf-8", "replace")
        has_cover = bool(t.get("covr"))
    else:
        t = f.tags or {}

        def g(name: str) -> str:
            return _first(t.get(name)) if name in t else ""

        for key, name in _VORBIS.items():
            out[key] = g(name)
        n, total = g("TRACKNUMBER"), g("TRACKTOTAL") or g("TOTALTRACKS")
        out["track"] = f"{n}/{total}" if n and total and "/" not in n else n
        d, dt = g("DISCNUMBER"), g("DISCTOTAL")
        out["disc"] = f"{d}/{dt}" if d and dt and "/" not in d else d
        has_cover = bool(getattr(f, "pictures", None)) or "METADATA_BLOCK_PICTURE" in t
    return {"tags": out, "has_cover": has_cover, "duration": duration}


def read_cover(path: str | Path) -> bytes | None:
    p = Path(path)
    ext = p.suffix.lower()
    try:
        if ext == ".mp3":
            apics = ID3(p).getall("APIC")
            return apics[0].data if apics else None
        if ext in (".m4a", ".mp4"):
            covr = (MP4(p).tags or {}).get("covr")
            return bytes(covr[0]) if covr else None
        f = mutagen.File(p)
        if isinstance(f, FLAC):
            return f.pictures[0].data if f.pictures else None
        if f is not None and f.tags and "METADATA_BLOCK_PICTURE" in f.tags:
            return Picture(base64.b64decode(f.tags["METADATA_BLOCK_PICTURE"][0])).data
    except Exception:
        return None
    return None
