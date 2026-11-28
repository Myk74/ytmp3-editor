"""FFmpeg finden und aufrufen (ohne ffprobe-Abhängigkeit)."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .errors import AppError, Cancelled

NO_WINDOW = 0x08000000 if os.name == "nt" else 0

_override: str | None = None
_cached: str | None = None


def set_ffmpeg_override(path: str | None) -> None:
    global _override, _cached
    _override = path or None
    _cached = None


def find_ffmpeg() -> str:
    """Reihenfolge: Einstellung → PATH → mitgeliefertes imageio-ffmpeg."""
    global _cached
    if _cached:
        return _cached
    if _override and Path(_override).is_file():
        _cached = _override
        return _cached
    found = shutil.which("ffmpeg")
    if found:
        _cached = found
        return found
    try:
        import imageio_ffmpeg

        _cached = imageio_ffmpeg.get_ffmpeg_exe()
        return _cached
    except Exception as exc:  # pragma: no cover - abhängig von Installation
        raise AppError(
            "FFmpeg wurde nicht gefunden. Bitte FFmpeg installieren oder den Pfad in den Einstellungen angeben.",
            str(exc),
        ) from exc


def ffmpeg_version() -> str:
    try:
        out = subprocess.run(
            [find_ffmpeg(), "-version"], capture_output=True, text=True, timeout=15, creationflags=NO_WINDOW
        ).stdout
        return out.splitlines()[0] if out else "?"
    except Exception:
        return "nicht gefunden"


def run_ffmpeg(args: list[str], cancel: threading.Event | None = None, timeout: float | None = None) -> str:
    """Führt FFmpeg aus, gibt stderr zurück. Bricht bei gesetztem *cancel* ab."""
    cmd = [find_ffmpeg(), *args]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=NO_WINDOW,
    )
    chunks: list[bytes] = []

    def drain() -> None:
        assert proc.stderr is not None
        for line in iter(proc.stderr.readline, b""):
            chunks.append(line)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    started = time.monotonic()
    while proc.poll() is None:
        if cancel is not None and cancel.is_set():
            proc.kill()
            proc.wait()
            raise Cancelled()
        if timeout and time.monotonic() - started > timeout:
            proc.kill()
            proc.wait()
            raise AppError("FFmpeg hat zu lange gebraucht und wurde beendet.")
        time.sleep(0.05)
    reader.join(timeout=5)
    stderr = b"".join(chunks).decode("utf-8", "replace")
    if proc.returncode != 0:
        tail = "\n".join(stderr.strip().splitlines()[-6:])
        if "No space left" in stderr:
            raise AppError("Der Datenträger ist voll.", tail)
        raise AppError("FFmpeg meldet einen Fehler bei der Audioverarbeitung.", tail)
    return stderr


@dataclass
class MediaInfo:
    duration: float | None
    codec: str | None
    sample_rate: int | None
    channels: str | None
    bitrate_kbps: int | None


_DUR_RX = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_AUDIO_RX = re.compile(r"Stream #\d+:\d+(?:\[[^\]]*\])?(?:\([^)]*\))?: Audio: (\w+)[^,\n]*(?:, (\d+) Hz)?(?:, ([\w.() ]+))?")
_BR_RX = re.compile(r"bitrate:\s*(\d+)\s*kb/s")


def probe(path: str | Path) -> MediaInfo:
    """Liest Dauer und Codec über `ffmpeg -i` (kein ffprobe nötig)."""
    proc = subprocess.run(
        [find_ffmpeg(), "-hide_banner", "-nostdin", "-i", str(path)],
        capture_output=True,
        timeout=60,
        creationflags=NO_WINDOW,
    )
    text = proc.stderr.decode("utf-8", "replace")
    if "Invalid data found" in text or "No such file" in text:
        raise AppError("Die Datei ist keine lesbare Audiodatei.", text[-500:])
    dur = None
    m = _DUR_RX.search(text)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    codec = sr = ch = None
    a = _AUDIO_RX.search(text)
    if a:
        codec = a.group(1).lower()
        sr = int(a.group(2)) if a.group(2) else None
        ch = a.group(3).strip() if a.group(3) else None
    br = _BR_RX.search(text)
    if codec is None:
        raise AppError("In der Datei wurde keine Audiospur gefunden.")
    return MediaInfo(dur, codec, sr, ch, int(br.group(1)) if br else None)
