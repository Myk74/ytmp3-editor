"""yt-dlp in der installierten (gepackten) Programmversion aktualisieren.

Die installierte Version enthält eine feste yt-dlp-Version, pip gibt es dort nicht. Neuere Versionen werden
deshalb als Wheel von PyPI geladen (Prüfsumme aus den PyPI-Metadaten), nach
%LOCALAPPDATA%\\YTMP3Editor\\packages\\yt-dlp-<Version> entpackt und erst nach einem Probe-Import aktiviert:
Das Programm startet sich dazu selbst mit ``--check-ytdlp``. Beim nächsten Start stellt ``activate()`` die
neueste geprüfte Version vor die eingebaute in den Suchpfad.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from . import __version__
from .errors import AppError
from .paths import is_frozen, packages_dir

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"
WHEEL_HOST = "https://files.pythonhosted.org/"
PREFIX = "yt-dlp-"
MARKER = "geprueft"  # wird nach erfolgreichem Probe-Import angelegt
MAX_WHEEL = 60 * 1024 * 1024
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def parse_version(v: str | None) -> tuple[int, ...]:
    """'2026.10.26' → (2026, 10, 26); unbekannte Werte sind kleiner als jede echte Version."""
    parts: list[int] = []
    for piece in (v or "").strip().split("."):
        digits = ""
        for ch in piece:
            if not ch.isdigit():
                break
            digits += ch
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def bundled_version() -> str | None:
    """Mit dem Programm ausgelieferte yt-dlp-Version (aus den Paket-Metadaten, ohne yt_dlp zu importieren)."""
    try:
        from importlib.metadata import version

        return version("yt-dlp")
    except Exception:
        return None


def overlays() -> list[tuple[tuple[int, ...], str, Path]]:
    """Geprüfte nachgeladene Versionen, aufsteigend sortiert."""
    found = []
    for d in packages_dir().glob(PREFIX + "*"):
        if d.is_dir() and (d / MARKER).is_file() and (d / "yt_dlp" / "__init__.py").is_file():
            v = d.name[len(PREFIX):]
            found.append((parse_version(v), v, d))
    return sorted(found)


def activate() -> str | None:
    """Stellt die neueste geprüfte yt-dlp-Version vor die eingebaute. Muss vor dem ersten ``import yt_dlp`` laufen.

    Ältere Stände und abgebrochene Downloads werden dabei aufgeräumt. Gibt die aktivierte Version zurück.
    """
    found = overlays()
    base = parse_version(bundled_version())
    best = found[-1] if found and found[-1][0] > base else None
    keep = best[2] if best else None
    for d in packages_dir().iterdir():
        if d == keep or not d.is_dir():
            continue
        stale_tmp = d.name.startswith(".tmp-") and time.time() - d.stat().st_mtime > 3600
        if d.name.startswith(PREFIX) or stale_tmp:
            shutil.rmtree(d, ignore_errors=True)
    if best is None:
        return None
    sys.path.insert(0, str(best[2]))
    return best[1]


def check(directory: str) -> int:
    """Probe-Import (läuft im eigenen Prozess): 0 = die Version in ``directory`` ist lauffähig."""
    root = Path(directory).resolve()
    sys.path.insert(0, str(root))
    try:
        import yt_dlp

        if not Path(yt_dlp.__file__).resolve().is_relative_to(root):
            return 3  # der Suchpfad hat nicht gegriffen – eingebaute Version geladen
        with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True}):
            pass
        return 0
    except Exception:
        return 2


def _request(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": f"YTMP3Editor/{__version__}"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 – feste https-Adressen
        data = resp.read(MAX_WHEEL + 1)
    if len(data) > MAX_WHEEL:
        raise AppError("Das yt-dlp-Paket ist unerwartet groß und wurde verworfen.")
    return data


def _get_json(url: str) -> dict[str, Any]:
    return json.loads(_request(url, 30))


def _download(url: str, sha256: str) -> bytes:
    if not url.startswith(WHEEL_HOST):
        raise AppError("Unerwartete Download-Adresse für yt-dlp.", url)
    data = _request(url, 120)
    if hashlib.sha256(data).hexdigest() != sha256.lower():
        raise AppError("Die Prüfsumme des yt-dlp-Pakets stimmt nicht – Aktualisierung abgebrochen.")
    return data


def extract(wheel: bytes, target: Path) -> None:
    """Entpackt nur das Paket ``yt_dlp`` aus dem Wheel (keine Pfade außerhalb von ``target``)."""
    with zipfile.ZipFile(io.BytesIO(wheel)) as zf:
        members = [m for m in zf.infolist() if m.filename.startswith("yt_dlp/") and not m.is_dir()]
        if not any(m.filename == "yt_dlp/__init__.py" for m in members):
            raise AppError("Das yt-dlp-Paket ist unvollständig.")
        for m in members:
            rel = PurePosixPath(m.filename)
            if rel.is_absolute() or ".." in rel.parts:
                raise AppError("Das yt-dlp-Paket enthält ungültige Pfade.", m.filename)
            dest = target.joinpath(*rel.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(m) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)


def _verify(directory: Path) -> None:
    if is_frozen():
        cmd = [sys.executable, "--check-ytdlp", str(directory)]
    else:
        cmd = [sys.executable, "-c", "import sys; from ytmp3.ytdlp_update import check; sys.exit(check(sys.argv[1]))", str(directory)]
    try:
        code = subprocess.run(cmd, timeout=180, capture_output=True, creationflags=NO_WINDOW).returncode
    except subprocess.TimeoutExpired:
        code = -1
    if code != 0:
        raise AppError("Die neue yt-dlp-Version ließ sich nicht laden – die bisherige bleibt aktiv.", f"Prüfung: Code {code}")


def update() -> dict[str, str]:
    """Lädt die neueste yt-dlp-Version, falls neuer als die laufende bzw. bereits geladene."""
    from .downloader import ytdlp_version

    current = ytdlp_version()
    have = max([current, *(o[1] for o in overlays())], key=parse_version)
    try:
        meta = _get_json(PYPI_URL)
    except AppError:
        raise
    except Exception as exc:
        raise AppError("PyPI ist nicht erreichbar – bitte die Internetverbindung prüfen.", str(exc)) from exc
    latest = str(meta.get("info", {}).get("version") or "")
    if not latest or parse_version(latest) <= parse_version(have):
        return {"before": current, "after": have, "restart_needed": str(have != current)}
    wheel = next(
        (u for u in meta.get("urls", []) if u.get("packagetype") == "bdist_wheel" and str(u.get("filename", "")).endswith("-py3-none-any.whl")),
        None,
    )
    if not wheel or not wheel.get("digests", {}).get("sha256"):
        raise AppError(f"Für yt-dlp {latest} gibt es kein passendes Paket.")
    blob = _download(wheel["url"], wheel["digests"]["sha256"])
    tmp = packages_dir() / f".tmp-{latest}-{os.getpid()}"
    target = packages_dir() / f"{PREFIX}{latest}"
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        extract(blob, tmp)
        _verify(tmp)
        (tmp / MARKER).write_text(latest, encoding="utf-8")
        shutil.rmtree(target, ignore_errors=True)
        tmp.rename(target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"before": current, "after": latest, "restart_needed": "True"}
