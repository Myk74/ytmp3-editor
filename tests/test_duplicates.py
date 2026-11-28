"""Duplikat-Finder: Inhalt, Audiodaten ohne Tags, Klang, Tags, Dateinamen, Löschen mit Rückgängig."""
import shutil
import time
import wave
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3, TIT2

from conftest import SR, encode
from ytmp3 import duplicates as d
from ytmp3.config import SettingsStore
from ytmp3.server import AppState, create_app

TOKEN = "test-token"


def _song(seed: int, dur: float = 20.0) -> np.ndarray:
    """Zufällige Tonfolge mit Obertönen und Schlägen – klingt für den Fingerabdruck wie Musik."""
    rng = np.random.default_rng(seed)
    x = np.zeros(int(dur * SR), np.float32)
    t0 = 0.0
    while t0 < dur - 0.5:
        length = float(rng.choice([0.25, 0.5, 0.75, 1.0]))
        f = 110 * 2 ** (rng.integers(0, 36) / 12)
        n = int(length * SR)
        tt = np.arange(n) / SR
        sig = sum(np.sin(2 * np.pi * f * k * tt) / k for k in range(1, 6)) * np.exp(-3 * tt / length) * 0.25
        a = int(t0 * SR)
        x[a: a + n] += sig[: len(x) - a]
        if rng.random() < 0.5:
            m = int(0.08 * SR)
            x[a: a + m] += (rng.standard_normal(m) * np.exp(-np.arange(m) / (0.02 * SR)) * 0.3)[: len(x) - a]
        t0 += length
    return x


def _wav(path: Path, x: np.ndarray) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def _tag(path: Path, artist: str, title: str) -> None:
    t = EasyID3()
    t["artist"] = artist
    t["title"] = title
    t.save(path)


@pytest.fixture(scope="module")
def library(tmp_path_factory):
    """Ordner mit typischen Duplikaten (und einem echten Unikat)."""
    src = tmp_path_factory.mktemp("src")
    a = _song(1)
    _wav(src / "a.wav", a)
    _wav(src / "a_sil.wav", np.concatenate([np.zeros(int(1.5 * SR), np.float32), a * 0.7]))
    _wav(src / "b.wav", _song(2))
    _wav(src / "c.wav", _song(3))

    lib = tmp_path_factory.mktemp("lib")
    (lib / "Unterordner").mkdir()
    encode(src / "a.wav", lib / "Künstler - Lied.mp3", "-b:a", "192k")
    _tag(lib / "Künstler - Lied.mp3", "Künstler", "Lied")
    shutil.copy2(lib / "Künstler - Lied.mp3", lib / "Künstler - Lied (1).mp3")  # Byte-gleiche Kopie
    shutil.copy2(lib / "Künstler - Lied.mp3", lib / "Unterordner" / "anders getaggt.mp3")
    id3 = ID3(lib / "Unterordner" / "anders getaggt.mp3")
    id3.setall("TIT2", [TIT2(encoding=3, text=["Ganz anderer Titel mit viel längerem Text"])])
    id3.save(v1=2)  # andere Tags + zusätzlich ID3v1 am Ende
    encode(src / "a_sil.wav", lib / "Unterordner" / "aufnahme_64k.mp3", "-b:a", "64k")  # gleicher Klang
    encode(src / "b.wav", lib / "Anderes Lied.mp3", "-b:a", "128k")
    _tag(lib / "Anderes Lied.mp3", "Band", "Hit")
    encode(src / "c.wav", lib / "Band - Hit (Official Video).mp3", "-b:a", "128k")  # gleiche Tags, anderer Klang
    _tag(lib / "Band - Hit (Official Video).mp3", "Band", "Hit")
    encode(src / "c.wav", lib / "Teil 2.mp3", "-b:a", "128k", "-t", "5")
    encode(src / "b.wav", lib / "Teil 3.mp3", "-b:a", "128k", "-t", "5")
    return lib


def _group_of(result, name):
    for g in result["groups"]:
        if any(f["name"] == name for f in g["files"]):
            return g
    return None


