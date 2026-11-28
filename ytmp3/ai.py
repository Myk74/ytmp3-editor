"""Stufe 3 – KI-Auswertung unstrukturierter Beschreibungen mit Claude (nur Text, nie Audio).

Datenschutz: Es werden ausschließlich Videotitel, Kanal, Länge, Beschreibung und – falls erlaubt –
Kommentartexte gesendet, und nur wenn der Benutzer der Cloud-Nutzung ausdrücklich zugestimmt hat.
Der API-Schlüssel liegt in der Windows-Anmeldeinformationsverwaltung (keyring), nicht in der
Einstellungsdatei.
"""
from __future__ import annotations

import json
import os
from typing import Any, Callable

from .errors import AppError
from .tracklist import Track, TracklistResult
from .textclean import strip_quotes

KEYRING_SERVICE = "YTMP3Editor"
KEYRING_USER = "anthropic_api_key"
DEFAULT_MODEL = "claude-opus-5-5"
MODELS = [
    ("claude-opus-5-5", "Claude Opus 5.5 (empfohlen)"),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5 (günstiger)"),
    ("claude-haiku-5-5", "Claude Haiku 5.5 (am günstigsten)"),
]
# Modelle, für die der serverseitige Ersatz bei Ablehnungen verfügbar ist
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-fable-5-1", "claude-fable-5-2"}
MAX_COMMENTS = 20

SYSTEM_PROMPT = """Du liest Metadaten eines Musik-Uploads (Album, Mix, Konzert) und extrahierst daraus die Titelliste.

Regeln:
- Übernimm nur Tracks, die im Text tatsächlich genannt werden. Erfinde keine Titel, Zeiten oder Längen.
- start_seconds: Startzeit des Tracks in Sekunden, wenn im Text eine Startzeit steht (z. B. "12:30" → 750). Sonst -1.
- duration_seconds: Länge des Tracks in Sekunden, wenn im Text eine Dauer steht (z. B. "(4:12)" → 252). Sonst -1.
- Unterscheide Startzeiten (aufsteigend, erster meist 0:00) von Dauern (einzelne Längen, nicht aufsteigend).
- artist: Interpret des einzelnen Tracks, falls angegeben (z. B. bei Compilations oder DJ-Mixen), sonst "".
- title: Titel ohne Nummerierung, ohne Zeitangabe, in der Originalschreibweise.
- album: Albumtitel, Albuminterpret, Erscheinungsjahr (vierstellig) und Genre nur, wenn sie eindeutig erkennbar sind, sonst "".
- Steht in Beschreibung und Kommentaren je eine Liste, nimm die vollständigere; bei Gleichstand die Beschreibung.
- found ist false, wenn keine Titelliste erkennbar ist; dann ist tracks leer.
- notes: ein kurzer Satz auf Deutsch, woher die Liste stammt oder warum keine gefunden wurde."""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "found": {"type": "boolean"},
        "tracks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "artist": {"type": "string"},
                    "title": {"type": "string"},
                    "start_seconds": {"type": "number"},
                    "duration_seconds": {"type": "number"},
                },
                "required": ["artist", "title", "start_seconds", "duration_seconds"],
                "additionalProperties": False,
            },
        },
        "album": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "artist": {"type": "string"},
                "year": {"type": "string"},
                "genre": {"type": "string"},
            },
            "required": ["title", "artist", "year", "genre"],
            "additionalProperties": False,
        },
        "notes": {"type": "string"},
    },
    "required": ["found", "tracks", "album", "notes"],
    "additionalProperties": False,
}


# ------------------------------------------------------------------------------ Schlüssel
def get_key() -> tuple[str | None, str]:
    """Liefert (Schlüssel, Quelle). Der Schlüssel verlässt nie den Python-Prozess Richtung Oberfläche."""
    try:
        import keyring

        key = keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
        if key:
            return key, "keyring"
    except Exception:
        pass
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"], "env"
    return None, "none"


def set_key(key: str) -> None:
    key = (key or "").strip()
    if not key:
        raise AppError("Bitte einen API-Schlüssel eingeben.")
    try:
        import keyring

        keyring.set_password(KEYRING_SERVICE, KEYRING_USER, key)
    except Exception as exc:
        raise AppError("Der Schlüssel konnte nicht sicher gespeichert werden.", str(exc)) from exc


def delete_key() -> None:
    try:
        import keyring

        keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
    except Exception:
        pass


def sdk_version() -> str:
    try:
        import anthropic

        return anthropic.__version__
    except Exception:
        return "nicht installiert"


