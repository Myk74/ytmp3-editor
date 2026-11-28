"""Stufe 3: KI-Textauswertung (mit Attrappe statt echter API), MusicBrainz, globale Segmentierung."""
import json
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ytmp3 import ai, analysis, musicbrainz
from ytmp3.config import DEFAULT_SETTINGS, SettingsStore, deep_merge
from ytmp3.errors import AppError
from ytmp3.server import AppState, create_app

TOKEN = "t"
H = {"X-App-Token": TOKEN}


# ------------------------------------------------------------------ Attrappe für den Claude-Client
class FakeClient:
    def __init__(self, payload, stop_reason="end_turn"):
        self.calls = []
        text = json.dumps(payload) if not isinstance(payload, str) else payload
        resp = SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])

        def create(**kwargs):
            self.calls.append(kwargs)
            return resp

        self.messages = SimpleNamespace(create=create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))


def answer(tracks, found=True, album=None):
    return {
        "found": found,
        "tracks": tracks,
        "album": album or {"title": "", "artist": "", "year": "", "genre": ""},
        "notes": "Liste aus der Beschreibung.",
    }


def t(title, start=-1, dur=-1, artist=""):
    return {"artist": artist, "title": title, "start_seconds": start, "duration_seconds": dur}


def cloud_settings(**det):
    return deep_merge(DEFAULT_SETTINGS, {"detection": {"ai_enabled": True, "ai_mode": "cloud", "ai_cloud_consent": True, **det}})


# ------------------------------------------------------------------ KI
def test_request_shape_and_privacy():
    fc = FakeClient(answer([t("A", 0), t("B", 200)]))
    info = {"title": "Band – Album", "channel": "Band", "description": "Tracklist: A, B", "url": "x"}
    data = ai.request_tracklist(info, 400, cloud_settings(), comments=["Kommentar 1"], client=fc)
    call = fc.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["fallbacks"] == "default" and call["betas"] == ["server-side-fallback-2026-07-01"]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["output_config"]["effort"] == "low"
    content = call["messages"][0]["content"]
    assert "Tracklist: A, B" in content and "Kommentar 1" in content
    assert data["found"] and [x["title"] for x in data["tracks"]] == ["A", "B"]


def test_model_without_fallback_uses_plain_create():
    fc = FakeClient(answer([t("A", 0), t("B", 200)]))
    calls = []
    fc.beta = SimpleNamespace(messages=SimpleNamespace(create=lambda **k: calls.append(k)))
    ai.request_tracklist({"description": "x"}, 400, cloud_settings(ai_model="claude-haiku-5-5"), client=fc)
    assert not calls and fc.calls[0]["model"] == "claude-haiku-5-5" and "fallbacks" not in fc.calls[0]


def test_refusal_and_bad_json():
    with pytest.raises(AppError, match="abgelehnt"):
        ai.request_tracklist({"description": "x"}, 1, cloud_settings(), client=FakeClient(answer([]), stop_reason="refusal"))
    with pytest.raises(AppError, match="JSON"):
        ai.request_tracklist({"description": "x"}, 1, cloud_settings(), client=FakeClient("kein json"))


def test_to_tracklist_kinds():
    starts = ai.to_tracklist(ai.validate(answer([t("A", 0), t("B", 120), t("C", 250)])), 400)
    assert starts.kind == "starts" and [x.start for x in starts.tracks] == [0, 120, 250]
    durs = ai.to_tracklist(ai.validate(answer([t("A", dur=100), t("B", dur=150), t("C", dur=150)])), 400)
    assert durs.kind == "durations" and durs.durations == [100, 150, 150] and [x.start for x in durs.tracks] == [0, 100, 250]
    titles = ai.to_tracklist(ai.validate(answer([t("A"), t("B", artist="Gast")])), 400)
    assert titles.kind == "titles" and titles.tracks[1].artist == "Gast"
    assert not ai.to_tracklist(ai.validate(answer([], found=False)), 400).found


