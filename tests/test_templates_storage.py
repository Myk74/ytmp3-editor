from pathlib import Path

from ytmp3 import storage, tracklist
from ytmp3.templates import render, unknown_placeholders
from ytmp3.textclean import apply_case, apply_cleanup, split_artist_title

CTX = {"artist": "AC/DC", "album": "Back in Black", "albumartist": "AC/DC", "year": "1980", "track": 3, "title": "Hells Bells?", "url": ""}


def test_render_basics():
    assert render("{Nr:02} - {Titel}", CTX) == "03 - Hells Bells?"
    assert render("{Album} ({Jahr})", CTX) == "Back in Black (1980)"
    assert render("{Genre|\"Unbekannt\"}", CTX) == "Unbekannt"
    assert render("{Komponist|Künstler}", CTX) == "AC/DC"
    assert render("Quelle: {URL}", CTX) == "Quelle: "
    assert render("Quelle: {URL}", CTX, require_value=True) == ""
    assert render("fest", CTX, require_value=True) == "fest"


def test_unknown_placeholders():
    assert unknown_placeholders("{Künstler}/{Albm}/{Nr:02}") == ["Albm"]


def test_build_path_sanitizes_values_not_folders(tmp_path):
    p = storage.build_path(tmp_path, "{Künstler}/{Album} ({Jahr})/{Nr:02} - {Titel}", CTX, ".mp3")
    assert p == tmp_path / "AC-DC" / "Back in Black (1980)" / "03 - Hells Bells.mp3"


def test_build_path_skips_empty_folder_and_reserved(tmp_path):
    ctx = dict(CTX, album="", title="CON")
    p = storage.build_path(tmp_path, "{Künstler}/{Album}/{Titel}", ctx, ".mp3")
    assert p == tmp_path / "AC-DC" / "CON_.mp3"


def test_build_path_shortens_long_paths(tmp_path):
    ctx = dict(CTX, title="x" * 300, album="y" * 200)
    p = storage.build_path(tmp_path, "{Album}/{Titel}", ctx, ".mp3", max_path=len(str(tmp_path)) + 120)
    assert len(str(p)) <= len(str(tmp_path)) + 120
    assert p.suffix == ".mp3"


def test_conflicts(tmp_path):
    f = tmp_path / "a.mp3"
    f.write_bytes(b"x")
    assert storage.resolve_conflict(f, "overwrite") == f
    assert storage.resolve_conflict(f, "skip") is None
    assert storage.resolve_conflict(f, "rename") == tmp_path / "a (2).mp3"
    new = tmp_path / "b.mp3"
    assert storage.resolve_conflict(new, "rename", {str(new).lower()}) == tmp_path / "b (2).mp3"


def test_cue_roundtrip():
    album = {"album": "Album", "albumartist": "Band", "year": "2000"}
    tracks = [{"title": "Eins", "start": 0}, {"title": "Zwei", "start": 125.5, "artist": "Gast"}]
    res = tracklist.parse_cue(storage.cue_text(album, tracks, "album.mp3"))
    assert [t.title for t in res.tracks] == ["Eins", "Zwei"]
    assert abs(res.tracks[1].start - 125.5) < 0.02
    assert res.album["album"] == "Album"


def test_m3u(tmp_path):
    entries = [{"path": str(tmp_path / "x" / "01.mp3"), "duration": 61.2, "artist": "A", "title": "T"}]
    m3u = storage.write_m3u(tmp_path / "x" / "list.m3u8", entries)
    text = m3u.read_text(encoding="utf-8")
    assert "#EXTINF:61,A - T" in text and "01.mp3" in text


def test_text_cleanup_and_case():
    rules = ["(Official Video)", "[HD]", "regex:\\s*\\(\\d{4} Remaster\\)"]
    assert apply_cleanup("Song (Official Video) [HD]", rules) == "Song"
    assert apply_cleanup("Song (2011 Remaster)", rules) == "Song"
    assert apply_case("the dark side of the moon", "title") == "The Dark Side of the Moon"
    assert split_artist_title("Pink Floyd – Time") == ("Pink Floyd", "Time")
    assert split_artist_title("Time") == (None, "Time")
