"""Duplikat-Finder: doppelte und ähnliche Audiodateien in einem Ordner finden.

Vergleicht – ähnlich wie „AntiTwin“ – auf mehreren Ebenen:

* **Gleicher Inhalt** – Prüfsumme über die ganze Datei (Byte-genaue Kopie)
* **Gleiche Audiodaten** – Prüfsumme ohne ID3-/APE-Tags (gleiche MP3, nur andere Tags oder anderes Cover)
* **Ähnlicher Klang** – akustischer Fingerabdruck; erkennt dieselbe Aufnahme auch in anderer Bitrate,
  anderem Format oder mit etwas Stille am Anfang
* **Gleiche Tags** – gleicher Künstler und Titel bei ähnlicher Länge
* **Ähnlicher Dateiname** – z. B. „Titel (1).mp3“, „Titel - Kopie.mp3“, „01 - Titel.mp3“

Gelöscht wird nur, was der Benutzer ausdrücklich auswählt (Papierkorb, Ordner „_Duplikate“ oder endgültig).
"""
from __future__ import annotations

import difflib
import hashlib
import os
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import numpy as np

from .errors import AppError, Cancelled
from .ffmpeg_util import NO_WINDOW, find_ffmpeg
from .paths import container_to_host

MP3_EXTS = {".mp3"}
ALL_EXTS = {".mp3", ".m4a", ".mp4", ".aac", ".opus", ".ogg", ".flac", ".wav", ".wma"}
QUARANTINE_DIR = "_Duplikate"

KIND_LABELS = {
    "content": "Gleicher Inhalt",
    "audio": "Gleiche Audiodaten",
    "sound": "Ähnlicher Klang",
    "tags": "Gleiche Tags",
    "name": "Ähnlicher Dateiname",
}
KIND_TIPS = {
    "content": "Die Dateien sind Byte für Byte identisch",
    "audio": "Die Audiodaten sind identisch – nur Tags oder Cover unterscheiden sich",
    "sound": "Akustischer Fingerabdruck: gleiche Aufnahme, evtl. andere Bitrate oder anderes Format",
    "tags": "Gleicher Künstler und Titel bei ähnlicher Länge",
    "name": "Die Dateinamen sind (fast) gleich",
}
KIND_ORDER = ["content", "audio", "sound", "tags", "name"]
STRONG_KINDS = ("content", "audio", "sound")

PHASES = {
    "scan": "Dateien suchen",
    "read": "Tags und Länge lesen",
    "hash": "Inhalte vergleichen",
    "fingerprint": "Klang analysieren",
    "compare": "Ähnlichkeiten vergleichen",
    "done": "Fertig",
}


@dataclass
class Options:
    recursive: bool = True
    mp3_only: bool = True
    content: bool = True  # gleicher Inhalt / gleiche Audiodaten
    sound: bool = True  # akustischer Vergleich
    tags: bool = True
    names: bool = True
    name_threshold: float = 0.85  # 0..1
    sound_threshold: float = 0.60  # 0..1 (Klangähnlichkeit)
    seconds: float = 120.0  # so viel Audio wird für den Fingerabdruck ausgewertet

    @classmethod
    def from_payload(cls, p: dict[str, Any]) -> "Options":
        o = cls()
        for k in ("recursive", "mp3_only", "content", "sound", "tags", "names"):
            if k in p:
                setattr(o, k, bool(p[k]))
        if p.get("name_threshold") is not None:
            o.name_threshold = min(1.0, max(0.5, float(p["name_threshold"]) / (100 if float(p["name_threshold"]) > 1 else 1)))
        if p.get("sound_threshold") is not None:
            o.sound_threshold = min(1.0, max(0.3, float(p["sound_threshold"]) / (100 if float(p["sound_threshold"]) > 1 else 1)))
        return o


@dataclass
class AudioFile:
    path: str
    rel: str
    size: int
    mtime: float
    duration: float | None = None
    bitrate: int | None = None  # kbit/s
    sample_rate: int | None = None
    artist: str = ""
    title: str = ""
    album: str = ""
    error: str = ""
    sha: str | None = None
    audio_sha: str | None = None
    audio_range: tuple[int, int] | None = None
    fp: np.ndarray | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        p = Path(self.path)
        folder = str(Path(self.rel).parent)
        return {
            "path": self.path,
            "name": p.name,
            "rel": self.rel,
            "folder": "" if folder == "." else folder,
            "size": self.size,
            "mtime": self.mtime,
            "duration": self.duration,
            "bitrate": self.bitrate,
            "sample_rate": self.sample_rate,
            "artist": self.artist,
            "title": self.title,
            "album": self.album,
            "error": self.error,
        }