# ------------------------------------------------------------------------------ Freigabe
def cloud_allowed(settings: dict) -> tuple[bool, str]:
    det = settings.get("detection", {})
    if not det.get("ai_enabled"):
        return False, "KI-Unterstützung ist ausgeschaltet."
    if det.get("ai_mode") != "cloud":
        return False, "KI läuft im Modus „Lokal“ – die Textauswertung mit Claude ist nur im Modus „Cloud“ aktiv."
    if not det.get("ai_cloud_consent"):
        return False, "Der Cloud-Nutzung wurde noch nicht zugestimmt."
    key, _ = get_key()
    if not key:
        return False, "Es ist kein API-Schlüssel hinterlegt."
    return True, ""


def status(settings: dict) -> dict[str, Any]:
    det = settings.get("detection", {})
    ok, reason = cloud_allowed(settings)
    _key, source = get_key()
    return {
        "enabled": bool(det.get("ai_enabled")),
        "mode": det.get("ai_mode", "local"),
        "consent": bool(det.get("ai_cloud_consent")),
        "has_key": source != "none",
        "key_source": {"keyring": "Windows-Anmeldeinformationsverwaltung", "env": "Umgebungsvariable ANTHROPIC_API_KEY", "none": ""}[source],
        "model": det.get("ai_model") or DEFAULT_MODEL,
        "models": [{"id": m, "label": l} for m, l in MODELS],
        "sdk": sdk_version(),
        "cloud_ready": ok,
        "reason": reason,
    }


# ------------------------------------------------------------------------------ Aufruf
def _client() -> Any:
    try:
        import anthropic
    except ImportError as exc:
        raise AppError("Das Paket „anthropic“ ist nicht installiert.") from exc
    key, _ = get_key()
    if not key:
        raise AppError("Es ist kein API-Schlüssel hinterlegt (Einstellungen → Erkennung → KI).")
    return anthropic.Anthropic(api_key=key, timeout=120.0, max_retries=2)


def _friendly(exc: Exception) -> AppError:
    import anthropic

    if isinstance(exc, anthropic.AuthenticationError):
        return AppError("Der API-Schlüssel wurde abgelehnt. Bitte in den Einstellungen prüfen.", str(exc))
    if isinstance(exc, anthropic.PermissionDeniedError):
        return AppError("Der API-Schlüssel hat keine Berechtigung für dieses Modell.", str(exc))
    if isinstance(exc, anthropic.NotFoundError):
        return AppError("Das gewählte KI-Modell ist nicht verfügbar.", str(exc))
    if isinstance(exc, anthropic.RateLimitError):
        return AppError("Das Anfragelimit der KI ist erreicht – bitte später erneut versuchen.", str(exc))
    if isinstance(exc, anthropic.BadRequestError):
        return AppError("Die KI-Anfrage wurde nicht angenommen.", str(exc))
    if isinstance(exc, anthropic.APIStatusError):
        return AppError(f"Der KI-Dienst meldet einen Fehler ({exc.status_code}).", str(exc))
    if isinstance(exc, anthropic.APIConnectionError):
        return AppError("Keine Verbindung zum KI-Dienst – Internetverbindung prüfen.", str(exc))
    return AppError("Die KI-Auswertung ist fehlgeschlagen.", str(exc))


def test_connection(settings: dict) -> dict[str, str]:
    """Prüft Schlüssel und Modell ohne Token-Kosten (Models API)."""
    model = settings.get("detection", {}).get("ai_model") or DEFAULT_MODEL
    client = _client()
    try:
        info = client.models.retrieve(model)
    except Exception as exc:
        raise _friendly(exc) from exc
    return {"model": info.id, "name": getattr(info, "display_name", info.id)}


def build_prompt(info: dict[str, Any], duration: float | None, comments: list[str] | None) -> str:
    parts = [
        f"Videotitel: {info.get('title') or ''}",
        f"Kanal: {info.get('channel') or info.get('uploader') or ''}",
        f"Gesamtlänge in Sekunden: {round(duration) if duration else 'unbekannt'}",
        "",
        "<beschreibung>",
        info.get("description") or "",
        "</beschreibung>",
    ]
    for i, c in enumerate(comments or [], 1):
        parts += ["", f"<kommentar nr=\"{i}\">", c, "</kommentar>"]
    return "\n".join(parts)


def request_tracklist(
    info: dict[str, Any],
    duration: float | None,
    settings: dict,
    comments: list[str] | None = None,
    client: Any = None,
) -> dict[str, Any]:
    """Schickt die Metadaten an Claude und gibt die geprüfte JSON-Antwort zurück."""
    model = settings.get("detection", {}).get("ai_model") or DEFAULT_MODEL
    client = client or _client()
    kwargs: dict[str, Any] = {
        "model": model,
        "max_tokens": 16000,
        "system": SYSTEM_PROMPT,
        "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        "messages": [{"role": "user", "content": build_prompt(info, duration, comments)}],
    }
    try:
        if model in _FALLBACK_MODELS:
            # Bei einer (unwahrscheinlichen) Ablehnung übernimmt serverseitig ein Ersatzmodell
            response = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs)
        else:
            response = client.messages.create(**kwargs)
    except AppError:
        raise
    except Exception as exc:
        raise _friendly(exc) from exc
    if response.stop_reason == "refusal":
        raise AppError("Die KI hat die Anfrage abgelehnt.")
    if response.stop_reason == "max_tokens":
        raise AppError("Die Antwort der KI war zu lang und wurde abgeschnitten.")
    text = next((b.text for b in response.content if getattr(b, "type", "") == "text"), "")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AppError("Die KI-Antwort war kein gültiges JSON.", text[:500]) from exc
    return validate(data)