def test_cloud_allowed_requires_consent_and_key(monkeypatch):
    s = deep_merge(DEFAULT_SETTINGS, {"detection": {"ai_mode": "cloud"}})
    assert ai.cloud_allowed(s) == (False, "Der Cloud-Nutzung wurde noch nicht zugestimmt.")
    s = cloud_settings()
    assert not ai.cloud_allowed(s)[0]  # kein Schlüssel
    ai.set_key("sk-ant-test")
    assert ai.cloud_allowed(s) == (True, "")
    assert ai.get_key() == ("sk-ant-test", "keyring")
    assert not ai.cloud_allowed(deep_merge(s, {"detection": {"ai_mode": "local"}}))[0]


# ------------------------------------------------------------------ API: Zustimmung und Schlüssel
@pytest.fixture
def state(tmp_path):
    s = SettingsStore()
    s.update({"storage": {"target_dir": str(tmp_path / "Musik")}, "general": {"auto_update_ytdlp": False}})
    st = AppState(s)
    yield st
    st.jobs.shutdown()


@pytest.fixture
def client(state):
    return TestClient(create_app(state, TOKEN, allowed_hosts=()))


def test_consent_only_via_dialog_and_key_never_returned(client):
    r = client.put("/api/settings", json={"detection": {"ai_mode": "cloud", "ai_cloud_consent": True}}, headers=H).json()
    assert r["detection"]["ai_cloud_consent"] is False
    st = client.post("/api/ai/key", json={"key": "sk-ant-geheim"}, headers=H)
    assert "sk-ant-geheim" not in st.text and st.json()["has_key"]
    r = client.post("/api/ai/consent", json={"accept": True}, headers=H).json()
    assert r["status"]["cloud_ready"] and r["settings"]["detection"]["ai_consent_date"]
    r = client.post("/api/ai/consent", json={"accept": False}, headers=H).json()
    assert not r["status"]["cloud_ready"] and r["settings"]["detection"]["ai_mode"] == "local"
    assert "sk-ant-geheim" not in client.get("/api/ai/status", headers=H).text


