"""M2 – Trackliste aus Kapiteln, Beschreibung, Kommentaren oder Cue-Sheets ermitteln."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from .textclean import apply_cleanup, split_artist_title, strip_quotes

# Zeitstempel: 1:02:03, 03:45, 3:45, 125:30, optional mit Nachkommastellen
_TS = r"\d{1,3}(?::\d{2}){1,2}(?:[.,]\d{1,3})?"
TS_RX = re.compile(rf"(?<![\d:.,])({_TS})(?![\d:])")
_RANGE_RX = re.compile(rf"({_TS})\s*(?:-|–|—|~|to|bis)\s*({_TS})")
_NUMBERING_RX = re.compile(r"^\s*(?:#\s*)?\d{1,3}\s*[.)\]:]\s+")
_LEAD_SEP_RX = re.compile(r"^[\s\-–—•*·|:>\]\)]+")
_TRAIL_SEP_RX = re.compile(r"[\s\-–—•*·|:<\[\(]+$")
_BRACKET_EMPTY = re.compile(r"[\(\[]\s*[\)\]]")

SOURCE_LABELS = {
    "chapters": "Kapitelmarken",
    "description": "Beschreibung",
    "comment": "Kommentar",
    "text": "Eingefügter Text",
    "cue": "Cue-Sheet",
    "durations": "Dauerangaben",
    "audio": "Audioanalyse",
    "ai": "KI-Auswertung (Claude)",
    "musicbrainz": "MusicBrainz",
    "none": "keine",
}


@dataclass
class Track:
    title: str
    start: float
    artist: str | None = None
    end: float | None = None
    conf: int = 0
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class TracklistResult:
    tracks: list[Track] = field(default_factory=list)
    source: str = "none"  # chapters | description | comment | text | cue | ai | musicbrainz | none
    kind: str = "starts"  # starts | durations | titles (nur Titel, keine Zeiten)
    warnings: list[str] = field(default_factory=list)
    album: dict[str, str] = field(default_factory=dict)
    durations: list[float] = field(default_factory=list)  # bei kind == "durations": Länge jedes Tracks

    @property
    def found(self) -> bool:
        return len(self.tracks) >= 2

    def to_dict(self) -> dict[str, Any]:
        return {
            "tracks": [t.to_dict() for t in self.tracks],
            "source": self.source,
            "source_label": SOURCE_LABELS.get(self.source, self.source),
            "kind": self.kind,
            "warnings": list(self.warnings),
            "album": dict(self.album),
            "durations": list(self.durations),
        }


def parse_timestamp(text: str) -> float | None:
    text = text.strip().replace(",", ".")
    parts = text.split(":")
    try:
        if len(parts) == 3:
            h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
            if m >= 60 or s >= 60:
                return None
            return h * 3600 + m * 60 + s
        if len(parts) == 2:
            m, s = int(parts[0]), float(parts[1])
            if s >= 60:
                return None
            return m * 60 + s
    except ValueError:
        return None
    return None


def format_ts(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    whole = int(seconds)
    h, rem = divmod(whole, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def _clean_title(text: str) -> str:
    t = _BRACKET_EMPTY.sub(" ", text)
    t = _NUMBERING_RX.sub("", t)
    t = _LEAD_SEP_RX.sub("", t)
    t = _TRAIL_SEP_RX.sub("", t)
    t = _NUMBERING_RX.sub("", t)
    t = re.sub(r"\s{2,}", " ", t)
    return strip_quotes(t)


@dataclass
class _Line:
    value: float
    text: str
    leading: bool  # Zeitstempel steht vor dem Text


def _parse_lines(text: str) -> list[_Line]:
    entries: list[_Line] = []
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or len(line) > 300:
            continue
        rng = _RANGE_RX.search(line)
        if rng:
            start = parse_timestamp(rng.group(1))
            if start is None:
                continue
            rest = (line[: rng.start()] + " " + line[rng.end():]).strip()
            entries.append(_Line(start, _clean_title(rest), rng.start() <= 3 or not line[: rng.start()].strip()))
            continue
        matches = list(TS_RX.finditer(line))
        if not matches:
            continue
        m = matches[0]
        value = parse_timestamp(m.group(1))
        if value is None:
            continue
        before = line[: m.start()]
        after = line[m.end():]
        # „Zeitstempel vorn“, auch mit Nummerierung davor: „1. 03:45 Titel“
        prefix_clean = _NUMBERING_RX.sub("", before + " ").strip(" -–—.[(#")
        leading = prefix_clean == ""
        rest = (after if leading else before + " " + after).strip()
        entries.append(_Line(value, _clean_title(rest), leading))
    return entries


def _looks_like_durations(values: list[float], leading: bool, total: float | None) -> bool:
    if len(values) < 2:
        return False
    increasing = all(b > a for a, b in zip(values, values[1:]))
    if not increasing:
        return True
    if leading:
        return False
    if values[0] < 1.0:
        return False
    if total:
        s = sum(values)
        # Dauern summieren sich ungefähr zur Gesamtlänge, der letzte Wert ist klein
        if 0.8 * total <= s <= 1.1 * total and values[-1] < 0.5 * total:
            return True
    return False


def parse_text(text: str, total: float | None = None, source: str = "text") -> TracklistResult:
    """Erkennt Titellisten mit Startzeiten („03:45 Künstler – Titel“) oder Dauern („1. Titel (4:12)“)."""
    if text and re.search(r"^\s*TRACK\s+\d+\s+AUDIO", text, re.IGNORECASE | re.MULTILINE):
        return parse_cue(text)
    lines = _parse_lines(text)
    result = TracklistResult(source=source)
    if len(lines) < 2:
        return result
    leading = sum(1 for l in lines if l.leading) >= len(lines) / 2
    values = [l.value for l in lines]
    if _looks_like_durations(values, leading, total):
        result.kind = "durations"
        result.durations = values
        start = 0.0
        tracks = []
        for l in lines:
            tracks.append(Track(title=l.text, start=start))
            start += l.value
        if total:
            diff = start - total
            if abs(diff) > max(5.0, 0.02 * total):
                result.warnings.append(
                    f"Die Summe der Dauern ({format_ts(start)}) weicht um {abs(diff):.0f} s von der Gesamtlänge "
                    f"({format_ts(total)}) ab."
                )
    else:
        result.kind = "starts"
        tracks = []
        last = -1.0
        dropped = 0
        for l in lines:
            if l.value <= last:
                dropped += 1
                continue
            if total and l.value >= total:
                dropped += 1
                continue
            tracks.append(Track(title=l.text, start=l.value))
            last = l.value
        if dropped:
            result.warnings.append(f"{dropped} Zeitangabe(n) waren nicht aufsteigend oder hinter dem Ende und wurden ignoriert.")
        if tracks and tracks[0].start > 0:
            result.warnings.append(
                f"Der erste Track beginnt erst bei {format_ts(tracks[0].start)} – der Anfang wird nicht gespeichert."
            )
    for i, t in enumerate(tracks, 1):
        if not t.title:
            t.title = f"Track {i:02d}"
    result.tracks = tracks
    if len(tracks) < 2:
        result.tracks = []
        result.durations = []
    return result


def from_chapters(chapters: list[dict] | None, total: float | None = None) -> TracklistResult:
    result = TracklistResult(source="chapters")
    if not chapters or len(chapters) < 2:
        return result
    for i, ch in enumerate(chapters, 1):
        start = float(ch.get("start_time") or 0)
        title = _clean_title(str(ch.get("title") or "")) or f"Track {i:02d}"
        result.tracks.append(Track(title=title, start=start, end=ch.get("end_time")))
    return result


_CUE_INDEX = re.compile(r"INDEX\s+01\s+(\d+):(\d{2}):(\d{2})", re.IGNORECASE)
_CUE_FIELD = re.compile(r'^\s*(TITLE|PERFORMER|SONGWRITER|REM\s+DATE|REM\s+GENRE)\s+"?(.*?)"?\s*$', re.IGNORECASE)


def parse_cue(text: str) -> TracklistResult:
    result = TracklistResult(source="cue")
    current: dict[str, Any] | None = None
    tracks: list[dict[str, Any]] = []
    for line in (text or "").splitlines():
        s = line.strip()
        if re.match(r"TRACK\s+\d+", s, re.IGNORECASE):
            current = {}
            tracks.append(current)
            continue
        m = _CUE_INDEX.search(s)
        if m and current is not None:
            current["start"] = int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / 75.0
            continue
        f = _CUE_FIELD.match(line)
        if f:
            key = re.sub(r"\s+", " ", f.group(1).upper())
            val = f.group(2).strip()
            if current is None:
                mapping = {"TITLE": "album", "PERFORMER": "albumartist", "REM DATE": "year", "REM GENRE": "genre"}
                if key in mapping:
                    result.album[mapping[key]] = val
            else:
                mapping = {"TITLE": "title", "PERFORMER": "artist", "SONGWRITER": "composer"}
                if key in mapping:
                    current[mapping[key]] = val
    for i, t in enumerate(tracks, 1):
        if "start" not in t:
            continue
        result.tracks.append(
            Track(title=t.get("title") or f"Track {i:02d}", start=t["start"], artist=t.get("artist"))
        )
    return result


def resolve(
    info: dict[str, Any],
    total: float | None,
    comments_fetcher: Callable[[], list[dict]] | None = None,
    log: Callable[[str], None] | None = None,
) -> TracklistResult:
    """Feste Reihenfolge: Kapitel → Beschreibung → Kommentare."""
    log = log or (lambda _m: None)
    res = from_chapters(info.get("chapters"), total)
    if res.found:
        log(f"Trackliste aus {len(res.tracks)} Kapitelmarken übernommen.")
        return res
    res = parse_text(info.get("description") or "", total, source="description")
    if res.found:
        log(f"Trackliste aus der Beschreibung erkannt ({len(res.tracks)} Tracks, {res.kind}).")
        return res
    if comments_fetcher is not None:
        try:
            comments = comments_fetcher()
        except Exception as exc:  # Kommentare sind optional
            log(f"Kommentare konnten nicht geladen werden: {exc}")
            comments = []
        best: TracklistResult | None = None
        for c in comments:
            r = parse_text(c.get("text") or "", total, source="comment")
            if r.found and (best is None or len(r.tracks) > len(best.tracks)):
                best = r
                if c.get("is_pinned"):
                    break
        if best is not None:
            log(f"Trackliste aus einem Kommentar erkannt ({len(best.tracks)} Tracks).")
            return best
    log("Keine Trackliste gefunden – Schnittpunkte werden nur aus der Audioanalyse bestimmt.")
    return TracklistResult(source="none")


def apply_artist_split(tracks: list[Track], enabled: bool, cleanup_rules: list[str] | None = None) -> None:
    for t in tracks:
        title = apply_cleanup(t.title, cleanup_rules) or t.title
        if enabled and not t.artist:
            artist, rest = split_artist_title(title)
            if artist:
                t.artist, title = artist, rest
        t.title = title


_YEAR_BRACKET = re.compile(r"[\(\[]\s*((?:19|20)\d{2})\s*[\)\]]")
_YEAR_TRAIL = re.compile(r"\s[-–—]\s*((?:19|20)\d{2})\s*$")
_YEAR_DESC = re.compile(
    r"(?:released?(?: on| date)?|erschienen|veröffentlicht|release)\s*[:\-]?\s*(?:\d{1,2}[./-]\d{1,2}[./-])?((?:19|20)\d{2})",
    re.IGNORECASE,
)


def parse_video_title(title: str, cleanup_rules: list[str] | None = None) -> dict[str, str]:
    """„Künstler – Album (1999) [Full Album]“ → {artist, album, year}."""
    out: dict[str, str] = {}
    if not title:
        return out
    t = title
    m = _YEAR_BRACKET.search(t) or _YEAR_TRAIL.search(t)
    if m:
        out["year"] = m.group(1)
        t = t[: m.start()] + " " + t[m.end():]
    t = apply_cleanup(t, cleanup_rules)
    artist, rest = split_artist_title(t)
    if artist:
        out["artist"] = artist
        out["album"] = strip_quotes(rest)
    else:
        out["album"] = strip_quotes(t)
    return out


def year_from_description(description: str | None) -> str | None:
    if not description:
        return None
    m = _YEAR_DESC.search(description)
    return m.group(1) if m else None


def tracks_to_text(tracks: list[dict]) -> str:
    lines = []
    for i, t in enumerate(tracks, 1):
        name = f"{t['artist']} - {t['title']}" if t.get("artist") else t.get("title", "")
        lines.append(f"{format_ts(t.get('start', 0))} {name}")
    return "\n".join(lines)
