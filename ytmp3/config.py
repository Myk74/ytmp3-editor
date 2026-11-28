"""Einstellungen und Profile (JSON im Benutzerprofil)."""
from __future__ import annotations

import copy
import json
import re
import threading
from pathlib import Path
from typing import Any

from .paths import app_data_dir, default_music_dir, profiles_dir

DEFAULT_CLEANUP_RULES = [
    "(Official Music Video)",
    "(Official Video)",
    "(Official Audio)",
    "(Official Lyric Video)",
    "[Official Video]",
    "[Official Audio]",
    "(Lyric Video)",
    "(Lyrics)",
    "(Visualizer)",
    "(Audio)",
    "(Full Album)",
    "[Full Album]",
    "Full Album",
    "[HD]",
    "[HQ]",
    "(HD)",
    "(HQ)",
    "[4K]",
]

DEFAULT_SETTINGS: dict[str, Any] = {
    "storage": {
        "target_dir": str(default_music_dir()),
        "naming_scheme": "{Albumkünstler}/{Album}/{Nr:02} - {Titel}",
        "download_scheme": "{Kanal}/{Videotitel}",
        "on_conflict": "rename",  # rename | overwrite | skip
        "temp_dir": "",
        "keep_original_days": 7,
        "write_m3u": False,
        "write_cue": False,
        "max_path_length": 240,
    },
    "audio": {
        "format": "mp3",  # mp3 | m4a | opus | flac
        "mp3_mode": "vbr",  # vbr | cbr
        "mp3_vbr_quality": 0,
        "mp3_cbr_bitrate": 320,
        "m4a_bitrate": 256,
        "opus_bitrate": 160,
        "fade_in_ms": 10,
        "fade_out_ms": 10,
        "trim_silence": False,
        "trim_threshold_db": -50,
        "replaygain": False,
        "copy_when_possible": True,
    },
    "detection": {
        "silence_threshold_db": -40,
        "silence_min_duration": 0.5,
        "search_window": 10,
        "confidence_threshold": 80,
        "min_track_length": 20,
        "use_comments": True,
        "learn_from_corrections": False,
        # Stufe 3 – KI: „lokal“ = nur lokale Segmentierung, „cloud“ = zusätzlich Textauswertung mit Claude
        "ai_enabled": True,
        "ai_mode": "local",
        "ai_segmentation": True,
        "ai_model": "claude-opus-5-5",
        "ai_cloud_consent": False,
        "ai_consent_date": "",
        "ai_send_comments": True,
    },
    "tags": {
        "id3_version": "2.3",
        "encoding": "utf16",
        "fields": {
            "title": True,
            "artist": True,
            "album": True,
            "albumartist": True,
            "track": True,
            "year": True,
            "genre": True,
            "comment": True,
            "cover": True,
            "url": True,
            "composer": False,
            "disc": False,
            "bpm": False,
        },
        "templates": {
            "title": "{Titel}",
            "artist": "{Künstler}",
            "album": "{Album}",
            "albumartist": "{Albumkünstler}",
            "track": "{Nr}/{Gesamt}",
            "year": "{Jahr}",
            "genre": "{Genre}",
            "comment": "Quelle: {URL}",
            "url": "{URL}",
            "composer": "{Komponist}",
            "disc": "{Disc}",
            "bpm": "",
        },
        "cleanup_rules": list(DEFAULT_CLEANUP_RULES),
        "case_mode": "none",  # none | title | sentence | lower | upper
        "split_artist_title": True,
        "cover_size": 800,
        "cover_square": True,
    },
    "metadata": {
        "musicbrainz": False,
        "musicbrainz_min_score": 90,
        "musicbrainz_cover": False,
        "musicbrainz_contact": "",
    },
    "general": {
        "language": "de",
        "theme": "auto",  # auto | dark | light
        "animations": True,
        "auto_update_ytdlp": True,
        "last_update_check": 0,
        "legal_accepted": False,
        "always_review": False,
        "default_mode": "auto",
        "ffmpeg_path": "",
        "active_profile": "Album",
    },
}

# Diese Einstellungen gehören zum Rechner/Benutzer und werden von Profilen nicht verändert.
PROFILE_EXCLUDE = {
    ("storage", "target_dir"),
    ("storage", "temp_dir"),
    ("general",),
    # Zustimmung zur Cloud-Nutzung ist eine persönliche Entscheidung, kein Profilwert
    ("detection", "ai_mode"),
    ("detection", "ai_cloud_consent"),
    ("detection", "ai_consent_date"),
    ("metadata", "musicbrainz_contact"),
}

