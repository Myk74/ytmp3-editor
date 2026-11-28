"""Versionierung, Pfade der installierten Version und yt-dlp-Aktualisierung (ohne Netzwerk)."""
import hashlib
import importlib.util
import io
import sys
import zipfile
from pathlib import Path

import pytest

import ytmp3
from ytmp3 import paths, ytdlp_update
from ytmp3.errors import AppError

ROOT = Path(__file__).resolve().parent.parent


def load_version_tool():
    spec = importlib.util.spec_from_file_location("version_tool", ROOT / "tools" / "version.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_wheel(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()


# ---------- Versionsnummer ----------

def test_version_single_source_matches_changelog():
    vt = load_version_tool()
    v = vt.current((ROOT / "ytmp3" / "__init__.py").read_text(encoding="utf-8"))
    assert v == ytmp3.__version__
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert vt.UNRELEASED in changelog
    assert f"## [{v}]" in changelog, "jede Version braucht einen Eintrag im Änderungsprotokoll"


def test_bump_rules():
    vt = load_version_tool()
    assert vt.bump("1.2.3", "patch") == "1.2.4"
    assert vt.bump("1.2.3", "minor") == "1.3.0"
    assert vt.bump("1.2.3", "major") == "2.0.0"
    assert vt.bump("1.2.3", "1.5.0") == "1.5.0"
    with pytest.raises(SystemExit):
        vt.bump("1.2.3", "groß")


def test_release_changelog_moves_unreleased_entries():
    vt = load_version_tool()
    text = "# Log\n\n## [Unveröffentlicht]\n\n### Neu\n- Etwas\n\n## [1.0.0] – 2026-01-01\n- Alt\n"
    assert vt.unreleased_entries(text) == "### Neu\n- Etwas"
    out = vt.release_changelog(text, "1.1.0", "2026-02-02")
    assert out.index("## [Unveröffentlicht]") < out.index("## [1.1.0] – 2026-02-02") < out.index("- Etwas") < out.index("## [1.0.0]")
    assert vt.unreleased_entries(out) == ""
    with pytest.raises(SystemExit):
        vt.release_changelog(out, "1.1.0", "2026-02-02")
    init = 'x = 1\n__version__ = "1.0.0"\n'
    assert vt.set_version(init, "1.1.0") == 'x = 1\n__version__ = "1.1.0"\n'


# ---------- installierte Version ----------

def test_web_dir_in_frozen_build(monkeypatch, tmp_path):
    assert (paths.web_dir() / "index.html").is_file()
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    assert paths.is_frozen()
    assert paths.web_dir() == tmp_path / "web"


# ---------- yt-dlp nachladen ----------

def test_parse_version_orders_ytdlp_releases():
    pv = ytdlp_update.parse_version
    assert pv("2026.10.26") < pv("2026.11.2") < pv("2026.11.2.1")
    assert pv("2026.11.02") == pv("2026.11.2")
    assert pv(None) < pv("2020.1.1")
    assert pv("nicht installiert") == ()


def _overlay(version: str, checked: bool = True) -> Path:
    d = paths.packages_dir() / f"yt-dlp-{version}"
    (d / "yt_dlp").mkdir(parents=True)
    (d / "yt_dlp" / "__init__.py").write_text("", encoding="utf-8")
    if checked:
        (d / ytdlp_update.MARKER).write_text(version, encoding="utf-8")
    return d


def test_activate_prefers_newest_checked_overlay(monkeypatch):
    monkeypatch.setattr(ytdlp_update, "bundled_version", lambda: "2026.10.26")
    monkeypatch.setattr(sys, "path", list(sys.path))
    old = _overlay("2026.10.1")
    new = _overlay("2026.11.5")
    unchecked = _overlay("2026.12.1", checked=False)
    assert ytdlp_update.activate() == "2026.11.5"
    assert sys.path[0] == str(new)
    assert not old.exists() and not unchecked.exists() and new.exists()


def test_activate_ignores_overlay_older_than_bundled(monkeypatch):
    monkeypatch.setattr(ytdlp_update, "bundled_version", lambda: "2026.12.1")
    monkeypatch.setattr(sys, "path", list(sys.path))
    stale = _overlay("2026.11.5")
    before = list(sys.path)
    assert ytdlp_update.activate() is None
    assert sys.path == before
    assert not stale.exists()


def test_extract_only_package_and_rejects_bad_paths(tmp_path):
    good = make_wheel({"yt_dlp/__init__.py": "x = 1", "yt_dlp/sub/mod.py": "", "yt_dlp-1.dist-info/METADATA": "", "other.py": ""})
    ytdlp_update.extract(good, tmp_path / "ok")
    files = sorted(p.relative_to(tmp_path / "ok").as_posix() for p in (tmp_path / "ok").rglob("*") if p.is_file())
    assert files == ["yt_dlp/__init__.py", "yt_dlp/sub/mod.py"]
    with pytest.raises(AppError):
        ytdlp_update.extract(make_wheel({"yt_dlp/__init__.py": "", "yt_dlp/../../boese.py": ""}), tmp_path / "bad")
    assert not (tmp_path / "boese.py").exists()
    with pytest.raises(AppError):
        ytdlp_update.extract(make_wheel({"yt_dlp/version.py": ""}), tmp_path / "incomplete")


def _fake_pypi(monkeypatch, latest: str, wheel: bytes, digest: str | None = None):
    meta = {
        "info": {"version": latest},
        "urls": [
            {"packagetype": "sdist", "filename": f"yt_dlp-{latest}.tar.gz", "url": "https://files.pythonhosted.org/x.tar.gz", "digests": {"sha256": "0"}},
            {"packagetype": "bdist_wheel", "filename": f"yt_dlp-{latest}-py3-none-any.whl",
             "url": f"https://files.pythonhosted.org/packages/yt_dlp-{latest}-py3-none-any.whl",
             "digests": {"sha256": digest or hashlib.sha256(wheel).hexdigest()}},
        ],
    }
    monkeypatch.setattr(ytdlp_update, "_get_json", lambda url: meta)
    monkeypatch.setattr(ytdlp_update, "_request", lambda url, timeout: wheel)
    monkeypatch.setattr("ytmp3.downloader.ytdlp_version", lambda: "2026.10.26")


def test_update_installs_checked_overlay(monkeypatch):
    wheel = make_wheel({"yt_dlp/__init__.py": "", "yt_dlp/version.py": "__version__ = '2026.11.5'"})
    _fake_pypi(monkeypatch, "2026.11.5", wheel)
    checked = []
    monkeypatch.setattr(ytdlp_update, "_verify", lambda d: checked.append(d))
    res = ytdlp_update.update()
    assert res == {"before": "2026.10.26", "after": "2026.11.5", "restart_needed": "True"}
    target = paths.packages_dir() / "yt-dlp-2026.11.5"
    assert (target / ytdlp_update.MARKER).is_file() and (target / "yt_dlp" / "version.py").is_file()
    assert checked and checked[0].name.startswith(".tmp-")
    # zweiter Aufruf: nichts Neues, aber Neustart steht noch aus
    assert ytdlp_update.update() == {"before": "2026.10.26", "after": "2026.11.5", "restart_needed": "True"}


def test_update_rejects_wrong_checksum_and_failed_check(monkeypatch):
    wheel = make_wheel({"yt_dlp/__init__.py": ""})
    _fake_pypi(monkeypatch, "2026.11.5", wheel, digest="00" * 32)
    with pytest.raises(AppError, match="Prüfsumme"):
        ytdlp_update.update()
    _fake_pypi(monkeypatch, "2026.11.5", wheel)

    def failing(d):
        raise AppError("Die neue yt-dlp-Version ließ sich nicht laden – die bisherige bleibt aktiv.")

    monkeypatch.setattr(ytdlp_update, "_verify", failing)
    with pytest.raises(AppError, match="nicht laden"):
        ytdlp_update.update()
    assert list(paths.packages_dir().iterdir()) == []


def test_update_when_already_current(monkeypatch):
    _fake_pypi(monkeypatch, "2026.10.26", b"")
    assert ytdlp_update.update() == {"before": "2026.10.26", "after": "2026.10.26", "restart_needed": "False"}


def test_check_loads_overlay_from_directory(tmp_path, monkeypatch):
    pkg = tmp_path / "yt_dlp"
    pkg.mkdir()
    (pkg / "__init__.py").write_text(
        "class YoutubeDL:\n    def __init__(self, opts): pass\n    def __enter__(self): return self\n    def __exit__(self, *a): pass\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "path", list(sys.path))
    saved = {k: v for k, v in sys.modules.items() if k == "yt_dlp" or k.startswith("yt_dlp.")}
    for k in saved:
        del sys.modules[k]
    try:
        assert ytdlp_update.check(str(tmp_path)) == 0
    finally:
        for k in [k for k in sys.modules if k == "yt_dlp" or k.startswith("yt_dlp.")]:
            del sys.modules[k]
        sys.modules.update(saved)