def test_mp3_audio_range_ignores_tags(library):
    a = library / "Künstler - Lied.mp3"
    b = library / "Unterordner" / "anders getaggt.mp3"
    assert d.file_hash(str(a)) != d.file_hash(str(b))
    assert d.audio_hash(str(a)) == d.audio_hash(str(b))
    start, end = d.mp3_audio_range(str(b))
    assert start > 0 and end <= b.stat().st_size - 128


def test_fingerprint_separates_songs(library):
    a = d.fingerprint(str(library / "Künstler - Lied.mp3"))
    b = d.fingerprint(str(library / "Unterordner" / "aufnahme_64k.mp3"))
    c = d.fingerprint(str(library / "Anderes Lied.mp3"))
    same = d.sound_similarity(d.compare_fingerprints(a, b)[0])
    other = d.sound_similarity(d.compare_fingerprints(a, c)[0])
    assert same >= 0.6, same
    assert other < 0.3, other


@pytest.mark.parametrize(
    "a,b,same",
    [
        ("Künstler - Lied", "Künstler - Lied (1)", True),
        ("Künstler - Lied", "Kuenstler - Lied - Kopie", False),  # ü≠ue, aber hohe Ähnlichkeit
        ("01 - Künstler - Lied", "Künstler - Lied", True),
        ("Künstler - Lied (Official Video)", "Künstler - Lied", True),
        ("Teil 2", "Teil 3", False),
    ],
)
def test_normalize_name(a, b, same):
    assert (d.normalize_name(a) == d.normalize_name(b)) is same


def test_scan_finds_all_kinds(library):
    res = d.scan(library, d.Options(), fp_cache={})
    assert res["scanned"] == 8
    g = _group_of(res, "Künstler - Lied.mp3")
    names = {f["name"] for f in g["files"]}
    assert names == {"Künstler - Lied.mp3", "Künstler - Lied (1).mp3", "anders getaggt.mp3", "aufnahme_64k.mp3"}
    kinds = {r["kind"] for r in g["reasons"]}
    assert {"content", "audio", "sound", "name"} <= kinds
    # Vorschlag zum Behalten: höchste Bitrate, nicht die Kopie „(1)“
    best = g["files"][g["keep"]]
    assert best["bitrate"] >= 190 and "(1)" not in best["name"]
    assert all(f["strong"] for f in g["files"])  # alles über Inhalt/Klang bestätigt
    # gleiche Tags, aber anderer Klang → als „Gleiche Tags“ gefunden, nicht als Klang
    gt = _group_of(res, "Anderes Lied.mp3")
    assert gt and {r["kind"] for r in gt["reasons"]} == {"tags"}
    assert not any(f["strong"] for f in gt["files"])  # wird nie automatisch vorgeschlagen
    # „Teil 2“ / „Teil 3“ sind keine Duplikate
    assert _group_of(res, "Teil 2.mp3") is None


def test_scan_respects_options(library):
    res = d.scan(library, d.Options(sound=False, tags=False, names=False, recursive=False), fp_cache={})
    assert res["scanned"] == 6
    assert len(res["groups"]) == 1
    assert {r["kind"] for r in res["groups"][0]["reasons"]} == {"content"}


# ---------------------------------------------------------------------------- API
@pytest.fixture
def client(isolated_home, tmp_path):
    s = SettingsStore()
    s.update({"storage": {"target_dir": str(tmp_path / "Musik")}, "general": {"auto_update_ytdlp": False}})
    st = AppState(s, start_worker=False)
    yield TestClient(create_app(st, TOKEN, allowed_hosts=()))
    st.jobs.shutdown()


def H():
    return {"X-App-Token": TOKEN}


