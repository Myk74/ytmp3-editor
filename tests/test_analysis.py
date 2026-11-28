import time

from ytmp3 import analysis


def test_features_and_silence(album_wav):
    t0 = time.time()
    f = analysis.compute_features(album_wav)
    assert time.time() - t0 < 10
    assert abs(f.duration - 262) < 0.1
    an = analysis.Analyzer(f, analysis.Params())
    # Pausen bei 60–62 s und 130–132 s sowie 2 s Stille am Ende
    assert len(an.silences) == 3
    assert abs(an.silences[0].start - 60) < 0.2 and abs(an.silences[0].end - 62) < 0.2
    assert abs(an.silences[2].end - 262) < 0.1


def test_snap_to_silence_and_transition(album_wav):
    f = analysis.compute_features(album_wav)
    an = analysis.Analyzer(f, analysis.Params())
    for offset in (-4, 3):
        b = an.refine([0, 60 + offset, 132 + offset, 200 + offset], "description")
        assert b[0] == {"t": 0.0, "conf": 100, "reason": "start"}
        assert b[1]["reason"] == "silence" and abs(b[1]["t"] - 61.75) < 0.1 and b[1]["conf"] >= 80
        assert b[2]["reason"] == "silence" and abs(b[2]["t"] - 131.75) < 0.1
        # nahtloser Übergang: an den Klangwechsel verschoben
        assert b[3]["reason"] == "transition" and abs(b[3]["t"] - 200) < 0.3


def test_durations_snap_sequentially(album_wav):
    f = analysis.compute_features(album_wav)
    an = analysis.Analyzer(f, analysis.Params())
    # Dauern, die sich aufsummieren: Fehler addieren sich nicht, weil nacheinander eingerastet wird
    b = an.refine([0, 64, 134, 203], "description", kind="durations")
    assert abs(b[1]["t"] - 61.75) < 0.1 and abs(b[2]["t"] - 131.75) < 0.1


def test_auto_segment_without_tracklist(album_wav):
    f = analysis.compute_features(album_wav)
    an = analysis.Analyzer(f, analysis.Params())
    plain = an.auto_segment()
    assert [round(b["t"]) for b in plain] == [0, 62, 132]
    with_count = an.auto_segment(expected=4)
    assert len(with_count) == 4 and abs(with_count[3]["t"] - 200) < 1.0
    assert with_count[3]["conf"] < 80  # ohne Trackliste und ohne Pause → Prüfung


def test_trim_bounds(album_wav):
    f = analysis.compute_features(album_wav)
    an = analysis.Analyzer(f, analysis.Params())
    s, e = an.trim_bounds(55, 70, -50)
    assert s == 55 and abs(e - 70) < 0.01  # Ende liegt im Klang
    s, e = an.trim_bounds(59, 75, -50)
    assert s == 59 and e == 75
    s, e = an.trim_bounds(60.5, 75, -50)
    assert abs(s - 61.95) < 0.15