# ============================================================================ Dateien
def collect_files(folder: str | Path, recursive: bool = True, exts: set[str] = MP3_EXTS) -> list[Path]:
    root = Path(folder)
    if not root.is_dir():
        raise AppError(f"Der Ordner „{folder}“ existiert nicht oder ist nicht erreichbar.")
    out: list[Path] = []
    if recursive:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d != QUARANTINE_DIR and not d.startswith("."))
            out.extend(Path(dirpath) / f for f in filenames if Path(f).suffix.lower() in exts)
    else:
        out = [f for f in root.iterdir() if f.is_file() and f.suffix.lower() in exts]
    return sorted(out, key=lambda p: str(p).lower())


def read_info(af: AudioFile) -> None:
    """Länge, Bitrate und die wichtigsten Tags mit einem einzigen mutagen-Aufruf."""
    try:
        import mutagen

        f = mutagen.File(af.path, easy=True)
    except Exception as exc:  # noqa: BLE001 – defekte Datei: trotzdem anzeigen
        af.error = f"nicht lesbar ({type(exc).__name__})"
        return
    if f is None:
        af.error = "kein unterstütztes Audioformat"
        return
    info = getattr(f, "info", None)
    if info is not None:
        af.duration = float(getattr(info, "length", 0) or 0) or None
        br = getattr(info, "bitrate", 0) or 0
        af.bitrate = int(round(br / 1000)) if br else None
        af.sample_rate = getattr(info, "sample_rate", None)
    tags = getattr(f, "tags", None) or {}

    def first(key: str) -> str:
        try:
            v = tags.get(key)
        except Exception:  # noqa: BLE001
            return ""
        if isinstance(v, list):
            v = v[0] if v else ""
        return str(v or "").strip()

    af.artist = first("artist") or first("albumartist")
    af.title = first("title")
    af.album = first("album")


# ============================================================================ Prüfsummen
def _hash_range(path: str, start: int = 0, end: int | None = None, chunk: int = 1 << 20) -> str:
    h = hashlib.blake2b(digest_size=20)
    with open(path, "rb") as fh:
        fh.seek(start)
        remaining = None if end is None else max(0, end - start)
        while True:
            n = chunk if remaining is None else min(chunk, remaining)
            if n == 0:
                break
            data = fh.read(n)
            if not data:
                break
            h.update(data)
            if remaining is not None:
                remaining -= len(data)
    return h.hexdigest()


def file_hash(path: str) -> str:
    return _hash_range(path)


def _syncsafe(b: bytes) -> int:
    return (b[0] & 0x7F) << 21 | (b[1] & 0x7F) << 14 | (b[2] & 0x7F) << 7 | (b[3] & 0x7F)


def mp3_audio_range(path: str) -> tuple[int, int]:
    """Byte-Bereich der reinen MP3-Audiodaten – ohne ID3v2 (Anfang), APEv2, Lyrics3 und ID3v1 (Ende)."""
    size = os.path.getsize(path)
    start, end = 0, size
    with open(path, "rb") as fh:
        # ID3v2 am Anfang (evtl. mehrere hintereinander)
        while True:
            fh.seek(start)
            head = fh.read(10)
            if len(head) == 10 and head[:3] == b"ID3" and head[3] < 0xFF and all(x < 0x80 for x in head[6:10]):
                start += 10 + _syncsafe(head[6:10]) + (10 if head[5] & 0x10 else 0)
                continue
            break
        # Tags am Ende, in beliebiger Reihenfolge
        changed = True
        while changed and end - start > 128:
            changed = False
            fh.seek(end - 128)
            if fh.read(3) == b"TAG":
                end -= 128
                changed = True
                continue
            if end - start > 32:
                fh.seek(end - 32)
                foot = fh.read(32)
                if foot[:8] == b"APETAGEX":
                    tag_size = int.from_bytes(foot[12:16], "little")
                    flags = int.from_bytes(foot[20:24], "little")
                    end -= tag_size + (32 if flags & 0x80000000 else 0)
                    changed = True
                    continue
            if end - start > 15:
                fh.seek(end - 15)
                tail = fh.read(15)
                if tail[6:] == b"LYRICS200" and tail[:6].isdigit():
                    end -= int(tail[:6]) + 15
                    changed = True
                    continue
            fh.seek(max(start, end - 10))
            foot = fh.read(10)
            if foot[:3] == b"3DI" and all(x < 0x80 for x in foot[6:10]):  # ID3v2-Footer am Ende
                end -= 20 + _syncsafe(foot[6:10])
                changed = True
    return start, max(start, end)


