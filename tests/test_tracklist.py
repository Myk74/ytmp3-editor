from ytmp3 import tracklist
from ytmp3.config import DEFAULT_CLEANUP_RULES


def titles(res):
    return [t.title for t in res.tracks]


def test_start_timestamps_leading():
    text = """Tracklist:
00:00 Intro
03:45 Künstler – Zweiter Titel
1:02:03 Dritter Titel
"""
    r = tracklist.parse_text(text, total=4000)
    assert r.kind == "starts"
    assert [t.start for t in r.tracks] == [0, 225, 3723]
    assert titles(r) == ["Intro", "Künstler – Zweiter Titel", "Dritter Titel"]


def test_numbering_and_brackets():
    text = "1. [00:00] Eins\n2. [04:10] Zwei\n3) (08:20) - Drei"
    r = tracklist.parse_text(text, total=700)
    assert titles(r) == ["Eins", "Zwei", "Drei"]
    assert [t.start for t in r.tracks] == [0, 250, 500]


def test_durations_trailing_are_accumulated():
    text = "1. Erster (4:12)\n2. Zweiter (3:30)\n3. Dritter (5:01)"
    r = tracklist.parse_text(text, total=4 * 60 + 12 + 210 + 301)
    assert r.kind == "durations"
    assert [t.start for t in r.tracks] == [0, 252, 462]
    assert titles(r) == ["Erster", "Zweiter", "Dritter"]
    assert not r.warnings


def test_durations_sum_mismatch_warns():
    text = "Erster 4:12\nZweiter 3:30\nDritter 5:01"
    r = tracklist.parse_text(text, total=1000)
    assert r.kind == "durations"
    assert any("Summe der Dauern" in w for w in r.warnings)


def test_ranges():
    text = "00:00 - 03:00 Eins\n03:00 - 06:30 Zwei"
    r = tracklist.parse_text(text, total=400)
    assert [t.start for t in r.tracks] == [0, 180]
    assert titles(r) == ["Eins", "Zwei"]


def test_non_monotonic_starts_are_dropped():
    text = "00:00 A\n05:00 B\n03:00 C\n08:00 D"
    r = tracklist.parse_text(text, total=600)
    assert titles(r) == ["A", "B", "D"] or r.kind == "durations"


def test_single_line_is_not_a_tracklist():
    r = tracklist.parse_text("Live aufgenommen um 20:00 in Berlin", total=3600)
    assert not r.found


def test_chapters():
    ch = [{"start_time": 0, "end_time": 60, "title": "Band - Song A"}, {"start_time": 60, "end_time": 120, "title": "Song B"}]
    r = tracklist.from_chapters(ch)
    assert r.found and r.source == "chapters"
    tracklist.apply_artist_split(r.tracks, True, DEFAULT_CLEANUP_RULES)
    assert r.tracks[0].artist == "Band" and r.tracks[0].title == "Song A"
    assert r.tracks[1].artist is None


def test_cue_sheet():
    cue = '''PERFORMER "Die Band"
TITLE "Das Album"
REM DATE 1999
FILE "album.wav" WAVE
  TRACK 01 AUDIO
    TITLE "Eins"
    INDEX 01 00:00:00
  TRACK 02 AUDIO
    TITLE "Zwei"
    PERFORMER "Gast"
    INDEX 01 03:20:37
'''
    r = tracklist.parse_text(cue)
    assert r.source == "cue"
    assert r.album == {"albumartist": "Die Band", "album": "Das Album", "year": "1999"}
    assert abs(r.tracks[1].start - (200 + 37 / 75)) < 1e-6
    assert r.tracks[1].artist == "Gast"


def test_resolve_order_prefers_chapters():
    info = {
        "chapters": [{"start_time": 0, "title": "A"}, {"start_time": 10, "title": "B"}],
        "description": "00:00 X\n01:00 Y\n02:00 Z",
    }
    assert tracklist.resolve(info, 200).source == "chapters"
    info["chapters"] = None
    assert tracklist.resolve(info, 200).source == "description"
    info["description"] = "nichts"
    calls = []
    res = tracklist.resolve(info, 200, comments_fetcher=lambda: calls.append(1) or [{"text": "0:00 K1\n1:00 K2", "is_pinned": True}])
    assert res.source == "comment" and calls


def test_video_title_parsing():
    r = tracklist.parse_video_title("Queen - A Night at the Opera (1975) [Full Album]", DEFAULT_CLEANUP_RULES)
    assert r == {"year": "1975", "artist": "Queen", "album": "A Night at the Opera"}
    assert tracklist.year_from_description("Provided to YouTube\nReleased on: 2019-05-03") == "2019"