def validate(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
        raise AppError("Die KI-Antwort hat ein unerwartetes Format.")
    tracks = []
    for t in data["tracks"]:
        if not isinstance(t, dict):
            continue
        title = strip_quotes(str(t.get("title") or ""))
        if not title:
            continue

        def num(v: Any) -> float:
            try:
                f = float(v)
            except (TypeError, ValueError):
                return -1.0
            return f if f >= 0 else -1.0

        tracks.append(
            {
                "artist": strip_quotes(str(t.get("artist") or "")),
                "title": title,
                "start": num(t.get("start_seconds")),
                "duration": num(t.get("duration_seconds")),
            }
        )
    album = data.get("album") if isinstance(data.get("album"), dict) else {}
    return {
        "found": bool(data.get("found")) and bool(tracks),
        "tracks": tracks,
        "album": {k: str(album.get(k) or "").strip() for k in ("title", "artist", "year", "genre")},
        "notes": str(data.get("notes") or ""),
    }


def to_tracklist(data: dict[str, Any], total: float | None) -> TracklistResult:
    """Wandelt die KI-Antwort in eine Trackliste (Startzeiten, Dauern oder nur Titel)."""
    res = TracklistResult(source="ai")
    tracks = data["tracks"]
    if not data["found"] or len(tracks) < 2:
        return res
    starts = [t["start"] for t in tracks]
    durs = [t["duration"] for t in tracks]
    have_starts = sum(1 for s in starts if s >= 0) == len(tracks) and all(b > a for a, b in zip(starts, starts[1:]))
    have_durs = all(d > 0 for d in durs)
    if have_starts:
        res.kind = "starts"
        if total and starts[-1] >= total:
            res.warnings.append("Die KI-Trackliste enthält Startzeiten hinter dem Ende der Aufnahme.")
        values = starts
    elif have_durs:
        res.kind = "durations"
        res.durations = list(durs)
        values, acc = [], 0.0
        for d in durs:
            values.append(acc)
            acc += d
        if total and abs(acc - total) > max(5.0, 0.02 * total):
            res.warnings.append(f"Die Summe der Dauern aus der KI-Auswertung weicht um {abs(acc - total):.0f} s von der Gesamtlänge ab.")
    else:
        # Nur Titel: Schnittpunkte bestimmt die Audioanalyse mit der Anzahl als Randbedingung
        res.kind = "titles"
        values = [0.0] * len(tracks)
    res.tracks = [Track(title=t["title"], start=v, artist=t["artist"] or None) for t, v in zip(tracks, values)]
    alb = data["album"]
    res.album = {k2: alb[k1] for k1, k2 in (("title", "album"), ("artist", "albumartist"), ("year", "year"), ("genre", "genre")) if alb.get(k1)}
    if res.kind == "titles":
        res.warnings.append("Die KI-Trackliste enthält keine Zeitangaben – Schnittpunkte werden aus dem Audio bestimmt.")
    return res


def tracklist_from_metadata(
    info: dict[str, Any],
    duration: float | None,
    settings: dict,
    comments_fetcher: Callable[[], list[dict]] | None = None,
    log: Callable[[str], None] | None = None,
    client: Any = None,
) -> TracklistResult:
    log = log or (lambda _m: None)
    ok, reason = cloud_allowed(settings) if client is None else (True, "")
    if not ok:
        raise AppError(reason)
    comments: list[str] = []
    if settings.get("detection", {}).get("ai_send_comments", True) and comments_fetcher is not None:
        try:
            comments = [c.get("text") or "" for c in comments_fetcher()[:MAX_COMMENTS] if c.get("text")]
        except Exception as exc:
            log(f"Kommentare für die KI-Auswertung nicht verfügbar: {exc}")
    desc_len = len(info.get("description") or "")
    log(f"KI-Auswertung (Claude): sende Titel, Kanal, Länge, Beschreibung ({desc_len} Zeichen) und {len(comments)} Kommentar(e). Kein Audio.")
    data = request_tracklist(info, duration, settings, comments, client=client)
    res = to_tracklist(data, duration)
    log(f"KI-Ergebnis: {len(res.tracks)} Tracks ({res.kind}). {data['notes']}".strip())
    return res
