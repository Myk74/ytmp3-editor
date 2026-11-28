"""M5 – Speichern: Benennungsschema, gültige Dateinamen, Konflikte, M3U und Cue-Sheet."""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

from .templates import render

_REPLACE = {":": " -", "/": "-", "\\": "-", "|": "-", '"': "'", "?": "", "*": "", "<": "", ">": ""}
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
_EDGE = re.compile(r"^[\s\-–—_.,]+|[\s\-–—_,]+$")


def sanitize_value(text: str) -> str:
    """Ersetzt Zeichen, die in Windows-Dateinamen ungültig sind."""
    out = _CONTROL.sub("", str(text))
    for bad, good in _REPLACE.items():
        out = out.replace(bad, good)
    return re.sub(r"\s{2,}", " ", out).strip()


def sanitize_component(name: str, max_len: int = 150) -> str:
    out = sanitize_value(name)
    out = _EDGE.sub("", out).strip().rstrip(". ")
    if len(out) > max_len:
        out = out[:max_len].rstrip(". ")
    if out.split(".")[0].upper() in _RESERVED:
        out = out + "_"
    return out


def build_path(
    target_dir: str | Path,
    scheme: str,
    ctx: dict[str, Any],
    ext: str,
    max_path: int = 240,
) -> Path:
    """Wendet das Benennungsschema an. Leere Ordnerebenen entfallen."""
    scheme = (scheme or "{Nr:02} - {Titel}").replace("\\", "/").strip("/")
    parts = scheme.split("/")
    rendered: list[str] = []
    for i, part in enumerate(parts):
        val = sanitize_component(render(part, ctx, transform=sanitize_value))
        if not val:
            if i == len(parts) - 1:
                val = sanitize_component(f"Track {int(ctx.get('track') or 0):02d}")
            else:
                continue
        rendered.append(val)
    base = Path(target_dir)
    path = base.joinpath(*rendered).with_name(rendered[-1] + ext) if rendered else base / f"Track{ext}"

    # Zu lange Pfade kürzen: zuerst den längsten Bestandteil
    budget = max(80, int(max_path))
    while len(str(path)) > budget:
        comps = list(path.relative_to(base).parts)
        comps[-1] = comps[-1][: -len(ext)] if comps[-1].endswith(ext) else comps[-1]
        idx = max(range(len(comps)), key=lambda k: len(comps[k]))
        if len(comps[idx]) <= 8:
            break
        comps[idx] = comps[idx][: max(8, int(len(comps[idx]) * 0.85))].rstrip(". -")
        path = base.joinpath(*comps[:-1], comps[-1] + ext)
    return path


def resolve_conflict(path: Path, mode: str, reserved: set[str] | None = None) -> Path | None:
    """overwrite → gleicher Pfad, skip → None, rename → „Name (2).mp3“."""
    reserved = reserved if reserved is not None else set()
    taken = path.exists() or str(path).lower() in reserved
    if not taken:
        return path
    if mode == "overwrite" and str(path).lower() not in reserved:
        return path
    if mode == "skip" and path.exists():
        return None
    i = 2
    while True:
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists() and str(cand).lower() not in reserved:
            return cand
        i += 1


def move_file(src: Path, dst: Path, overwrite: bool = False) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and overwrite:
        dst.unlink()
    shutil.move(str(src), str(dst))
    return dst


def write_m3u(path: Path, entries: list[dict]) -> Path:
    """entries: {path, duration, artist, title} – Pfade relativ zur Playlist."""
    lines = ["#EXTM3U", "#EXTENC: UTF-8"]
    for e in entries:
        lines.append(f"#EXTINF:{int(round(e.get('duration') or 0))},{e.get('artist', '')} - {e.get('title', '')}")
        try:
            rel = Path(e["path"]).relative_to(path.parent)
        except ValueError:
            rel = Path(e["path"])
        lines.append(str(rel))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _cue_time(seconds: float) -> str:
    frames = int(round(seconds * 75))
    m, rem = divmod(frames, 75 * 60)
    s, f = divmod(rem, 75)
    return f"{m:02d}:{s:02d}:{f:02d}"


def _q(text: str | None) -> str:
    return (text or "").replace('"', "'")


def cue_text(album: dict, tracks: list[dict], audio_file: str) -> str:
    lines = []
    if album.get("genre"):
        lines.append(f'REM GENRE "{_q(album["genre"])}"')
    if album.get("year"):
        lines.append(f"REM DATE {album['year']}")
    lines.append(f'PERFORMER "{_q(album.get("albumartist"))}"')
    lines.append(f'TITLE "{_q(album.get("album"))}"')
    ftype = "MP3" if audio_file.lower().endswith(".mp3") else "WAVE"
    lines.append(f'FILE "{_q(audio_file)}" {ftype}')
    for i, t in enumerate(tracks, 1):
        lines.append(f"  TRACK {i:02d} AUDIO")
        lines.append(f'    TITLE "{_q(t.get("title"))}"')
        lines.append(f'    PERFORMER "{_q(t.get("artist") or album.get("albumartist"))}"')
        lines.append(f"    INDEX 01 {_cue_time(float(t.get('start') or 0))}")
    return "\n".join(lines) + "\n"
