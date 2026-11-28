"""Platzhalter-Vorlagen wie {Künstler}/{Album} ({Jahr})/{Nr:02} - {Titel}.

Syntax:
  {Name}            Wert des Feldes
  {Name:02}         Python-Formatangabe (Zahlen mit führenden Nullen, Kürzen mit .20 …)
  {A|B}             erster nicht-leerer Wert von A, sonst B
  {A|"Unbekannt"}   fester Text als Rückfallwert
"""
from __future__ import annotations

import re
from typing import Any, Callable

ALIASES: dict[str, str] = {
    "künstler": "artist", "kuenstler": "artist", "interpret": "artist", "artist": "artist",
    "titel": "title", "title": "title",
    "album": "album",
    "albumkünstler": "albumartist", "albumkuenstler": "albumartist",
    "albuminterpret": "albumartist", "albumartist": "albumartist",
    "jahr": "year", "year": "year",
    "genre": "genre",
    "nr": "track", "track": "track", "tracknummer": "track",
    "gesamt": "tracktotal", "total": "tracktotal", "tracktotal": "tracktotal",
    "disc": "disc", "cd": "disc",
    "videotitel": "video_title", "video_title": "video_title", "videotitle": "video_title",
    "kanal": "channel", "channel": "channel",
    "url": "url",
    "datum": "date", "date": "date",
    "komponist": "composer", "composer": "composer",
    "kommentar": "comment", "comment": "comment",
    "dauer": "duration", "duration": "duration",
    "bpm": "bpm",
    "id": "video_id", "videoid": "video_id",
}

# Für die Hilfe in der Oberfläche (Reihenfolge = Anzeige-Reihenfolge)
PLACEHOLDERS: list[tuple[str, str]] = [
    ("Künstler", "Interpret des Tracks (sonst Albumkünstler)"),
    ("Titel", "Titel des Tracks"),
    ("Album", "Albumname"),
    ("Albumkünstler", "Interpret des Albums"),
    ("Jahr", "Erscheinungsjahr"),
    ("Nr", "Tracknummer – {Nr:02} ergibt 03"),
    ("Gesamt", "Anzahl Tracks"),
    ("Genre", "Genre"),
    ("Disc", "Disc-Nummer"),
    ("Komponist", "Komponist"),
    ("Videotitel", "Titel des Videos"),
    ("Kanal", "Kanal / Uploader"),
    ("URL", "Quell-URL"),
    ("Datum", "Upload-Datum (JJJJ-MM-TT)"),
    ("Dauer", "Länge des Tracks"),
]

_RX = re.compile(r"\{([^{}]+?)\}")


def _resolve_name(name: str, ctx: dict[str, Any]) -> tuple[bool, Any]:
    """Liefert (bekannt, wert)."""
    n = name.strip()
    if len(n) >= 2 and n[0] == n[-1] and n[0] in "\"'":
        return True, n[1:-1]
    key = ALIASES.get(n.lower())
    if key is None:
        return False, None
    return True, ctx.get(key)


def _apply_spec(value: Any, spec: str | None) -> str:
    if not spec:
        return str(value)
    text = str(value).strip()
    try:
        if re.fullmatch(r"-?\d+", text):
            return format(int(text), spec)
        return format(text, spec)
    except (ValueError, TypeError):
        return text


def render(
    template: str,
    ctx: dict[str, Any],
    transform: Callable[[str], str] | None = None,
    require_value: bool = False,
) -> str:
    """Setzt Platzhalter ein. *transform* wird auf jeden eingesetzten Wert angewendet.

    Mit *require_value* wird "" zurückgegeben, wenn die Vorlage Platzhalter enthält, aber
    keiner davon einen Wert lieferte (z. B. „Quelle: {URL}“ ohne URL).
    """
    filled = [0, 0]  # [Platzhalter gesamt, davon mit Wert]

    def repl(m: re.Match) -> str:
        filled[0] += 1
        inner = m.group(1)
        spec = None
        if ":" in inner:
            inner, spec = inner.split(":", 1)
        for name in inner.split("|"):
            known, val = _resolve_name(name, ctx)
            if not known or val is None or str(val).strip() == "":
                continue
            filled[1] += 1
            s = _apply_spec(val, spec)
            return transform(s) if transform else s
        return ""

    result = _RX.sub(repl, template or "")
    if require_value and filled[0] and not filled[1]:
        return ""
    return result


def unknown_placeholders(template: str) -> list[str]:
    """Namen, die keinem bekannten Feld entsprechen (für Validierung in der Oberfläche)."""
    bad = []
    for m in _RX.finditer(template or ""):
        inner = m.group(1).split(":", 1)[0]
        for name in inner.split("|"):
            n = name.strip()
            if not n or (len(n) >= 2 and n[0] == n[-1] and n[0] in "\"'"):
                continue
            if n.lower() not in ALIASES:
                bad.append(n)
    return bad


def format_duration(seconds: float | None) -> str:
    if seconds is None:
        return ""
    seconds = max(0, int(round(seconds)))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