def _wait(client, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        s = client.get("/api/duplicates/status", headers=H()).json()
        if not s["running"]:
            return s
        time.sleep(0.1)
    raise AssertionError("Suche wurde nicht fertig")


def test_api_scan_delete_undo(client, library, tmp_path):
    lib = tmp_path / "kopie"
    shutil.copytree(library, lib)
    r = client.post("/api/duplicates/scan", headers=H(), json={"folder": str(lib)})
    assert r.status_code == 200, r.text
    s = _wait(client)
    assert s["error"] is None
    g = _group_of(s["result"], "Künstler - Lied.mp3")
    paths = [f["path"] for f in g["files"]]
    keep = paths[g["keep"]]

    # Audio zum Anhören – nur Dateien aus dem Ergebnis
    assert client.get("/api/duplicates/audio", headers=H(), params={"path": keep}).status_code == 200
    assert client.get("/api/duplicates/audio", headers=H(), params={"path": str(lib / "Teil 2.mp3")}).status_code == 404

    # Nie alle Dateien einer Gruppe löschen
    r = client.post("/api/duplicates/delete", headers=H(), json={"paths": paths, "mode": "quarantine"})
    assert r.status_code == 400 and "mindestens eine" in r.json()["error"]
    # Fremde Pfade werden abgelehnt
    r = client.post("/api/duplicates/delete", headers=H(), json={"paths": [str(lib / "Teil 2.mp3")], "mode": "delete"})
    assert r.status_code == 400

    victims = [p for p in paths if p != keep]
    r = client.post("/api/duplicates/delete", headers=H(), json={"paths": victims, "mode": "quarantine"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["removed"] == len(victims) and not body["errors"]
    assert all(not Path(p).exists() for p in victims)
    assert (lib / d.QUARANTINE_DIR).is_dir()
    assert _group_of(body["status"]["result"], "Künstler - Lied.mp3") is None
    assert body["status"]["undo_available"]

    r = client.post("/api/duplicates/undo", headers=H())
    assert r.json()["restored"] == len(victims)
    assert all(Path(p).exists() for p in victims)

    # Der Ordner „_Duplikate“ wird bei der nächsten Suche ignoriert
    shutil.copy2(keep, lib / d.QUARANTINE_DIR / "alt.mp3")
    client.post("/api/duplicates/scan", headers=H(), json={"folder": str(lib), "sound": False})
    s = _wait(client)
    assert all(d.QUARANTINE_DIR not in f["path"] for g in s["result"]["groups"] for f in g["files"])

    # Endgültig löschen
    r = client.post("/api/duplicates/delete", headers=H(), json={"paths": [str(lib / "Künstler - Lied (1).mp3")], "mode": "delete"})
    assert r.status_code == 200 and not (lib / "Künstler - Lied (1).mp3").exists()


def test_api_scan_errors(client, tmp_path):
    r = client.post("/api/duplicates/scan", headers=H(), json={"folder": str(tmp_path / "gibt-es-nicht")})
    assert r.status_code == 400
    r = client.post("/api/duplicates/scan", headers=H(), json={"folder": str(tmp_path), "content": False, "sound": False, "tags": False, "names": False})
    assert r.status_code == 400


def test_api_folder_browser(client, library):
    r = client.get("/api/fs/list", headers=H(), params={"path": str(library)})
    body = r.json()
    assert r.status_code == 200
    assert [x["name"] for x in body["dirs"]] == ["Unterordner"]
    assert body["audio_files"] == 6
    assert body["parent"]


def test_host_paths(monkeypatch, tmp_path):
    """Docker: Windows-Pfade werden auf /host/<Laufwerk> abgebildet und zurück."""
    from ytmp3 import paths

    monkeypatch.delenv("YTMP3_HOST_ROOT", raising=False)
    assert paths.host_to_container("F:\\Musik") == "F:\\Musik"  # ohne Container unverändert
    monkeypatch.setenv("YTMP3_HOST_ROOT", "/host")
    assert paths.host_to_container("f:\\Musik\\Rock") == "/host/F/Musik/Rock"
    assert paths.host_to_container("F:\\") == "/host/F"
    assert paths.host_to_container("F:") == "/host/F"
    assert paths.host_to_container('"F:/Musik/"') == "/host/F/Musik"
    assert paths.host_to_container("") == "/host"
    assert paths.container_to_host("/host/F/Musik/Rock") == "F:\\Musik\\Rock"
    assert paths.container_to_host("/host/F") == "F:\\"
    assert paths.container_to_host("/host") == ""
    assert paths.container_to_host("/data/x") == "/data/x"


def test_api_folder_browser_host_mode(client, library, monkeypatch, tmp_path):
    host = tmp_path / "host"
    (host / "F" / "Musik").mkdir(parents=True)
    shutil.copy2(library / "Künstler - Lied.mp3", host / "F" / "Musik" / "a.mp3")
    shutil.copy2(library / "Künstler - Lied.mp3", host / "F" / "Musik" / "a (1).mp3")
    (host / "D").mkdir()
    monkeypatch.setenv("YTMP3_HOST_ROOT", str(host))
    monkeypatch.setenv("YTMP3_BROWSE_ROOT", str(host))
    body = client.get("/api/fs/list", headers=H(), params={"path": ""}).json()
    assert body["path"] == "" and [x["name"] for x in body["dirs"]] == ["D:", "F:"]
    body = client.get("/api/fs/list", headers=H(), params={"path": "F:\\"}).json()
    assert body["path"] == "F:\\" and body["parent"] == "" and body["dirs"][0]["path"] == "F:\\Musik"
    r = client.post("/api/duplicates/scan", headers=H(), json={"folder": "F:\\Musik", "sound": False})
    assert r.status_code == 200, r.text
    s = _wait(client)
    assert s["result"]["folder_display"] == "F:\\Musik" and s["result"]["group_count"] == 1


def test_api_folder_search(client, monkeypatch, tmp_path):
    host = tmp_path / "host"
    (host / "F" / "Mykola" / "Audio" / "Deep House").mkdir(parents=True)
    (host / "D" / "Backup" / "Audio alt").mkdir(parents=True)
    (host / "D" / ".versteckt" / "Audio").mkdir(parents=True)
    monkeypatch.setenv("YTMP3_HOST_ROOT", str(host))
    monkeypatch.setenv("YTMP3_BROWSE_ROOT", str(host))
    r = client.get("/api/fs/search", headers=H(), params={"q": "audio"}).json()
    assert sorted(x["path"] for x in r["results"]) == ["D:\\Backup\\Audio alt", "F:\\Mykola\\Audio"]
    r = client.get("/api/fs/search", headers=H(), params={"q": "deep house", "path": "F:\\Mykola"}).json()
    assert [x["path"] for x in r["results"]] == ["F:\\Mykola\\Audio\\Deep House"]
    assert client.get("/api/fs/search", headers=H(), params={"q": " "}).status_code == 400


def test_named_host_folders(client, monkeypatch, tmp_path):
    """NAS: /volume1/music:/host/Musik erscheint als „Musik“, Pfade „Musik:\YTMP3“."""
    from ytmp3 import paths

    host = tmp_path / "host"
    (host / "Musik" / "YTMP3").mkdir(parents=True)
    (host / "F").mkdir()
    monkeypatch.setenv("YTMP3_HOST_ROOT", "/host")
    assert paths.host_to_container("f:\\x") == "/host/F/x"
    assert paths.host_to_container("Musik:\\YTMP3") == "/host/Musik/YTMP3"
    assert paths.container_to_host("/host/Musik/YTMP3") == "Musik:\\YTMP3"
    assert paths.container_to_host("/host/Musik") == "Musik:\\"
    assert paths.drive_label("F") == "F:" and paths.drive_label("Musik") == "Musik"
    monkeypatch.setenv("YTMP3_HOST_ROOT", str(host))
    assert paths.host_to_container("musik:\\YTMP3").replace("\\", "/").endswith("/Musik/YTMP3")


def test_container_uses_plain_linux_paths(client, monkeypatch, tmp_path):
    """Reiner Docker-Betrieb: ohne YTMP3_HOST_ROOT keine Laufwerksanzeige, Start im Musikordner."""
    music = tmp_path / "music"
    (music / "Album").mkdir(parents=True)
    monkeypatch.delenv("YTMP3_HOST_ROOT", raising=False)
    monkeypatch.delenv("YTMP3_BROWSE_ROOT", raising=False)
    monkeypatch.setenv("YTMP3_CONTAINER", "1")
    monkeypatch.setenv("YTMP3_MUSIC_DIR", str(music))
    body = client.get("/api/fs/list", headers=H(), params={"path": ""}).json()
    assert body["roots"][0] == {"name": "Musik", "path": str(music)}
    assert body["path"] == str(music) and [d["name"] for d in body["dirs"]] == ["Album"]
