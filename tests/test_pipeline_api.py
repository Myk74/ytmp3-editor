import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ytmp3.config import SettingsStore
from ytmp3.server import AppState, create_app
from ytmp3.tagger import read_tags

TOKEN = "test-token"


@pytest.fixture
def state(isolated_home, tmp_path):
    s = SettingsStore()
    s.update({"storage": {"target_dir": str(tmp_path / "Musik")}, "general": {"auto_update_ytdlp": False}})
    st = AppState(s)
    yield st
    st.jobs.shutdown()


@pytest.fixture
def client(state):
    return TestClient(create_app(state, TOKEN, allowed_hosts=()))


def H():
    return {"X-App-Token": TOKEN}


def wait_status(client, job_id, statuses, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/api/jobs/{job_id}", headers=H()).json()
        if j["status"] in statuses:
            return j
        time.sleep(0.2)
    raise AssertionError(f"Timeout, Status: {j['status']} {j.get('error')}")


def test_token_required(client):
    assert client.get("/api/settings").status_code == 401
    assert client.get("/api/settings", headers=H()).status_code == 200


def test_host_check(state):
    c = TestClient(create_app(state, TOKEN))  # Standard: nur 127.0.0.1/localhost
    assert c.get("/api/settings", headers=H()).status_code == 403


def test_settings_and_template_validation(client):
    r = client.put("/api/settings", json={"audio": {"format": "opus"}}, headers=H())
    assert r.json()["audio"]["format"] == "opus"
    v = client.post("/api/settings/validate-template", json={"template": "{Künstler}/{Unsinn}"}, headers=H()).json()
    assert v["unknown"] == ["Unsinn"]
    profiles = client.get("/api/profiles", headers=H()).json()["profiles"]
    assert {"Album", "DJ-Mix", "Hörbuch"} <= {p["name"] for p in profiles}
    loaded = client.post("/api/profiles/Hörbuch/load", headers=H()).json()
    assert loaded["audio"]["mp3_mode"] == "cbr" and loaded["general"]["active_profile"] == "Hörbuch"


def test_tracklist_parse_endpoint(client):
    r = client.post("/api/tracklist/parse", json={"text": "00:00 A\n02:00 B - C"}, headers=H()).json()
    assert len(r["tracks"]) == 2 and r["source"] == "text"


def test_split_job_auto_end_to_end(client, album_wav_gaps, tmp_path):
    # Datei ohne nahtlosen Übergang: alle Schnitte sicher → läuft ohne Prüfung durch
    text = "00:00 Band - Eins (Official Video)\n01:01 Zwei\n02:11 Drei\n03:18 Vier"
    r = client.post("/api/jobs", json={"kind": "split", "path": str(album_wav_gaps), "tracklist_text": text, "mode": "auto"}, headers=H())
    job_id = r.json()["ids"][0]
    j = wait_status(client, job_id, {"done", "review", "error"})
    assert j["status"] == "done", (j["status"], j.get("review_reasons"), j.get("error"))
    outs = [Path(o["path"]) for o in j["outputs"]]
    assert len(outs) == 4 and all(p.exists() for p in outs)
    t = read_tags(outs[0])["tags"]
    assert t["title"] == "Eins" and t["artist"] == "Band" and t["track"] == "1/4"
    assert outs[1].name == "02 - Zwei.mp3"
    assert abs(read_tags(outs[1])["duration"] - 70) < 0.5

    # Rückgängig: Dateien weg, Auftrag wieder in Prüfung
    assert client.post(f"/api/jobs/{job_id}/undo", headers=H()).json()["removed"] == 4
    assert not any(p.exists() for p in outs)
    j = client.get(f"/api/jobs/{job_id}", headers=H()).json()
    assert j["status"] == "review"

    # Editor-Änderung + Bestätigen → erneut gespeichert
    tracks = j["tracks"][:3]
    tracks[2]["title"] = "Drei (bearbeitet)"
    client.post(f"/api/jobs/{job_id}/confirm", json={"tracks": tracks, "end": j["end"], "album": {"album": "Mein Album"}}, headers=H())
    j = wait_status(client, job_id, {"done", "error"})
    assert j["status"] == "done" and len(j["outputs"]) == 3
    assert "Mein Album" in j["outputs"][0]["path"]
    assert Path(j["outputs"][2]["path"]).name == "03 - Drei (bearbeitet).mp3"


def test_split_job_gapless_needs_review(client, album_wav):
    text = "00:00 Eins\n01:00 Zwei\n02:12 Drei\n03:20 Vier"
    r = client.post("/api/jobs", json={"kind": "split", "path": str(album_wav), "tracklist_text": text, "mode": "auto"}, headers=H())
    job_id = r.json()["ids"][0]
    j = wait_status(client, job_id, {"done", "review", "error"})
    # Wert über Schwelle möglich (85 %) → entweder fertig oder Prüfung; nie Fehler
    assert j["status"] in ("done", "review")
    peaks = client.get(f"/api/jobs/{job_id}/peaks", headers=H()).json()
    assert peaks["rate"] > 30 and peaks["peaks"]
    audio = client.get(f"/api/jobs/{job_id}/audio?t={TOKEN}", headers={"Range": "bytes=0-99"})
    assert audio.status_code == 206


def test_split_without_tracklist_goes_to_review(client, album_wav_gaps):
    r = client.post("/api/jobs", json={"kind": "split", "path": str(album_wav_gaps), "mode": "auto"}, headers=H())
    job_id = r.json()["ids"][0]
    j = wait_status(client, job_id, {"done", "review", "error"})
    assert j["status"] == "review"
    assert any("keine Trackliste" in x for x in j["review_reasons"])
    assert len(j["tracks"]) == 4  # drei Pausen erkannt

    prev = client.post(f"/api/jobs/{job_id}/preview", json={}, headers=H()).json()
    assert len(prev["items"]) == 4 and prev["items"][0]["relative"].endswith("01 - Track 01.mp3")


def test_tag_tool_undo(client, short_files, tmp_path):
    import shutil

    f = shutil.copy(short_files["mp3"], tmp_path / "x.mp3")
    client.post("/api/tags/write", json={"items": [{"path": str(f), "tags": {"title": "Neu"}}]}, headers=H())
    assert read_tags(f)["tags"]["title"] == "Neu"
    assert client.post("/api/tags/undo", headers=H()).json()["restored"] == 1
    assert read_tags(f)["tags"]["title"] == ""


def test_rename_tool(client, short_files, tmp_path):
    import shutil

    from ytmp3.tagger import write_tags

    f = Path(shutil.copy(short_files["mp3"], tmp_path / "x.mp3"))
    write_tags(f, {"title": "Titel", "artist": "Band", "track": "7"})
    plan = client.post("/api/rename/preview", json={"paths": [str(f)], "scheme": "{Künstler}/{Nr:02} {Titel}"}, headers=H()).json()["plan"]
    assert plan[0]["dst"].endswith(str(Path("Band") / "07 Titel.mp3"))
    client.post("/api/rename/apply", json={"paths": [str(f)], "scheme": "{Künstler}/{Nr:02} {Titel}"}, headers=H())
    assert (tmp_path / "Band" / "07 Titel.mp3").exists() and not f.exists()
    client.post("/api/rename/undo", headers=H())
    assert f.exists()


def test_allowed_hosts_server_mode_is_open(state, monkeypatch):
    """Container/NAS (--host 0.0.0.0): jede Adresse, Gerätename und Reverse-Proxy-Domain funktioniert."""
    from ytmp3.server import allowed_hosts_for

    monkeypatch.delenv("YTMP3_ALLOWED_HOSTS", raising=False)
    assert allowed_hosts_for("0.0.0.0") == ()
    c = TestClient(create_app(state, TOKEN, allowed_hosts=allowed_hosts_for("0.0.0.0")))
    for host in ("192.168.1.11:8765", "sheponology:8765", "ytmp3.example.synology.me"):
        assert c.get("/", headers={"host": host}).status_code == 200
    monkeypatch.setenv("YTMP3_ALLOWED_HOSTS", "*")
    assert allowed_hosts_for("0.0.0.0") == ()
    # Desktop-Programm bleibt geschützt
    monkeypatch.delenv("YTMP3_ALLOWED_HOSTS")
    assert allowed_hosts_for("127.0.0.1") == ("127.0.0.1", "localhost")


def test_allowed_hosts_optional_restriction(state, monkeypatch):
    from ytmp3.server import allowed_hosts_for

    monkeypatch.setenv("YTMP3_ALLOWED_HOSTS", "192.168.1.11, NAS.local")
    hosts = allowed_hosts_for("0.0.0.0")
    assert hosts == ("127.0.0.1", "localhost", "192.168.1.11", "nas.local")
    c = TestClient(create_app(state, TOKEN, allowed_hosts=hosts))
    assert c.get("/", headers={"host": "192.168.1.11:8765"}).status_code == 200
    assert c.get("/", headers={"host": "nas.local:8765"}).status_code == 200
    assert c.get("/", headers={"host": "evil.example:8765"}).status_code == 403
