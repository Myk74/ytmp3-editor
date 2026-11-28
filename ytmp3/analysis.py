"""M3 – Signalanalyse: Wellenform, Stille, Übergänge und Schnittpunkte mit Konfidenz.

Das Audio wird einmal mit FFmpeg als 16-kHz-Mono dekodiert und blockweise ausgewertet,
so dass auch 60-Minuten-Dateien in wenigen Sekunden analysiert sind.
"""
from __future__ import annotations

import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .errors import AppError, Cancelled
from .ffmpeg_util import NO_WINDOW, find_ffmpeg

SR = 16000
HOP = 512
FRAME = 1024
FPS = SR / HOP  # 31.25 Analyse-Frames pro Sekunde
FLOOR_DB = -90.0

# Vorab-Vertrauen je Quelle, wenn die Audioanalyse nichts Eindeutiges findet
PRIORS = {
    "cue": 95,
    "chapters": 85,
    "description": 75,
    "text": 75,
    "comment": 70,
    "durations": 60,
    "manual": 90,
    "ai": 65,
    "musicbrainz": 60,
    "audio": 40,
    "none": 40,
}
ACCURATE_SOURCES = {"cue", "chapters", "manual"}


def _band_indices() -> np.ndarray:
    freqs = np.fft.rfftfreq(FRAME, 1 / SR)
    edges = np.geomspace(60, 7600, 17)
    idx = np.unique(np.searchsorted(freqs, edges))
    return idx[idx < len(freqs)]


_BANDS = _band_indices()


@dataclass
class Features:
    rms_db: np.ndarray  # float32, dBFS je Frame
    peaks: np.ndarray  # uint8, 0..255 Spitzenwert je Frame
    bands: np.ndarray  # float16, log. Bandenergien (n × B)
    duration: float

    @property
    def n(self) -> int:
        return len(self.rms_db)

    def save(self, path: Path) -> None:
        np.savez_compressed(path, rms=self.rms_db, peaks=self.peaks, bands=self.bands, duration=self.duration)

    @classmethod
    def load(cls, path: Path) -> "Features":
        with np.load(path) as d:
            return cls(d["rms"], d["peaks"], d["bands"], float(d["duration"]))


