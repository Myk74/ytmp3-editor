"""Native Datei-Dialoge und Zwischenablage über tkinter (Rückfall, wenn kein pywebview-Fenster läuft)."""
from __future__ import annotations

import threading
from typing import Any, Callable

AUDIO_TYPES = [("Audio/Video", "*.mp3 *.m4a *.mp4 *.aac *.webm *.opus *.ogg *.flac *.wav *.wma *.mka *.mkv"), ("Alle Dateien", "*.*")]
TAG_TYPES = [("Audiodateien", "*.mp3 *.m4a *.opus *.ogg *.flac"), ("Alle Dateien", "*.*")]
IMAGE_TYPES = [("Bilder", "*.jpg *.jpeg *.png *.webp"), ("Alle Dateien", "*.*")]
TEXT_TYPES = [("Trackliste / Cue", "*.cue *.txt"), ("Alle Dateien", "*.*")]
KINDS = {"audio": AUDIO_TYPES, "tag": TAG_TYPES, "image": IMAGE_TYPES, "text": TEXT_TYPES}

_lock = threading.Lock()


def _run_tk(fn: Callable[[Any, Any], Any]) -> Any:
    result: dict[str, Any] = {}

    def target() -> None:
        import tkinter as tk
        from tkinter import filedialog

        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        try:
            result["v"] = fn(filedialog, root)
        except Exception as exc:  # pragma: no cover
            result["e"] = exc
        finally:
            root.destroy()

    with _lock:
        t = threading.Thread(target=target, daemon=True)
        t.start()
        t.join()
    if "e" in result:
        raise result["e"]
    return result.get("v")


def open_files(kind: str = "audio", multiple: bool = True) -> list[str]:
    types = KINDS.get(kind, AUDIO_TYPES)

    def fn(fd: Any, root: Any) -> list[str]:
        if multiple:
            return list(fd.askopenfilenames(parent=root, filetypes=types))
        p = fd.askopenfilename(parent=root, filetypes=types)
        return [p] if p else []

    return [p for p in (_run_tk(fn) or []) if p]


def open_folder() -> str | None:
    return _run_tk(lambda fd, root: fd.askdirectory(parent=root)) or None


def read_clipboard() -> str:
    def fn(_fd: Any, root: Any) -> str:
        try:
            return root.clipboard_get()
        except Exception:
            return ""

    return _run_tk(fn) or ""
