import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from ytmp3.ffmpeg_util import find_ffmpeg

SR = 44100


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Jeder Test bekommt eigene Einstellungen/Temp-Ordner (nie das echte Benutzerprofil)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("YTMP3_HOME", str(home))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return home


class MemoryKeyring:
    """Schlüsselablage im Speicher – Tests berühren nie die echte Windows-Anmeldeinformationsverwaltung."""

    priority = 1

    def __init__(self):
        self.data = {}

    def get_password(self, service, user):
        return self.data.get((service, user))

    def set_password(self, service, user, pw):
        self.data[(service, user)] = pw

    def delete_password(self, service, user):
        self.data.pop((service, user), None)


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch):
    import keyring

    kr = MemoryKeyring()
    monkeypatch.setattr(keyring, "get_password", kr.get_password)
    monkeypatch.setattr(keyring, "set_password", kr.set_password)
    monkeypatch.setattr(keyring, "delete_password", kr.delete_password)
    return kr


def _tone(dur, freqs, rng, noise=0.03, am=0.0):
    t = np.arange(int(dur * SR)) / SR
    s = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs) * 0.35
    if am:
        s = s * (0.75 + 0.25 * np.sin(2 * np.pi * am * t))
    return (s + noise * rng.standard_normal(len(t))).astype(np.float32)


def write_album(path: Path, gapless_last: bool = True) -> Path:
    """4 Tracks: Pausen bei ~60 s und ~130 s, bei 200 s nahtloser Übergang."""
    rng = np.random.default_rng(1)
    x = np.zeros(int(262 * SR), np.float32)

    def put(a, sig):
        x[int(a * SR): int(a * SR) + len(sig)] = sig

    put(0, _tone(60, [220, 277, 330], rng, am=2))
    put(62, _tone(68, [196, 247, 294], rng, noise=0.05))
    if gapless_last:
        put(132, _tone(68, [392, 494, 587], rng, am=4))
        put(200, _tone(60, [110, 138, 165], rng, noise=0.12))
    else:
        put(132, _tone(66, [392, 494, 587], rng, am=4))
        put(200, _tone(60, [110, 138, 165], rng, noise=0.12))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


@pytest.fixture(scope="session")
def album_wav(tmp_path_factory):
    return write_album(tmp_path_factory.mktemp("audio") / "album.wav")


@pytest.fixture(scope="session")
def album_wav_gaps(tmp_path_factory):
    return write_album(tmp_path_factory.mktemp("audio") / "album_gaps.wav", gapless_last=False)


def encode(src: Path, dst: Path, *args: str) -> Path:
    subprocess.run([find_ffmpeg(), "-y", "-v", "error", "-i", str(src), *args, str(dst)], check=True)
    return dst


@pytest.fixture(scope="session")
def short_files(tmp_path_factory):
    d = tmp_path_factory.mktemp("short")
    rng = np.random.default_rng(2)
    wav = d / "short.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((_tone(3, [440], rng) * 32767).astype("<i2").tobytes())
    return {
        "mp3": encode(wav, d / "a.mp3", "-c:a", "libmp3lame", "-q:a", "4"),
        "m4a": encode(wav, d / "a.m4a", "-c:a", "aac", "-b:a", "96k"),
        "opus": encode(wav, d / "a.opus", "-c:a", "libopus", "-b:a", "64k"),
        "flac": encode(wav, d / "a.flac", "-c:a", "flac"),
    }
