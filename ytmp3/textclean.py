"""Text-Aufbereitung: Bereinigungsregeln, Groß-/Kleinschreibung, „Künstler – Titel“ trennen."""
from __future__ import annotations

import re

_DASHES = (" - ", " – ", " — ", " -- ", " ‒ ")
_EMPTY_BRACKETS = re.compile(r"\(\s*\)|\[\s*\]|\{\s*\}")
_SPACES = re.compile(r"\s{2,}")
_SMALL_WORDS = {
    "a", "an", "and", "as", "at", "but", "by", "for", "in", "of", "on", "or", "the", "to", "vs", "via",
    "und", "oder", "der", "die", "das", "den", "dem", "des", "ein", "eine", "im", "in", "am", "zu", "von", "mit",
}


def _compile_rule(rule: str) -> re.Pattern | None:
    rule = (rule or "").strip()
    if not rule or rule.startswith("#"):
        return None
    for prefix in ("regex:", "re:"):
        if rule.lower().startswith(prefix):
            try:
                return re.compile(rule[len(prefix):].strip(), re.IGNORECASE)
            except re.error:
                return None
    return re.compile(re.escape(rule), re.IGNORECASE)


def apply_cleanup(text: str | None, rules: list[str] | None) -> str:
    """Entfernt alle Regeltreffer (Klartext ohne Groß/Klein-Unterschied oder „regex:…“)."""
    if not text:
        return text or ""
    out = text
    for rule in rules or []:
        rx = _compile_rule(rule)
        if rx is not None:
            out = rx.sub(" ", out)
    out = _EMPTY_BRACKETS.sub(" ", out)
    out = _SPACES.sub(" ", out).strip()
    out = re.sub(r"^[\s\-–—|:·,]+|[\s\-–—|:·,]+$", "", out)
    return out.strip()


def apply_case(text: str | None, mode: str) -> str:
    if not text or mode in (None, "", "none"):
        return text or ""
    if mode == "lower":
        return text.lower()
    if mode == "upper":
        return text.upper()
    if mode == "sentence":
        t = text.lower()
        return t[:1].upper() + t[1:]
    if mode == "title":
        words = text.split(" ")
        out = []
        for i, w in enumerate(words):
            lw = w.lower()
            if 0 < i < len(words) - 1 and lw in _SMALL_WORDS:
                out.append(lw)
            elif w.isupper() and len(w) <= 4:  # Abkürzungen wie „DJ“, „USA“ beibehalten
                out.append(w)
            else:
                out.append(w[:1].upper() + w[1:].lower() if w else w)
        return " ".join(out)
    return text


def split_artist_title(text: str) -> tuple[str | None, str]:
    """„Künstler – Titel“ → (Künstler, Titel); sonst (None, text)."""
    if not text:
        return None, text
    for sep in _DASHES:
        if sep in text:
            artist, title = text.split(sep, 1)
            artist, title = artist.strip(" \"'“”„"), title.strip(" \"'“”„")
            if artist and title:
                return artist, title
    return None, text.strip()


def strip_quotes(text: str) -> str:
    return (text or "").strip().strip("\"'“”„«»").strip()


def clean_channel(name: str | None) -> str:
    if not name:
        return ""
    name = re.sub(r"\s*-\s*Topic$", "", name.strip())
    name = re.sub(r"VEVO$", "", name).strip()
    return name