BUILTIN_PROFILES: dict[str, dict[str, Any]] = {
    "Album": {},
    "DJ-Mix": {
        "storage": {"naming_scheme": "{Albumkünstler}/{Album}/{Nr:02} - {Künstler} - {Titel}"},
        "audio": {"fade_in_ms": 30, "fade_out_ms": 30},
        "detection": {
            "silence_threshold_db": -50,
            "silence_min_duration": 0.3,
            "search_window": 15,
            "confidence_threshold": 70,
        },
    },
    "Hörbuch": {
        "storage": {"naming_scheme": "{Albumkünstler}/{Album}/{Nr:03} - {Titel}"},
        "audio": {"mp3_mode": "cbr", "mp3_cbr_bitrate": 128, "trim_silence": True},
        "detection": {"silence_threshold_db": -45, "silence_min_duration": 1.5, "min_track_length": 60},
        "tags": {"templates": {"genre": "Hörbuch"}, "fields": {"genre": True}},
    },
}


def deep_merge(base: dict, override: dict) -> dict:
    """Gibt eine Kopie von *base* zurück, in die *override* rekursiv eingemischt ist."""
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _strip_excluded(data: dict) -> dict:
    data = copy.deepcopy(data)
    for path in PROFILE_EXCLUDE:
        node = data
        for part in path[:-1]:
            node = node.get(part, {}) if isinstance(node, dict) else {}
        if isinstance(node, dict):
            node.pop(path[-1], None)
    return data


_PROFILE_NAME_RX = re.compile(r"[^\w\- äöüÄÖÜß]+")


def safe_profile_name(name: str) -> str:
    cleaned = _PROFILE_NAME_RX.sub("", (name or "").strip())[:60].strip()
    if not cleaned:
        raise ValueError("Ungültiger Profilname")
    return cleaned


class SettingsStore:
    """Thread-sichere Verwaltung der Einstellungen inkl. Profile."""

    def __init__(self, path: Path | None = None, profile_dir: Path | None = None):
        self.path = path or (app_data_dir() / "settings.json")
        self.profile_dir = profile_dir or profiles_dir()
        self._lock = threading.RLock()
        self._data = self._load()
        self._ensure_builtin_profiles()

    # ---------------------------------------------------------------- Laden/Speichern
    def _load(self) -> dict:
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
                return deep_merge(DEFAULT_SETTINGS, stored)
            except (OSError, json.JSONDecodeError):
                backup = self.path.with_suffix(".defekt.json")
                try:
                    self.path.replace(backup)
                except OSError:
                    pass
        return copy.deepcopy(DEFAULT_SETTINGS)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def get(self) -> dict:
        with self._lock:
            return copy.deepcopy(self._data)

    def section(self, name: str) -> dict:
        with self._lock:
            return copy.deepcopy(self._data.get(name, {}))

    def update(self, partial: dict) -> dict:
        with self._lock:
            self._data = deep_merge(self._data, partial or {})
            # Listen (z. B. Bereinigungsregeln) werden komplett ersetzt – deep_merge tut das bereits.
            self._save()
            return copy.deepcopy(self._data)

    def reset(self) -> dict:
        with self._lock:
            keep = {
                "storage": {
                    "target_dir": self._data["storage"]["target_dir"],
                    "temp_dir": self._data["storage"]["temp_dir"],
                },
                "general": {"legal_accepted": self._data["general"].get("legal_accepted", False)},
            }
            self._data = deep_merge(DEFAULT_SETTINGS, keep)
            self._save()
            return copy.deepcopy(self._data)

    # ---------------------------------------------------------------- Profile
    def _profile_path(self, name: str) -> Path:
        return self.profile_dir / f"{safe_profile_name(name)}.json"

    def _ensure_builtin_profiles(self) -> None:
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        for name, overrides in BUILTIN_PROFILES.items():
            p = self._profile_path(name)
            if not p.exists():
                full = _strip_excluded(deep_merge(DEFAULT_SETTINGS, overrides))
                p.write_text(json.dumps(full, indent=2, ensure_ascii=False), encoding="utf-8")

    def list_profiles(self) -> list[dict]:
        out = []
        for p in sorted(self.profile_dir.glob("*.json")):
            out.append({"name": p.stem, "builtin": p.stem in BUILTIN_PROFILES})
        return out

    def save_profile(self, name: str) -> str:
        name = safe_profile_name(name)
        with self._lock:
            data = _strip_excluded(self._data)
            self._profile_path(name).write_text(
                json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            self._data["general"]["active_profile"] = name
            self._save()
        return name

    def load_profile(self, name: str) -> dict:
        p = self._profile_path(name)
        if not p.exists():
            raise FileNotFoundError(f"Profil „{name}“ nicht gefunden")
        profile = _strip_excluded(json.loads(p.read_text(encoding="utf-8")))
        with self._lock:
            self._data = deep_merge(self._data, profile)
            self._data["general"]["active_profile"] = p.stem
            self._save()
            return copy.deepcopy(self._data)

    def delete_profile(self, name: str) -> None:
        p = self._profile_path(name)
        if p.exists():
            p.unlink()
