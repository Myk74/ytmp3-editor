"""M4 – Schneiden und Kodieren mit FFmpeg (Fades, Kopieren ohne Neukodierung, ReplayGain)."""
from __future__ import annotations

import re
import threading
from pathlib import Path

from .ffmpeg_util import run_ffmpeg

FORMATS = {
    "mp3": {"ext": ".mp3", "label": "MP3"},
    "m4a": {"ext": ".m4a", "label": "M4A (AAC)"},
    "opus": {"ext": ".opus", "label": "Opus"},
    "flac": {"ext": ".flac", "label": "FLAC"},
}

# Quell-Codec → Zielformat, bei denen ohne Neukodierung geschnitten werden kann
_COPYABLE = {("mp3", "mp3"), ("aac", "m4a"), ("flac", "flac")}


def extension(audio: dict) -> str:
    return FORMATS.get(audio.get("format", "mp3"), FORMATS["mp3"])["ext"]


def encode_args(audio: dict) -> list[str]:
    fmt = audio.get("format", "mp3")
    if fmt == "m4a":
        return ["-c:a", "aac", "-b:a", f"{int(audio.get('m4a_bitrate', 256))}k", "-movflags", "+faststart"]
    if fmt == "opus":
        return ["-c:a", "libopus", "-b:a", f"{int(audio.get('opus_bitrate', 160))}k", "-vbr", "on"]
    if fmt == "flac":
        return ["-c:a", "flac", "-compression_level", "8"]
    if audio.get("mp3_mode") == "cbr":
        return ["-c:a", "libmp3lame", "-b:a", f"{int(audio.get('mp3_cbr_bitrate', 320))}k"]
    return ["-c:a", "libmp3lame", "-q:a", str(int(audio.get("mp3_vbr_quality", 0)))]


def can_copy(src_codec: str | None, audio: dict) -> bool:
    return bool(audio.get("copy_when_possible")) and (src_codec or "", audio.get("format", "mp3")) in _COPYABLE


def cut(
    src: str | Path,
    out: str | Path,
    start: float,
    end: float | None,
    audio: dict,
    src_codec: str | None = None,
    cancel: threading.Event | None = None,
) -> bool:
    """Schneidet [start, end) aus *src*. Gibt True zurück, wenn ohne Neukodierung kopiert wurde."""
    copy = can_copy(src_codec, audio)
    dur = (end - start) if end is not None else None
    args = ["-hide_banner", "-nostdin", "-y", "-v", "error"]
    if start > 0:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(src)]
    if dur is not None:
        args += ["-t", f"{max(0.05, dur):.3f}"]
    args += ["-map", "0:a:0", "-vn", "-sn", "-dn", "-map_metadata", "-1", "-map_chapters", "-1"]
    if copy:
        args += ["-c:a", "copy"]
    else:
        filters = []
        fi = max(0.0, float(audio.get("fade_in_ms", 0))) / 1000
        fo = max(0.0, float(audio.get("fade_out_ms", 0))) / 1000
        if fi > 0:
            filters.append(f"afade=t=in:st=0:d={fi:.3f}")
        if fo > 0 and dur is not None:
            filters.append(f"afade=t=out:st={max(0.0, dur - fo):.3f}:d={fo:.3f}")
        if filters:
            args += ["-af", ",".join(filters)]
        args += encode_args(audio)
    if audio.get("format", "mp3") == "mp3":
        # Xing/LAME-Header mit Encoder-Verzögerung und Padding → lückenlose Wiedergabe
        args += ["-write_xing", "1", "-id3v2_version", "3"]
    args.append(str(out))
    run_ffmpeg(args, cancel=cancel)
    return copy


_GAIN_RX = re.compile(r"track_gain\s*=\s*([-+]?\d+(?:\.\d+)?)\s*dB")
_PEAK_RX = re.compile(r"track_peak\s*=\s*(\d+(?:\.\d+)?)")


def replaygain(path: str | Path, cancel: threading.Event | None = None) -> tuple[float, float] | None:
    """Berechnet ReplayGain (Gain in dB, Peak linear). Das Signal selbst bleibt unverändert."""
    stderr = run_ffmpeg(
        ["-hide_banner", "-nostdin", "-v", "info", "-i", str(path), "-vn", "-af", "replaygain", "-f", "null", "-"],
        cancel=cancel,
    )
    g, p = _GAIN_RX.search(stderr), _PEAK_RX.search(stderr)
    if not g:
        return None
    return float(g.group(1)), float(p.group(1)) if p else 1.0


def make_preview(src: str | Path, out: str | Path, cancel: threading.Event | None = None) -> None:
    """Erzeugt eine im Editor abspielbare Vorschau (für exotische Eingabeformate)."""
    run_ffmpeg(
        ["-hide_banner", "-nostdin", "-y", "-v", "error", "-i", str(src), "-vn", "-c:a", "aac", "-b:a", "160k", str(out)],
        cancel=cancel,
    )
