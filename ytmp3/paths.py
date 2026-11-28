"""Speicherorte für Einstellungen, Profile, Protokolle und temporäre Dateien."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "YTMP3Editor"


def _base(env_var: str, fallback: Path) -> Path:
    override = os.environ.get("YTMP3_HOME")
    if override:
        return Path(override)
    value = os.environ.get(env_var)
    return Path(value) / APP_DIR_NAME if value else fallback / APP_DIR_NAME


def app_data_dir() -> Path:
    """Dauerhafte Daten (Einstellungen, Profile, Verlauf) – %APPDATA%\\YTMP3Editor."""
    p = _base("APPDATA", Path.home() / ".config")
    p.mkdir(parents=True, exist_ok=True)
    return p


def local_data_dir() -> Path:
    """Rechnerlokale Daten (Protokolle, Temp) – %LOCALAPPDATA%\\YTMP3Editor."""
    p = _base("LOCALAPPDATA", Path.home() / ".cache")
    p.mkdir(parents=True, exist_ok=True)
    return p


def profiles_dir() -> Path:
    p = app_data_dir() / "profiles"
    p.mkdir(parents=True, exist_ok=True)
    return p


def logs_dir() -> Path:
    p = local_data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_temp_dir() -> Path:
    return local_data_dir() / "temp"


def default_music_dir() -> Path:
    return Path.home() / "Music" / "YTMP3"


def packages_dir() -> Path:
    """Nachgeladene yt-dlp-Versionen der installierten Programmversion."""
    p = local_data_dir() / "packages"
    p.mkdir(parents=True, exist_ok=True)
    return p


def is_frozen() -> bool:
    """True in der installierten (mit PyInstaller gepackten) Version."""
    return bool(getattr(sys, "frozen", False))


def resource_dir() -> Path:
    """Ordner mit den mitgelieferten Dateien – Quellbaum oder Programmordner der installierten Version."""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def web_dir() -> Path:
    return resource_dir() / "web"
