"""Einzelfunktionen „Nur taggen“ und „Nur umbenennen/verschieben“ – mit Rückgängig."""
from __future__ import annotations

import shutil
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from . import storage, tagger
from .cover import make_cover
from .errors import AppError
from .textclean import apply_case, apply_cleanup, split_artist_title

MAX_UNDO = 5


def scan_folder(folder: str, recursive: bool = True) -> list[str]:
    p = Path(folder)
    if not p.is_dir():
        raise AppError(f"Der Ordner „{folder}“ existiert nicht.")
    it = p.rglob("*") if recursive else p.glob("*")
    files = [str(f) for f in it if f.is_file() and f.suffix.lower() in tagger.AUDIO_EXTS]
    return sorted(files, key=str.lower)


def context_from_tags(tags: dict[str, str], path: str) -> dict[str, Any]:
    def num(v: str) -> tuple[str, str]:
        parts = (v or "").split("/")
        return parts[0].strip(), (parts[1].strip() if len(parts) > 1 else "")

    n, total = num(tags.get("track", ""))
    d, _ = num(tags.get("disc", ""))
    return {
        "title": tags.get("title") or Path(path).stem,
        "artist": tags.get("artist") or tags.get("albumartist") or "",
        "album": tags.get("album", ""),
        "albumartist": tags.get("albumartist") or tags.get("artist") or "",
        "year": (tags.get("year") or "")[:4],
        "genre": tags.get("genre", ""),
        "track": int(n) if n.isdigit() else "",
        "tracktotal": int(total) if total.isdigit() else "",
        "disc": int(d) if d.isdigit() else "",
        "composer": tags.get("composer", ""),
        "url": tags.get("url", ""),
        "comment": tags.get("comment", ""),
        "video_title": "",
        "channel": "",
        "date": "",
        "duration": "",
        "video_id": "",
    }


def transform_texts(op: str, texts: list[str], settings: dict, case_mode: str | None = None) -> list[Any]:
    rules = settings["tags"].get("cleanup_rules")
    if op == "cleanup":
        return [apply_cleanup(t, rules) for t in texts]
    if op == "case":
        return [apply_case(t, case_mode or settings["tags"].get("case_mode", "title")) for t in texts]
    if op == "split":
        return [list(split_artist_title(t)) for t in texts]
    raise AppError("Unbekannte Aktion")