def wait(client, job_id, statuses, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        j = client.get(f"/api/jobs/{job_id}", headers=H).json()
        if j["status"] in statuses:
            return j
        time.sleep(0.2)
    raise AssertionError(j["status"])


def test_editor_ai_tracklist_titles_only(client, state, album_wav, monkeypatch):
    """KI liefert nur Titel ohne Zeiten → globale Segmentierung mit Anzahl als Randbedingung."""
    job_id = client.post("/api/jobs", json={"kind": "split", "path": str(album_wav), "mode": "step"}, headers=H).json()["ids"][0]
    wait(client, job_id, {"review"})
    job = state.jobs.get(job_id)
    job.info["description"] = "Songs: Eins, Zwei, Drei, Vier"
    client.post("/api/ai/key", json={"key": "sk-ant-x"}, headers=H)
    client.post("/api/ai/consent", json={"accept": True}, headers=H)
    fc = FakeClient(answer([t("Eins"), t("Zwei"), t("Drei"), t("Vier", artist="Gast")], album={"title": "Album", "artist": "Band", "year": "2001", "genre": ""}))
    monkeypatch.setattr(ai, "_client", lambda: fc)
    j = client.post(f"/api/jobs/{job_id}/ai-tracklist", headers=H).json()
    assert [x["title"] for x in j["tracks"]] == ["Eins", "Zwei", "Drei", "Vier"]
    starts = [x["start"] for x in j["tracks"]]
    assert abs(starts[1] - 61.75) < 0.2 and abs(starts[2] - 131.75) < 0.2 and abs(starts[3] - 200) < 0.5
    assert j["tracks"][3]["artist"] == "Gast" and j["album"]["year"] == "2001"
    assert j["tracklist_source"] == "ai"
    assert "Kein Audio" in "\n".join(j["log"])


def test_editor_ai_tracklist_blocked_without_consent(client, state, album_wav):
    job_id = client.post("/api/jobs", json={"kind": "split", "path": str(album_wav), "mode": "step"}, headers=H).json()["ids"][0]
    wait(client, job_id, {"review"})
    state.jobs.get(job_id).info["description"] = "x"
    r = client.post(f"/api/jobs/{job_id}/ai-tracklist", headers=H)
    assert r.status_code == 400 and "Modus" in r.json()["error"]


# ------------------------------------------------------------------ MusicBrainz (mit Attrappe)
RELEASE = {
    "id": "11111111-2222-3333-4444-555555555555",
    "title": "Testalbum",
    "date": "2003-05-01",
    "artist-credit": [{"name": "Testband", "joinphrase": ""}],
    "genres": [{"name": "electronic", "count": 3}],
    "release-group": {"first-release-date": "2001", "genres": []},
    "cover-art-archive": {"front": False},
    "media": [{"position": 1, "tracks": [
        {"position": i + 1, "number": str(i + 1), "title": n, "length": int(ms), "artist-credit": [{"name": "Testband"}]}
        for i, (n, ms) in enumerate([("Eins", 63000), ("Zwei", 68000), ("Drei", 70000), ("Vier", 61000)])
    ]}],
}


def test_release_parsing_and_user_agent(monkeypatch):
    seen = {}

    def fake_get(url, contact="", binary=False, timeout=20.0):
        seen["url"] = url
        return RELEASE

    monkeypatch.setattr(musicbrainz, "_get", fake_get)
    rel = musicbrainz.release(RELEASE["id"])
    assert rel["year"] == "2001" and rel["genre"] == "Electronic" and rel["total"] == 262
    assert [x["artist"] for x in rel["tracks"]] == ["", "", "", ""]
    tl = musicbrainz.to_tracklist(rel)
    assert tl.kind == "durations" and tl.durations == [63, 68, 70, 61]
    ua = musicbrainz._user_agent("")
    assert "@" not in ua and ua.startswith("YTMP3Editor/")
    with pytest.raises(AppError):
        musicbrainz.release("kein-mbid")


def test_apply_musicbrainz_lengths_aligns_cuts(client, state, album_wav, monkeypatch):
    monkeypatch.setattr(musicbrainz, "_get", lambda url, contact="", binary=False, timeout=20.0: RELEASE)
    job_id = client.post("/api/jobs", json={"kind": "split", "path": str(album_wav), "mode": "step"}, headers=H).json()["ids"][0]
    wait(client, job_id, {"review"})
    j = client.post(f"/api/jobs/{job_id}/musicbrainz", json={"id": RELEASE["id"], "use_lengths": True, "use_meta": True}, headers=H).json()
    starts = [x["start"] for x in j["tracks"]]
    # MB-Längen weichen 1–2 s ab; die globale Ausrichtung findet trotzdem die echten Übergänge
    assert abs(starts[1] - 61.75) < 0.2 and abs(starts[2] - 131.75) < 0.2 and abs(starts[3] - 200) < 0.5
    assert [x["title"] for x in j["tracks"]] == ["Eins", "Zwei", "Drei", "Vier"]
    assert j["album"]["album"] == "Testalbum" and j["album"]["year"] == "2001"
    assert j["metadata_match"]["id"] == RELEASE["id"] and j["tracklist_source"] == "musicbrainz"


# ------------------------------------------------------------------ Globale Segmentierung
def test_align_durations_robust(album_wav):
    an = analysis.Analyzer(analysis.compute_features(album_wav), analysis.Params())
    for durs in ([62, 69, 68, 61], [58, 73, 66, 65], [65, 66, 70, 61]):
        b = an.align_durations(durs)
        assert [round(x["t"]) for x in b] == [0, 62, 132, 200], durs
    # stark abweichende Länge → ehrlich als unsicher markiert
    b = an.align_durations([55, 80, 60, 67])
    assert min(x["conf"] for x in b) < 80


def test_segment_count(album_wav):
    an = analysis.Analyzer(analysis.compute_features(album_wav), analysis.Params())
    assert [round(x["t"]) for x in an.segment_count(4)] == [0, 62, 132, 200]
    assert [round(x["t"]) for x in an.segment_count(3)] == [0, 62, 132]
