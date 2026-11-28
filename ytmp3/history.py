"""Verlauf verarbeiteter URLs – für die Duplikaterkennung."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .paths import app_data_dir

_YT_ID = re.compile(r"^[\w-]{11}$")


def media_key(url: str) -> str:
    """Normalisiert eine URL; bei YouTube die Video-ID."""
    url = (url or "").strip()
    try:
        u = urlparse(url)
    except ValueError:
        return url.lower()
    host = (u.hostname or "").lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
        if _YT_ID.match(vid):
            return f"youtube:{vid}"
    if host.endswith("youtube.com"):
        q = parse_qs(u.query)
        if "v" in q and _YT_ID.match(q["v"][0]):
            return f"youtube:{q['v'][0]}"
        m = re.match(r"^/(?:shorts|live|embed)/([\w-]{11})", u.path)
        if m:
            return f"youtube:{m.group(1)}"
    return f"{host}{u.path}".rstrip("/").lower() + (f"?{u.query}" if u.query else "")


class History:
    def __init__(self, path: Path | None = None):
        self.path = path or (app_data_dir() / "history.json")
        self._lock = threading.Lock()
        self._items: list[dict] = []
        if self.path.exists():
            try:
                self._items = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                self._items = []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._items, indent=1, ensure_ascii=False), encoding="utf-8")

    def find(self, url: str) -> dict | None:
        key = media_key(url)
        with self._lock:
            for item in reversed(self._items):
                if item.get("key") == key:
                    return dict(item)
        return None

    def add(self, url: str, title: str, folder: str, files: int, job_id: str) -> None:
        with self._lock:
            self._items.append(
                {
                    "key": media_key(url),
                    "url": url,
                    "title": title,
                    "folder": folder,
                    "files": files,
                    "job_id": job_id,
                    "date": time.time(),
                }
            )
            self._items = self._items[-2000:]
            self._save()

    def list(self) -> list[dict]:
        with self._lock:
            return list(reversed(self._items))

    def remove(self, index_from_newest: int) -> None:
        with self._lock:
            idx = len(self._items) - 1 - index_from_newest
            if 0 <= idx < len(self._items):
                self._items.pop(idx)
                self._save()

    def clear(self) -> None:
        with self._lock:
            self._items = []
            self._save()