def audio_hash(path: str, rng: tuple[int, int] | None = None) -> str:
    start, end = rng or mp3_audio_range(path)
    return _hash_range(path, start, end)


# ============================================================================ Akustischer Fingerabdruck
FP_SR = 5512
FP_FRAME = 2048  # ≈ 0,37 s
FP_HOP = 256  # ≈ 46 ms je Bitwort
FP_BITS = 32
_EDGES_HZ = np.geomspace(300.0, 2000.0, FP_BITS + 2)  # 33 Bänder → 32 Bits je Frame
_EDGE_BINS = np.round(_EDGES_HZ * FP_FRAME / FP_SR).astype(int)
_BIT_WEIGHTS = (1 << np.arange(FP_BITS, dtype=np.uint64)).astype(np.uint64)
_POPCOUNT = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)


def decode_mono(path: str, seconds: float = 120.0, sr: int = FP_SR) -> np.ndarray:
    """Dekodiert die ersten *seconds* Sekunden (ab dem ersten hörbaren Ton) als Mono-float32."""
    cmd = [
        find_ffmpeg(), "-nostdin", "-hide_banner", "-v", "error", "-i", str(path), "-vn", "-sn", "-dn",
        "-af", "silenceremove=start_periods=1:start_duration=0.05:start_threshold=-50dB",
        "-ac", "1", "-ar", str(sr), "-t", f"{seconds:.1f}", "-f", "f32le", "pipe:1",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=180, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise AppError("Die Datei konnte nicht rechtzeitig dekodiert werden.") from exc
    if proc.returncode != 0 or not proc.stdout:
        raise AppError("Die Datei konnte nicht dekodiert werden.", proc.stderr.decode("utf-8", "replace")[-300:])
    data = proc.stdout[: len(proc.stdout) - len(proc.stdout) % 4]
    return np.frombuffer(data, np.float32)


def fingerprint_samples(x: np.ndarray) -> np.ndarray:
    """32-Bit-Fingerabdruck je Frame (Energie-Differenzen über Frequenz und Zeit, nach Haitsma/Kalker)."""
    if len(x) < FP_FRAME + 2 * FP_HOP:
        return np.zeros(0, np.uint32)
    frames = np.lib.stride_tricks.sliding_window_view(x, FP_FRAME)[::FP_HOP]
    spec = np.abs(np.fft.rfft(frames * np.hanning(FP_FRAME).astype(np.float32), axis=1)) ** 2
    energy = np.add.reduceat(spec, _EDGE_BINS[:-1], axis=1)[:, : FP_BITS + 1].astype(np.float64)
    df = energy[:, :-1] - energy[:, 1:]  # Differenz benachbarter Bänder
    bits = (df[1:] - df[:-1]) > 0  # … und deren Änderung über die Zeit
    return (bits.astype(np.uint64) @ _BIT_WEIGHTS).astype(np.uint32)


def fingerprint(path: str, seconds: float = 120.0) -> np.ndarray:
    return fingerprint_samples(decode_mono(path, seconds))


def compare_fingerprints(a: np.ndarray, b: np.ndarray, max_shift: int = 64, min_overlap: int = 120) -> tuple[float, int]:
    """Kleinste Bitfehlerrate (0 = gleich, ≈0,5 = unabhängig) über Verschiebungen von ±max_shift Frames."""
    if len(a) == 0 or len(b) == 0:
        return 1.0, 0
    need = min(min_overlap, max(20, min(len(a), len(b)) // 2))
    best, best_shift = 1.0, 0
    for s in range(-max_shift, max_shift + 1):
        if s >= 0:
            x, y = a[s:], b
        else:
            x, y = a, b[-s:]
        n = min(len(x), len(y))
        if n < need:
            continue
        diff = np.bitwise_xor(x[:n], y[:n])
        ber = float(_POPCOUNT[diff.view(np.uint8)].sum()) / (n * FP_BITS)
        if ber < best:
            best, best_shift = ber, s
    return best, best_shift


def sound_similarity(ber: float) -> float:
    """Bitfehlerrate → Ähnlichkeit 0..1 (0,5 = Zufall → 0 %, 0 = identisch → 100 %)."""
    return float(min(1.0, max(0.0, 1.0 - ber / 0.5)))


# ============================================================================ Namen und Tags
_JUNK = re.compile(
    r"[\(\[\{][^\)\]\}]*\b(official|offizielles?|video|audio|lyrics?|lyric video|hd|hq|4k|visualizer|music video|clip)\b[^\)\]\}]*[\)\]\}]",
    re.I,
)
_COPY = re.compile(r"(\s*[-_]?\s*(kopie|copy|duplikat|duplicate)(\s*\(?\d+\)?)?|\s*\(\d{1,3}\)|\s*\[\d{1,3}\])\s*$", re.I)
_TRACKNO = re.compile(r"^\s*(cd\s*\d+\s*[-_.]?\s*)?\d{1,3}\s*([-_.)]|\s)\s*", re.I)
_BITRATE = re.compile(r"\b\d{2,3}\s?(kbps|kbit|kb/s|k)\b", re.I)


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return s.lower().replace("ß", "ss")


def has_copy_marker(stem: str) -> bool:
    return bool(_COPY.search(stem))


def normalize_name(stem: str) -> tuple[str, tuple[str, ...]]:
    """Vereinheitlichter Dateiname und die darin enthaltenen Zahlen (z. B. „Teil 2“ ≠ „Teil 3“)."""
    s = stem
    for _ in range(3):  # „Titel (1) - Kopie“
        s2 = _COPY.sub("", s)
        if s2 == s:
            break
        s = s2
    s = _JUNK.sub(" ", s)
    s = _TRACKNO.sub("", s, count=1) if not re.fullmatch(r"\s*\d+\s*", s) else s
    s = _BITRATE.sub(" ", s)
    s = _fold(s).replace("&", " and ").replace(" und ", " and ")
    s = re.sub(r"\b(feat|ft|featuring)\b\.?", "feat", s)
    s = re.sub(r"[^0-9a-z]+", " ", s).strip()
    return s, tuple(re.findall(r"\d+", s))


def normalize_tag(s: str) -> str:
    s = _JUNK.sub(" ", s or "")
    s = _fold(s).replace("&", " and ")
    s = re.sub(r"\b(feat|ft|featuring)\b.*$", "", s)
    return re.sub(r"[^0-9a-z]+", " ", s).strip()


def name_similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    if sm.real_quick_ratio() < 0.5 or sm.quick_ratio() < 0.5:
        return 0.0
    return sm.ratio()


def _close_durations(a: float | None, b: float | None, tol: float) -> bool:
    if a is None or b is None:
        return True
    return abs(a - b) <= tol


# ============================================================================ Vergleich
class _UnionFind:
    def __init__(self, n: int):
        self.p = list(range(n))

    def find(self, i: int) -> int:
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


Progress = Callable[[str, int, int], None]


def _keep_score(af: AudioFile) -> tuple:
    """Welche Datei einer Gruppe sollte man behalten? Höhere Qualität, vollständige Tags, kein „(1)“/„Kopie“."""
    tag_count = sum(1 for v in (af.artist, af.title, af.album) if v)
    return (
        0 if af.error else 1,
        af.bitrate or 0,
        af.sample_rate or 0,
        tag_count,
        0 if has_copy_marker(Path(af.path).stem) else 1,
        af.size,
        -af.mtime,
        -len(af.path),
    )


def find_duplicates(
    files: list[AudioFile],
    opts: Options,
    progress: Progress | None = None,
    cancel: threading.Event | None = None,
    fp_cache: dict | None = None,
    workers: int | None = None,
) -> list[dict[str, Any]]:
    """Vergleicht die Dateien und liefert Gruppen zusammengehöriger Dateien."""
    n = len(files)
    edges: dict[tuple[int, int], dict[str, float]] = {}

    def link(i: int, j: int, kind: str, score: float) -> None:
        key = (min(i, j), max(i, j))
        d = edges.setdefault(key, {})
        d[kind] = max(d.get(kind, 0.0), score)

    def check() -> None:
        if cancel is not None and cancel.is_set():
            raise Cancelled()

    def report(phase: str, done: int, total: int) -> None:
        if progress:
            progress(phase, done, total)

    # ---------------------------------------------------------------- Inhalt
    if opts.content:
        by_size: dict[int, list[int]] = {}
        for i, f in enumerate(files):
            by_size.setdefault(f.size, []).append(i)
        todo = [i for idx in by_size.values() if len(idx) > 1 for i in idx]
        mp3s = [i for i, f in enumerate(files) if f.path.lower().endswith(".mp3") and not f.error]
        for i in mp3s:
            try:
                files[i].audio_range = mp3_audio_range(files[i].path)
            except OSError:
                files[i].audio_range = None
        by_audio_len: dict[int, list[int]] = {}
        for i in mp3s:
            r = files[i].audio_range
            if r and r[1] > r[0]:
                by_audio_len.setdefault(r[1] - r[0], []).append(i)
        todo_audio = [i for idx in by_audio_len.values() if len(idx) > 1 for i in idx]
        total = len(todo) + len(todo_audio)
        done = 0
        report("hash", 0, total)
        for i in todo:
            check()
            try:
                files[i].sha = file_hash(files[i].path)
            except OSError:
                pass
            done += 1
            report("hash", done, total)
        for i in todo_audio:
            check()
            try:
                files[i].audio_sha = audio_hash(files[i].path, files[i].audio_range)
            except OSError:
                pass
            done += 1
            report("hash", done, total)
        groups: dict[str, list[int]] = {}
        for i in todo:
            if files[i].sha:
                groups.setdefault(files[i].sha, []).append(i)
        for idx in groups.values():
            for j in idx[1:]:
                link(idx[0], j, "content", 1.0)
        agroups: dict[str, list[int]] = {}
        for i in todo_audio:
            if files[i].audio_sha:
                agroups.setdefault(files[i].audio_sha, []).append(i)
        for idx in agroups.values():
            for a in range(len(idx)):
                for b in range(a + 1, len(idx)):
                    i, j = idx[a], idx[b]
                    if not (files[i].sha and files[i].sha == files[j].sha):
                        link(i, j, "audio", 1.0)

    # ---------------------------------------------------------------- Tags
    if opts.tags:
        by_tag: dict[tuple[str, str], list[int]] = {}
        for i, f in enumerate(files):
            a, t = normalize_tag(f.artist), normalize_tag(f.title)
            if a and t:
                by_tag.setdefault((a, t), []).append(i)
        for idx in by_tag.values():
            for a in range(len(idx)):
                for b in range(a + 1, len(idx)):
                    i, j = idx[a], idx[b]
                    if _close_durations(files[i].duration, files[j].duration, 5.0):
                        link(i, j, "tags", 1.0)

    # ---------------------------------------------------------------- Dateinamen
    if opts.names:
        norm = [normalize_name(Path(f.path).stem) for f in files]
        index: dict[str, list[int]] = {}
        for i, (s, _nums) in enumerate(norm):
            for tok in set(s.split()):
                if len(tok) >= 2 and not tok.isdigit():
                    index.setdefault(tok, []).append(i)
        common = max(40, n // 20)
        seen: set[tuple[int, int]] = set()
        exact: dict[str, list[int]] = {}
        for i, (s, _nums) in enumerate(norm):
            if s:
                exact.setdefault(s, []).append(i)
        for idx in exact.values():
            for a in range(len(idx)):
                for b in range(a + 1, len(idx)):
                    i, j = idx[a], idx[b]
                    seen.add((i, j))
                    if _close_durations(files[i].duration, files[j].duration, 30.0):
                        link(i, j, "name", 1.0)
        for tok, idx in index.items():
            check()
            if len(idx) > common:
                continue
            for a in range(len(idx)):
                for b in range(a + 1, len(idx)):
                    i, j = idx[a], idx[b]
                    if (i, j) in seen:
                        continue
                    seen.add((i, j))
                    (si, ni), (sj, nj) = norm[i], norm[j]
                    if ni != nj:
                        continue
                    r = name_similarity(si, sj)
                    if r >= opts.name_threshold and _close_durations(files[i].duration, files[j].duration, 10.0):
                        link(i, j, "name", r)

    # ---------------------------------------------------------------- Klang
    if opts.sound:
        cand = [i for i, f in enumerate(files) if not f.error and f.duration]
        total = len(cand)
        report("fingerprint", 0, total)
        cache = fp_cache if fp_cache is not None else {}
        lock = threading.Lock()
        done = [0]

        def work(i: int) -> None:
            if cancel is not None and cancel.is_set():
                return
            f = files[i]
            key = (f.path, f.size, f.mtime, opts.seconds)
            fp = cache.get(key)
            if fp is None:
                try:
                    fp = fingerprint(f.path, opts.seconds)
                except Exception:  # noqa: BLE001 – Datei lässt sich nicht dekodieren
                    fp = np.zeros(0, np.uint32)
                cache[key] = fp
            f.fp = fp
            with lock:
                done[0] += 1
                report("fingerprint", done[0], total)

        nworkers = workers or max(2, min(6, (os.cpu_count() or 2)))
        with ThreadPoolExecutor(max_workers=nworkers) as pool:
            list(pool.map(work, cand))
        check()
        order = sorted(cand, key=lambda i: files[i].duration or 0)
        pairs: list[tuple[int, int]] = []
        for a in range(len(order)):
            i = order[a]
            di = files[i].duration or 0
            for b in range(a + 1, len(order)):
                j = order[b]
                dj = files[j].duration or 0
                if dj - di > max(8.0, 0.06 * di):
                    break
                pairs.append((i, j))
        report("compare", 0, len(pairs))
        for k, (i, j) in enumerate(pairs):
            if k % 50 == 0:
                check()
                report("compare", k, len(pairs))
            key = (min(i, j), max(i, j))
            if edges.get(key, {}).get("content") or edges.get(key, {}).get("audio"):
                continue  # schon als identisch erkannt
            fi, fj = files[i].fp, files[j].fp
            if fi is None or fj is None or len(fi) == 0 or len(fj) == 0:
                continue
            ber, _shift = compare_fingerprints(fi, fj)
            sim = sound_similarity(ber)
            if sim >= opts.sound_threshold:
                link(i, j, "sound", sim)
        report("compare", len(pairs), len(pairs))

    # ---------------------------------------------------------------- Gruppen
    uf = _UnionFind(n)
    for i, j in edges:
        uf.union(i, j)
    members: dict[int, list[int]] = {}
    for i, j in edges:
        r = uf.find(i)
        members.setdefault(r, [])
    for i in range(n):
        r = uf.find(i)
        if r in members:
            members[r].append(i)

    out: list[dict[str, Any]] = []
    for root, idx in members.items():
        if len(idx) < 2:
            continue
        idx_set = set(idx)
        kinds: dict[str, float] = {}
        links = []
        for (i, j), d in edges.items():
            if i in idx_set:
                for k, v in d.items():
                    kinds[k] = max(kinds.get(k, 0.0), v)
                links.append({"a": idx.index(i), "b": idx.index(j), "kinds": {k: round(v * 100) for k, v in d.items()}})
        best_local = max(range(len(idx)), key=lambda k: _keep_score(files[idx[k]]))
        # „Sicher gleich“: über Inhalt/Audiodaten/Klang mit der empfohlenen Datei verbunden.
        # Nur diese Dateien schlägt „Vorschlag markieren“ zum Entfernen vor; reine Tag-/Namenstreffer
        # (z. B. Live-Version mit gleichen Tags) entscheidet der Benutzer selbst.
        strong_adj: dict[int, set[int]] = {}
        for (i, j), d in edges.items():
            if i in idx_set and any(k in d for k in STRONG_KINDS):
                strong_adj.setdefault(i, set()).add(j)
                strong_adj.setdefault(j, set()).add(i)
        reach = {idx[best_local]}
        stack = [idx[best_local]]
        while stack:
            for nb in strong_adj.get(stack.pop(), ()):
                if nb not in reach:
                    reach.add(nb)
                    stack.append(nb)
        file_dicts = []
        for i in idx:
            fd = files[i].to_dict()
            fd["strong"] = i in reach and len(reach) > 1
            file_dicts.append(fd)
        reasons = [
            {"kind": k, "label": KIND_LABELS[k], "tip": KIND_TIPS[k], "score": round(kinds[k] * 100)}
            for k in KIND_ORDER if k in kinds
        ]
        strength = KIND_ORDER.index(reasons[0]["kind"]) if reasons else 9
        out.append({
            "files": file_dicts,
            "reasons": reasons,
            "links": links,
            "keep": best_local,
            "_sort": (strength, -max(kinds.values(), default=0), files[idx[0]].path.lower()),
        })
    out.sort(key=lambda g: g["_sort"])
    for k, g in enumerate(out):
        g.pop("_sort")
        g["id"] = k + 1
    return out


def scan(
    folder: str | Path,
    opts: Options,
    progress: Progress | None = None,
    cancel: threading.Event | None = None,
    fp_cache: dict | None = None,
) -> dict[str, Any]:
    """Komplettlauf: Dateien suchen → lesen → vergleichen."""
    root = Path(folder)
    if progress:
        progress("scan", 0, 0)
    paths = collect_files(root, opts.recursive, MP3_EXTS if opts.mp3_only else ALL_EXTS)
    files: list[AudioFile] = []
    for k, p in enumerate(paths):
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        try:
            st = p.stat()
        except OSError:
            continue
        try:
            rel = str(p.relative_to(root))
        except ValueError:
            rel = p.name
        af = AudioFile(str(p), rel, st.st_size, st.st_mtime)
        read_info(af)
        files.append(af)
        if progress and (k % 10 == 0 or k == len(paths) - 1):
            progress("read", k + 1, len(paths))
    groups = find_duplicates(files, opts, progress, cancel, fp_cache)
    dup_files = sum(len(g["files"]) for g in groups)
    return {
        "folder": str(root),
        "folder_display": container_to_host(str(root)),
        "scanned": len(files),
        "groups": groups,
        "group_count": len(groups),
        "file_count": dup_files,
        "reclaimable": sum(sum(f["size"] for k, f in enumerate(g["files"]) if k != g["keep"]) for g in groups),
    }


# ============================================================================ Löschen
def in_container() -> bool:
    return os.environ.get("YTMP3_CONTAINER") == "1" or Path("/.dockerenv").exists()


def trash_available() -> bool:
    if in_container():
        return False
    try:
        import send2trash  # noqa: F401
    except ImportError:
        return False
    return True


def delete_modes() -> list[dict[str, str]]:
    modes = []
    if trash_available():
        modes.append({"id": "trash", "label": "In den Papierkorb", "tip": "Kann über den Papierkorb wiederhergestellt werden"})
    modes.append({"id": "quarantine", "label": f"Nach „{QUARANTINE_DIR}“ verschieben", "tip": f"Verschiebt die Dateien in den Unterordner „{QUARANTINE_DIR}“ des gewählten Ordners – mit Rückgängig"})
    modes.append({"id": "delete", "label": "Endgültig löschen", "tip": "Kann nicht rückgängig gemacht werden"})
    return modes


def _unique(p: Path) -> Path:
    if not p.exists():
        return p
    k = 2
    while True:
        cand = p.with_name(f"{p.stem} ({k}){p.suffix}")
        if not cand.exists():
            return cand
        k += 1


class DuplicateFinder:
    """Hält den Zustand einer Suche (Hintergrund-Thread), das Ergebnis und die Rückgängig-Liste."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread: threading.Thread | None = None
        self._fp_cache: dict = {}
        self._undo: list[list[tuple[str, str]]] = []
        self.state: dict[str, Any] = self._idle()

    @staticmethod
    def _idle() -> dict[str, Any]:
        return {"running": False, "phase": "", "phase_label": "", "done": 0, "total": 0, "result": None, "error": None, "started": None, "finished": None}

    # ------------------------------------------------------------------ Suche
    def start(self, folder: str, opts: Options) -> dict[str, Any]:
        folder = (folder or "").strip().strip('"')
        if not folder:
            raise AppError("Bitte einen Ordner angeben.")
        if not Path(folder).is_dir():
            raise AppError(f"Der Ordner „{container_to_host(folder) or folder}“ existiert nicht oder ist nicht erreichbar.")
        if not (opts.content or opts.sound or opts.tags or opts.names):
            raise AppError("Bitte mindestens eine Vergleichsart auswählen.")
        with self._lock:
            if self.state["running"]:
                raise AppError("Es läuft bereits eine Suche.")
            self._cancel.clear()
            self.state = {**self._idle(), "running": True, "phase": "scan", "phase_label": PHASES["scan"], "folder": folder, "folder_display": container_to_host(folder), "started": time.time()}
            self._thread = threading.Thread(target=self._run, args=(folder, opts), daemon=True)
            self._thread.start()
        return self.status()

    def _progress(self, phase: str, done: int, total: int) -> None:
        self.state.update({"phase": phase, "phase_label": PHASES.get(phase, phase), "done": done, "total": total})

    def _run(self, folder: str, opts: Options) -> None:
        try:
            res = scan(folder, opts, self._progress, self._cancel, self._fp_cache)
            self.state.update({"running": False, "phase": "done", "phase_label": PHASES["done"], "result": res, "finished": time.time()})
        except Cancelled:
            self.state.update({"running": False, "phase": "", "phase_label": "Abgebrochen", "error": None, "cancelled": True, "finished": time.time()})
        except AppError as exc:
            self.state.update({"running": False, "error": exc.message, "finished": time.time()})
        except Exception as exc:  # noqa: BLE001
            self.state.update({"running": False, "error": f"Unerwarteter Fehler: {exc}", "finished": time.time()})

    def cancel(self) -> None:
        self._cancel.set()

    def status(self) -> dict[str, Any]:
        s = dict(self.state)
        s["undo_available"] = bool(self._undo)
        s["delete_modes"] = delete_modes()
        return s

    # ------------------------------------------------------------------ Zugriff nur auf gefundene Dateien
    def known_paths(self) -> set[str]:
        res = self.state.get("result") or {}
        return {f["path"] for g in res.get("groups", []) for f in g["files"]}

    def is_known(self, path: str) -> bool:
        return path in self.known_paths()

    # ------------------------------------------------------------------ Löschen
    def delete(self, paths: list[str], mode: str) -> dict[str, Any]:
        if self.state.get("running"):
            raise AppError("Bitte warten, bis die Suche beendet ist.")
        if mode not in {m["id"] for m in delete_modes()}:
            raise AppError("Diese Löschart ist hier nicht verfügbar.")
        known = self.known_paths()
        paths = [p for p in dict.fromkeys(paths or []) if p]
        if not paths:
            raise AppError("Keine Dateien ausgewählt.")
        unknown = [p for p in paths if p not in known]
        if unknown:
            raise AppError("Es können nur Dateien aus dem aktuellen Suchergebnis gelöscht werden.", unknown[0])
        res = self.state["result"]
        # Sicherheitsnetz: aus keiner Gruppe dürfen alle Dateien gelöscht werden
        chosen = set(paths)
        for g in res["groups"]:
            if all(f["path"] in chosen for f in g["files"]):
                raise AppError(
                    "Aus einer Gruppe wären alle Dateien gelöscht worden – mindestens eine muss erhalten bleiben.",
                    g["files"][0]["name"],
                )
        root = Path(res["folder"])
        removed: list[str] = []
        errors: list[dict[str, str]] = []
        batch: list[tuple[str, str]] = []
        for p in paths:
            src = Path(p)
            try:
                if not src.exists():
                    removed.append(p)
                    continue
                if mode == "trash":
                    from send2trash import send2trash

                    send2trash(str(src))
                elif mode == "quarantine":
                    try:
                        rel = src.relative_to(root)
                    except ValueError:
                        rel = Path(src.name)
                    dst = _unique(root / QUARANTINE_DIR / rel)
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(src), str(dst))
                    batch.append((str(src), str(dst)))
                else:
                    src.unlink()
                removed.append(p)
            except Exception as exc:  # noqa: BLE001
                errors.append({"path": p, "error": str(exc)})
        if batch:
            self._undo.append(batch)
            self._undo = self._undo[-5:]
        self._drop(set(removed))
        return {"removed": len(removed), "errors": errors, "mode": mode, "status": self.status()}

    def _drop(self, gone: set[str]) -> None:
        res = self.state.get("result")
        if not res or not gone:
            return
        groups = []
        for g in res["groups"]:
            keep_path = g["files"][g["keep"]]["path"]
            files = [f for f in g["files"] if f["path"] not in gone]
            if len(files) < 2:
                continue
            paths = [f["path"] for f in files]
            if keep_path not in paths:  # empfohlene Datei wurde entfernt → keine automatischen Vorschläge mehr
                files = [{**f, "strong": False} for f in files]
            g = {**g, "files": files, "keep": paths.index(keep_path) if keep_path in paths else 0}
            g["links"] = []  # Indizes stimmen nicht mehr
            groups.append(g)
        res["groups"] = groups
        res["group_count"] = len(groups)
        res["file_count"] = sum(len(g["files"]) for g in groups)
        res["reclaimable"] = sum(sum(f["size"] for k, f in enumerate(g["files"]) if k != g["keep"]) for g in groups)

    def undo(self) -> dict[str, Any]:
        if not self._undo:
            raise AppError("Es gibt nichts rückgängig zu machen.")
        batch = self._undo.pop()
        restored = 0
        errors = []
        for src, dst in reversed(batch):
            try:
                target = Path(src)
                if target.exists():
                    target = _unique(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(dst, str(target))
                restored += 1
            except Exception as exc:  # noqa: BLE001
                errors.append({"path": src, "error": str(exc)})
        return {"restored": restored, "errors": errors, "status": self.status()}
