import shutil

import pytest
from mutagen.id3 import ID3

from ytmp3 import tagger
from ytmp3.config import DEFAULT_SETTINGS
from ytmp3.cover import make_cover

TAGS = {
    "title": "Grüße – Ünïcödé", "artist": "Künstler", "album": "Album", "albumartist": "Band",
    "track": "3/12", "year": "1999", "genre": "Rock", "comment": "Quelle: https://x", "url": "https://x",
    "disc": "1/2", "composer": "Komponist", "bpm": "120",
}


def _cover():
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    im = Image.new("RGB", (640, 360), "black")
    im.paste(Image.new("RGB", (360, 360), "red"), (140, 0))
    im.save(buf, "PNG")
    return buf.getvalue()


def test_make_cover_trims_bars_and_squares():
    data = make_cover(_cover(), size=200)
    from io import BytesIO

    from PIL import Image

    im = Image.open(BytesIO(data))
    assert im.size == (200, 200)
    r, g, b = im.getpixel((5, 100))
    assert r > 200 and g < 60  # schwarze Balken entfernt


@pytest.mark.parametrize("fmt", ["mp3", "m4a", "opus", "flac"])
def test_write_read_roundtrip(fmt, short_files, tmp_path):
    f = shutil.copy(short_files[fmt], tmp_path / f"t.{fmt}")
    cover = make_cover(_cover(), 300)
    tagger.write_tags(f, TAGS, cover=cover, clear=True, replaygain={"REPLAYGAIN_TRACK_GAIN": "-3.00 dB"})
    r = tagger.read_tags(f)
    for k in ("title", "artist", "album", "albumartist", "track", "year", "genre", "comment", "composer"):
        assert r["tags"][k] == TAGS[k], (fmt, k, r["tags"][k])
    assert r["has_cover"]
    assert tagger.read_cover(f)[:3] == b"\xff\xd8\xff"
    # leerer Wert löscht, KEEP behält das Cover
    tagger.write_tags(f, {"genre": ""})
    r = tagger.read_tags(f)
    assert r["tags"]["genre"] == "" and r["has_cover"]
    tagger.write_tags(f, {}, cover=None)
    assert not tagger.read_tags(f)["has_cover"]


def test_id3_versions(short_files, tmp_path):
    f = shutil.copy(short_files["mp3"], tmp_path / "v.mp3")
    tagger.write_tags(f, TAGS, id3_version="2.3", clear=True)
    assert ID3(f).version[:2] == (2, 3)
    tagger.write_tags(f, TAGS, id3_version="2.4", encoding="utf8", clear=True)
    assert ID3(f).version[:2] == (2, 4)
    assert tagger.read_tags(f)["tags"]["title"] == TAGS["title"]


def test_compute_tags_templates():
    s = DEFAULT_SETTINGS["tags"]
    ctx = {"title": "T", "artist": "A", "album": "Al", "albumartist": "AA", "track": 2, "tracktotal": 9, "year": "", "genre": "", "url": ""}
    tags = tagger.compute_tags(s, ctx)
    assert tags["track"] == "2/9"
    assert "comment" not in tags and "url" not in tags and "year" not in tags