class ToolSession:
    def __init__(self, backup_root: Path):
        self.backup_root = backup_root
        self._lock = threading.Lock()
        self._tag_batches: list[dict] = []
        self._rename_batches: list[list[tuple[str, str]]] = []

    # ------------------------------------------------------------------ Tags
    def read(self, paths: list[str]) -> list[dict]:
        out = []
        for p in paths:
            try:
                data = tagger.read_tags(p)
                out.append({"path": p, "name": Path(p).name, "ok": True, **data})
            except Exception as exc:
                out.append({"path": p, "name": Path(p).name, "ok": False, "error": str(getattr(exc, "message", exc))})
        return out

    def write(self, items: list[dict], settings: dict) -> dict:
        """items: {path, tags: {feld: wert}, cover: 'keep' | 'remove' | {'file': pfad}}"""
        batch_id = uuid.uuid4().hex[:8]
        bdir = self.backup_root / f"tags-{batch_id}"
        bdir.mkdir(parents=True, exist_ok=True)
        backups: list[tuple[str, str]] = []
        errors = []
        cover_cache: dict[str, bytes] = {}
        tset = settings["tags"]
        for i, item in enumerate(items):
            path = item["path"]
            try:
                bak = bdir / f"{i:04d}{Path(path).suffix}"
                shutil.copy2(path, bak)
                backups.append((path, str(bak)))
                cover_spec = item.get("cover", "keep")
                cover: Any = tagger.KEEP
                if cover_spec == "remove":
                    cover = None
                elif isinstance(cover_spec, dict) and cover_spec.get("file"):
                    f = cover_spec["file"]
                    if f not in cover_cache:
                        cover_cache[f] = make_cover(f, int(tset.get("cover_size", 800)), bool(tset.get("cover_square", True)))
                    cover = cover_cache[f]
                tags = {k: str(v) for k, v in (item.get("tags") or {}).items() if k in tagger.FIELD_KEYS}
                tagger.write_tags(path, tags, cover, tset.get("id3_version", "2.3"), tset.get("encoding", "utf16"))
            except Exception as exc:
                errors.append({"path": path, "error": str(getattr(exc, "message", exc))})
        with self._lock:
            self._tag_batches.append({"dir": str(bdir), "files": backups, "time": time.time()})
            while len(self._tag_batches) > MAX_UNDO:
                old = self._tag_batches.pop(0)
                shutil.rmtree(old["dir"], ignore_errors=True)
        return {"written": len(items) - len(errors), "errors": errors, "undo_available": True}

    def undo_tags(self) -> int:
        with self._lock:
            if not self._tag_batches:
                raise AppError("Es gibt keine Tag-Änderung zum Rückgängigmachen.")
            batch = self._tag_batches.pop()
        restored = 0
        for orig, bak in batch["files"]:
            try:
                shutil.copy2(bak, orig)
                restored += 1
            except OSError:
                pass
        shutil.rmtree(batch["dir"], ignore_errors=True)
        return restored

    @property
    def tag_undo_available(self) -> bool:
        return bool(self._tag_batches)

    # ------------------------------------------------------------------ Umbenennen
    def rename_plan(self, paths: list[str], scheme: str, target_dir: str | None, settings: dict) -> list[dict]:
        plan = []
        reserved: set[str] = set()
        mode = settings["storage"].get("on_conflict", "rename")
        for p in paths:
            src = Path(p)
            try:
                tags = tagger.read_tags(src)["tags"]
            except Exception as exc:
                plan.append({"src": p, "dst": None, "error": str(getattr(exc, "message", exc))})
                continue
            base = Path(target_dir) if target_dir else src.parent
            ctx = context_from_tags(tags, p)
            dst = storage.build_path(base, scheme, ctx, src.suffix.lower(), int(settings["storage"].get("max_path_length", 240)))
            same = str(dst).lower() == str(src).lower()
            final = dst if same else storage.resolve_conflict(dst, mode, reserved)
            if final is not None:
                reserved.add(str(final).lower())
            plan.append(
                {
                    "src": p,
                    "dst": str(final) if final else None,
                    "unchanged": same,
                    "conflict": (not same) and dst.exists(),
                    "skipped": final is None,
                }
            )
        return plan

    def rename_apply(self, paths: list[str], scheme: str, target_dir: str | None, settings: dict) -> dict:
        plan = self.rename_plan(paths, scheme, target_dir, settings)
        moves: list[tuple[str, str]] = []
        errors = []
        overwrite = settings["storage"].get("on_conflict") == "overwrite"
        for item in plan:
            if item.get("error") or item.get("skipped") or item.get("unchanged") or not item.get("dst"):
                continue
            try:
                storage.move_file(Path(item["src"]), Path(item["dst"]), overwrite=overwrite)
                moves.append((item["src"], item["dst"]))
            except OSError as exc:
                errors.append({"path": item["src"], "error": str(exc)})
        with self._lock:
            if moves:
                self._rename_batches.append(moves)
                self._rename_batches = self._rename_batches[-MAX_UNDO:]
        return {"moved": len(moves), "errors": errors, "plan": plan}

    def rename_undo(self) -> int:
        with self._lock:
            if not self._rename_batches:
                raise AppError("Es gibt keine Umbenennung zum Rückgängigmachen.")
            moves = self._rename_batches.pop()
        restored = 0
        for src, dst in reversed(moves):
            try:
                if Path(dst).exists() and not Path(src).exists():
                    storage.move_file(Path(dst), Path(src))
                    restored += 1
            except OSError:
                pass
        return restored