def compute_features(
    path: str | Path,
    duration_hint: float | None = None,
    progress: Callable[[float], None] | None = None,
    cancel: threading.Event | None = None,
) -> Features:
    cmd = [
        find_ffmpeg(), "-nostdin", "-v", "error", "-i", str(path),
        "-vn", "-sn", "-dn", "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1",
    ]
    proc = subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW
    )
    err_chunks: list[bytes] = []
    t = threading.Thread(target=lambda: err_chunks.append(proc.stderr.read()), daemon=True)  # type: ignore[union-attr]
    t.start()

    window = np.hanning(FRAME).astype(np.float32)
    buf = np.zeros(FRAME // 2, np.float32)  # Frame k ist bei k*HOP zentriert
    rms_parts: list[np.ndarray] = []
    peak_parts: list[np.ndarray] = []
    band_parts: list[np.ndarray] = []
    total_samples = 0
    remainder = b""
    chunk_bytes = HOP * 4 * 2048
    expected = (duration_hint or 0) * SR
    eof = False
    assert proc.stdout is not None
    try:
        while not eof:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            data = proc.stdout.read(chunk_bytes)
            if not data:
                eof = True
                new = np.zeros(FRAME, np.float32)
            else:
                data = remainder + data
                usable = len(data) - (len(data) % 4)
                remainder = data[usable:]
                new = np.frombuffer(data[:usable], np.float32)
                total_samples += len(new)
            buf = np.concatenate([buf, new])
            n = (len(buf) - FRAME) // HOP + 1
            if n <= 0:
                continue
            frames = np.lib.stride_tricks.sliding_window_view(buf, FRAME)[::HOP][:n]
            ms = np.einsum("ij,ij->i", frames, frames) / FRAME
            rms_parts.append((10 * np.log10(ms + 1e-10)).astype(np.float32))
            center = frames[:, FRAME // 2 - HOP // 2: FRAME // 2 + HOP // 2]
            peak_parts.append(np.clip(np.abs(center).max(axis=1) * 255, 0, 255).astype(np.uint8))
            spec = np.abs(np.fft.rfft(frames * window, axis=1)) ** 2
            bands = np.add.reduceat(spec, _BANDS, axis=1)
            band_parts.append((10 * np.log10(bands + 1e-10)).astype(np.float16))
            buf = buf[n * HOP:]
            if progress and expected:
                progress(min(1.0, total_samples / expected))
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    proc.wait()
    t.join(timeout=5)
    if proc.returncode != 0 or total_samples == 0:
        msg = (b"".join(err_chunks)).decode("utf-8", "replace").strip()
        raise AppError("Die Audiodatei konnte nicht analysiert werden.", msg[-500:])
    n_frames = int(total_samples / HOP) + 1
    rms = np.concatenate(rms_parts)[:n_frames]
    peaks = np.concatenate(peak_parts)[:n_frames]
    bands = np.concatenate(band_parts)[:n_frames]
    if progress:
        progress(1.0)
    return Features(rms, peaks, bands, total_samples / SR)


# ------------------------------------------------------------------------- Hilfsfunktionen
def _smooth(x: np.ndarray, width: int) -> np.ndarray:
    if width <= 1:
        return x.astype(np.float32)
    cs = np.cumsum(np.concatenate([[0.0], x.astype(np.float64)]))
    n = len(x)
    i = np.arange(n)
    lo = np.clip(i - width // 2, 0, n)
    hi = np.clip(i + width // 2 + 1, 0, n)
    return ((cs[hi] - cs[lo]) / np.maximum(hi - lo, 1)).astype(np.float32)


@dataclass
class Silence:
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start

    @property
    def cut(self) -> float:
        """Schnitt kurz bevor der Klang wieder einsetzt."""
        return self.end - min(0.25, self.length / 2)


def detect_silences(rms_db: np.ndarray, threshold_db: float, min_duration: float) -> list[Silence]:
    mask = rms_db < threshold_db
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    starts = np.flatnonzero(d == 1)
    ends = np.flatnonzero(d == -1)
    min_frames = max(1, int(round(min_duration * FPS)))
    out = []
    for s, e in zip(starts, ends):
        if e - s >= min_frames:
            out.append(Silence(round(float(s) / FPS, 3), round(float(e) / FPS, 3)))
    return out


def novelty_curve(bands: np.ndarray, w_sec: float = 3.0, valid: np.ndarray | None = None) -> np.ndarray:
    """Klangfarben-Wechsel: Abstand der mittleren Spektren links/rechts jedes Zeitpunkts.

    *valid* markiert Frames fern von Stille – nur sie bestimmen die Normierung, damit
    Pausen (riesige Spektralunterschiede) echte Übergänge in der Musik nicht überdecken.
    """
    F = np.maximum(bands.astype(np.float32), -80.0)
    F = (F - F.mean(axis=0)) / (F.std(axis=0) + 1e-6)
    n, b = F.shape
    if n < 4:
        return np.zeros(n, np.float32)
    W = max(1, int(w_sec * FPS))
    cs = np.cumsum(np.vstack([np.zeros((1, b)), F.astype(np.float64)]), axis=0)
    i = np.arange(n)
    a0 = np.clip(i - W, 0, n)
    c = np.clip(i + W, 0, n)
    left = (cs[i] - cs[a0]) / np.maximum(i - a0, 1)[:, None]
    right = (cs[c] - cs[i]) / np.maximum(c - i, 1)[:, None]
    nov = np.linalg.norm(left - right, axis=1) / np.sqrt(b)
    ref = nov[valid] if valid is not None and valid.sum() > 10 * FPS else nov
    p = float(np.percentile(ref, 99)) or 1.0
    # nicht bei 1 kappen: sonst entstehen Plateaus und die Spitze wäre ungenau
    return np.clip(nov / p, 0, 3).astype(np.float32)


@dataclass
class Params:
    silence_threshold_db: float = -40
    silence_min_duration: float = 0.5
    search_window: float = 10
    min_track_length: float = 20
    bias: float = 0.0  # gelernte Verschiebung (s) für Schnitte ohne Stille

    @classmethod
    def from_settings(cls, det: dict, bias: float = 0.0) -> "Params":
        return cls(
            float(det.get("silence_threshold_db", -40)),
            float(det.get("silence_min_duration", 0.5)),
            float(det.get("search_window", 10)),
            float(det.get("min_track_length", 20)),
            bias,
        )


class Analyzer:
    """Kombiniert Stille, Lautstärke-Einbrüche und Klangfarben-Wechsel zu einem Grenz-Score."""

    def __init__(self, feats: Features, params: Params):
        self.f = feats
        self.p = params
        self.silences = detect_silences(feats.rms_db, params.silence_threshold_db, params.silence_min_duration)
        rms = np.maximum(feats.rms_db, FLOOR_DB)
        level = _smooth(rms, int(0.25 * FPS))
        context = _smooth(level, int(10 * FPS))
        self.dip = np.clip((context - level) / 24.0, 0, 1)
        quiet = (feats.rms_db < params.silence_threshold_db).astype(np.float32)
        near_quiet = _smooth(quiet, int(7 * FPS)) > 0
        self.near_quiet = near_quiet
        self.nov = novelty_curve(feats.bands, valid=~near_quiet)
        sil = np.zeros(feats.n, np.float32)
        for s in self.silences:
            a, b = int(s.start * FPS), int(s.end * FPS) + 1
            sil[a:b] = min(1.0, 0.6 + 0.4 * s.length / 2.0)
        self.sil = sil
        self.score = (0.35 * sil + 0.35 * self.dip + 0.30 * np.minimum(self.nov, 1.0)).astype(np.float32)
        # Für Übergänge ohne Pause: einer der beiden Hinweise genügt, beide zusammen sind stärker
        hi_cue = np.maximum(self.nov, self.dip)
        lo_cue = np.minimum(self.nov, self.dip)
        self.transition = (0.75 * hi_cue + 0.25 * lo_cue).astype(np.float32)

    # ------------------------------------------------------------------ einzelne Kandidaten
    def snap(self, c: float, prior: int, accurate: bool) -> dict:
        p, f = self.p, self.f
        W = p.search_window
        lo_t, hi_t = max(0.0, c - W), min(f.duration, c + W)
        near = [s for s in self.silences if s.end > lo_t and s.start < hi_t and s.start > 0.5]
        if near:
            def sc(s: Silence) -> float:
                return min(s.length, 3.0) / 3.0 - 0.5 * abs(s.cut - c) / W

            ranked = sorted(near, key=sc, reverse=True)
            best = ranked[0]
            dist = abs(best.cut - c)
            conf = 82 + 18 * min(1.0, best.length / 1.5)
            conf -= (25 if accurate else 10) * dist / W
            if len(ranked) > 1 and sc(ranked[1]) >= 0.85 * sc(best):
                conf -= 15
            return {"t": round(best.cut, 3), "conf": int(max(5, min(100, round(conf)))), "reason": "silence"}

        # Keine Stille: Klangfarben-Wechsel oder Lautstärke-Einbruch suchen (nahtlose Übergänge)
        lo, hi = int(lo_t * FPS), int(hi_t * FPS) + 1
        seg = self.transition[lo:hi]
        if len(seg) < 3:
            return {"t": c, "conf": max(5, prior - 5), "reason": "source"}
        times = np.arange(lo, hi) / FPS
        adj = np.minimum(seg, 1.0) - 0.25 * np.abs(times - c) / W
        j = int(np.argmax(adj))
        # Feinjustierung: Spitze des ungewichteten Verlaufs in ±1,5 s
        r = int(1.5 * FPS)
        a, b = max(0, j - r), min(len(seg), j + r + 1)
        j = a + int(np.argmax(seg[a:b]))
        base = float(np.median(seg))
        prom = float(seg[j] - base)
        strength = float(np.clip((prom - 0.15) / 0.45, 0, 1))
        if strength >= 0.3:
            conf = 45 + 40 * strength
            # Mehrdeutig, wenn ein zweiter, ähnlich starker Übergang weiter entfernt liegt
            far = np.abs(times - times[j]) > 3.0
            if far.any() and float(seg[far].max() - base) >= 0.8 * prom:
                conf -= 20
            conf = max(conf, prior - 5 - 10 * abs(times[j] - c) / W)
            return {"t": round(float(times[j]) + p.bias, 3), "conf": int(min(85, round(conf))), "reason": "transition"}
        return {"t": round(c, 3), "conf": max(5, prior - 5), "reason": "source"}

    def refine(self, starts: list[float], source: str, kind: str = "starts") -> list[dict]:
        """Verschiebt jede Startzeit im Suchfenster auf den besten Übergang."""
        prior = PRIORS.get("durations" if kind == "durations" else source, 60)
        accurate = source in ACCURATE_SOURCES
        out: list[dict] = []
        for i, c in enumerate(starts):
            if kind == "durations" and i > 0:
                c = out[-1]["t"] + (starts[i] - starts[i - 1])
            if i == 0 and c <= 1.0:
                out.append({"t": 0.0, "conf": 100, "reason": "start"})
                continue
            b = self.snap(c, prior, accurate)
            min_t = out[-1]["t"] + 1.0 if out else 0.0
            if b["t"] <= min_t:
                b = {"t": round(max(c, min_t), 3), "conf": min(b["conf"], 40), "reason": "source"}
            b["t"] = float(min(b["t"], self.f.duration - 0.5))
            b["suggested_from"] = round(c, 3)
            out.append(b)
        return out

    # ------------------------------------------------------------------ ohne Trackliste
    def auto_segment(self, expected: int | None = None) -> list[dict]:
        f, p = self.f, self.p
        dur = f.duration
        min_len = p.min_track_length
        if expected and expected > 1:
            min_len = max(5.0, min(min_len, 0.3 * dur / expected))
        pool: list[tuple[float, float, dict]] = []
        for s in self.silences:
            if s.start < 3 or s.end > dur - 3:
                continue
            conf = 70 + 30 * min(1.0, s.length / 2.0)
            pool.append((1.0 + min(s.length, 3.0), s.cut, {"conf": int(conf), "reason": "silence"}))
        if expected and expected > 1:
            # Zusätzlich lokale Maxima des Grenz-Scores (für nahtlose Übergänge)
            sc = _smooth(self.score, int(1.0 * FPS))
            step = int(2 * FPS)
            for i in range(step, len(sc) - step, step // 2):
                a, b = i - step, i + step
                j = a + int(np.argmax(sc[a:b]))
                if j == i or abs(j - i) < step // 4:
                    val = float(sc[j])
                    if val > 0.2:
                        pool.append((val, float(j) / FPS, {"conf": int(25 + 45 * val), "reason": "transition"}))
        pool.sort(key=lambda x: x[0], reverse=True)
        chosen: list[tuple[float, dict]] = []
        limit = (expected - 1) if expected and expected > 1 else None
        for _score, t, meta in pool:
            if t < min_len or t > dur - min_len:
                continue
            if any(abs(t - u) < min_len for u, _ in chosen):
                continue
            chosen.append((t, meta))
            if limit is not None and len(chosen) >= limit:
                break
        chosen.sort(key=lambda x: x[0])
        out = [{"t": 0.0, "conf": 100, "reason": "start"}]
        r = int(1.5 * FPS)
        for k, (t, meta) in enumerate(chosen):
            if meta["reason"] == "transition":
                i = int(t * FPS)
                a, b = max(0, i - r), min(f.n, i + r + 1)
                chosen[k] = (float(a + int(np.argmax(self.transition[a:b]))) / FPS, meta)
        for t, meta in chosen:
            out.append({"t": round(float(t), 3), **meta, "suggested_from": None})
        return out

    # ------------------------------------------------------------------ Stufe 3: globale Segmentierung
    GRID = 8  # Frames je Rasterpunkt (≈ 0,26 s)

    def _grid(self) -> tuple[np.ndarray, float]:
        """Grenz-Evidenz (0..1) im groben Raster: Stille zählt voll, Klangwechsel etwas weniger."""
        # Rund um Pausen „sieht“ der Klangwechsel-Detektor die Pause schon vorher – dort zählt nur die Pause
        trans = np.where(self.near_quiet, 0.0, np.minimum(self.transition, 1.0))
        curve = np.maximum(self.sil, 0.85 * trans)
        n = len(curve) // self.GRID
        g = curve[: n * self.GRID].reshape(n, self.GRID).max(axis=1)
        return g.astype(np.float64), self.GRID / FPS

    def _place(self, t: float) -> tuple[float, str, float]:
        """Legt einen Schnitt präzise: in Stille an deren Ende, sonst auf die Übergangsspitze."""
        for s in self.silences:
            if s.start - 0.4 <= t <= s.end + 0.4:
                return round(s.cut, 3), "silence", s.length
        i = min(self.f.n - 1, max(0, int(t * FPS)))
        r = int(0.6 * FPS)
        a, b = max(0, i - r), min(self.f.n, i + r + 1)
        j = a + int(np.argmax(self.transition[a:b]))
        return round(float(j) / FPS, 3), "transition", float(min(self.transition[j], 1.0))

    def align_durations(self, durations: list[float], start0: float = 0.0) -> list[dict]:
        """Richtet eine Liste von Track-Längen global auf die Aufnahme aus.

        Maximiert die Summe der Grenz-Evidenz minus Abweichung jeder Track-Länge von der
        erwarteten Länge (dynamische Programmierung). Ein falsch erkannter Übergang zieht so
        nicht alle folgenden Schnitte mit, wie beim schrittweisen Einrasten.
        """
        n = len(durations)
        out = [{"t": round(start0, 3), "conf": 100, "reason": "start"}]
        if n < 2:
            return out
        g, dt = self._grid()
        m = len(g)
        total = float(sum(durations))
        avail = self.f.duration - start0
        scale = avail / total if total and 0.9 <= avail / total <= 1.1 else 1.0
        d = [x * scale for x in durations]
        sig = [max(2.0, 0.02 * x) for x in d]
        alpha = 0.15
        expected = start0 + np.cumsum(d)[:-1]
        prev_idx = np.array([int(round(start0 / dt))])
        prev_score = np.array([0.0])
        back: list[tuple[np.ndarray, np.ndarray]] = []
        for k in range(n - 1):
            w = max(20.0, 2 * self.p.search_window, 0.05 * expected[k])
            lo, hi = max(0, int((expected[k] - w) / dt)), min(m - 1, int((expected[k] + w) / dt))
            cand = np.arange(lo, hi + 1) if hi >= lo else np.array([min(m - 1, int(expected[k] / dt))])
            length = cand[None, :] * dt - prev_idx[:, None] * dt
            score = prev_score[:, None] - alpha * ((length - d[k]) / sig[k]) ** 2
            score = np.where(length >= 1.0, score, -1e9)
            best_prev = np.argmax(score, axis=0)
            prev_score = score[best_prev, np.arange(len(cand))] + g[cand]
            back.append((cand, best_prev))
            prev_idx = cand
        j = int(np.argmax(prev_score))
        path = []
        for cand, best_prev in reversed(back):
            path.append(float(cand[j]) * dt)
            j = int(best_prev[j])
        path.reverse()

        prev = start0
        for k, t in enumerate(path):
            tt, reason, ev = self._place(t)
            tt = max(tt, prev + 1.0)
            dev = min(3.0, abs((tt - prev) - d[k]) / sig[k])
            if reason == "silence":
                conf = 84 + 16 * min(1.0, ev / 1.5) - 4 * dev
            elif ev >= 0.5:
                conf = 55 + 30 * ev - 5 * dev
            else:
                conf, reason = 55 - 5 * dev, "aligned"
            out.append({"t": round(tt, 3), "conf": int(max(5, min(100, round(conf)))), "reason": reason, "suggested_from": round(float(expected[k]), 3)})
            prev = tt
        return out

    def segment_count(self, n_tracks: int, start0: float = 0.0) -> list[dict]:
        """Teilt die Aufnahme in genau *n_tracks* Tracks (Anzahl als Randbedingung).

        Wählt unter den stärksten Übergängen diejenige Kombination, die viel Grenz-Evidenz
        und möglichst gleichmäßige Track-Längen vereint (dynamische Programmierung).
        """
        out = [{"t": round(start0, 3), "conf": 100, "reason": "start"}]
        if n_tracks < 2:
            return out
        g, dt = self._grid()
        dur = self.f.duration
        mean = (dur - start0) / n_tracks
        min_len = max(5.0, min(self.p.min_track_length, 0.25 * mean))
        need = n_tracks - 1
        rad = max(1, int(3.0 / dt))
        taken = np.zeros(len(g), bool)
        chosen: list[int] = []
        for i in np.argsort(-g):
            if g[i] < 0.05 or len(chosen) >= max(60, 12 * n_tracks):
                break
            if not taken[i]:
                chosen.append(int(i))
                taken[max(0, i - rad): i + rad + 1] = True
        # Rückfall: gleichmäßig verteilte Positionen, falls zu wenige Übergänge existieren
        chosen += [int((start0 + k * mean) / dt) for k in range(1, n_tracks)]
        cand = np.array(sorted(set(c for c in chosen if 0 < c < len(g))))
        t_c = cand * dt
        beta = 0.6

        def pen(length: np.ndarray) -> np.ndarray:
            return np.where(length >= min_len, beta * ((length - mean) / mean) ** 2, 1e9)

        score = g[cand] - pen(t_c - start0)
        back = []
        for _k in range(1, need):
            total = score[:, None] - pen(t_c[None, :] - t_c[:, None])
            best_prev = np.argmax(total, axis=0)
            score = total[best_prev, np.arange(len(cand))] + g[cand]
            back.append(best_prev)
        score = score - pen(dur - t_c)
        j = int(np.argmax(score))
        idx = [j]
        for best_prev in reversed(back):
            j = int(best_prev[j])
            idx.append(j)
        idx.reverse()
        prev = start0
        for i in idx:
            tt, reason, ev = self._place(float(t_c[i]))
            if tt <= prev + 1.0:
                continue
            if reason == "silence":
                conf = 70 + 30 * min(1.0, ev / 2.0)
            else:
                conf = 30 + 50 * ev
            out.append({"t": round(tt, 3), "conf": int(max(5, min(100, round(conf)))), "reason": reason, "suggested_from": None})
            prev = tt
        return out

    def trim_bounds(self, start: float, end: float, threshold_db: float) -> tuple[float, float]:
        """Stille am Anfang/Ende eines Tracks abschneiden."""
        a, b = int(start * FPS), min(self.f.n, int(end * FPS) + 1)
        if b - a < 3:
            return start, end
        loud = np.flatnonzero(self.f.rms_db[a:b] > threshold_db)
        if len(loud) == 0:
            return start, end
        s = max(start, float(a + loud[0]) / FPS - 0.05)
        e = min(end, float(a + loud[-1]) / FPS + 0.3)
        if e - s < 1.0:
            return start, end
        return round(float(s), 3), round(float(e), 3)


def peaks_payload(feats: Features) -> dict:
    import base64

    return {
        "rate": FPS,
        "duration": feats.duration,
        "peaks": base64.b64encode(feats.peaks.tobytes()).decode("ascii"),
    }


def silences_payload(silences: list[Silence]) -> list[dict]:
    return [asdict(s) for s in silences]
