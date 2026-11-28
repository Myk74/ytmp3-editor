"""Versionsnummer anzeigen oder erhöhen (Semantic Versioning: MAJOR.MINOR.PATCH).

    python tools/version.py                      aktuelle Version anzeigen
    python tools/version.py patch                1.0.0 → 1.0.1   (Fehlerbehebungen)
    python tools/version.py minor                1.0.0 → 1.1.0   (neue Funktionen)
    python tools/version.py major                1.0.0 → 2.0.0   (grundlegende Änderungen)
    python tools/version.py 1.4.0                bestimmte Version setzen
    python tools/version.py minor --tag          zusätzlich committen und Git-Tag v1.1.0 anlegen

Geändert werden ytmp3/__init__.py (einzige Quelle der Versionsnummer) und CHANGELOG.md: Der Abschnitt
„Unveröffentlicht“ wird zur neuen Version mit heutigem Datum, darüber entsteht ein leerer neuer Abschnitt.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INIT = ROOT / "ytmp3" / "__init__.py"
CHANGELOG = ROOT / "CHANGELOG.md"
VERSION_RE = re.compile(r'^__version__ = "(\d+)\.(\d+)\.(\d+)"$', re.M)
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
UNRELEASED = "## [Unveröffentlicht]"


def current(init_text: str) -> str:
    m = VERSION_RE.search(init_text)
    if not m:
        raise SystemExit("Keine Versionsnummer in ytmp3/__init__.py gefunden.")
    return ".".join(m.groups())


def bump(version: str, part: str) -> str:
    if SEMVER_RE.match(part):
        return part
    major, minor, patch = map(int, version.split("."))
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise SystemExit(f"Unbekannte Angabe „{part}“ – erlaubt: major, minor, patch oder X.Y.Z")


def set_version(init_text: str, version: str) -> str:
    return VERSION_RE.sub(f'__version__ = "{version}"', init_text, count=1)


def unreleased_entries(changelog: str) -> str:
    start = changelog.index(UNRELEASED) + len(UNRELEASED)
    nxt = changelog.find("\n## [", start)
    return changelog[start: nxt if nxt != -1 else len(changelog)].strip()


def release_changelog(changelog: str, version: str, date: str) -> str:
    if UNRELEASED not in changelog:
        raise SystemExit(f"CHANGELOG.md enthält keinen Abschnitt „{UNRELEASED}“.")
    if f"## [{version}]" in changelog:
        raise SystemExit(f"Version {version} steht bereits in CHANGELOG.md.")
    return changelog.replace(UNRELEASED, f"{UNRELEASED}\n\n## [{version}] – {date}", 1)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):  # Windows-Konsole (cp1252) kennt „→“ nicht
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="Versionsnummer von YTMP3 Editor anzeigen oder erhöhen")
    parser.add_argument("part", nargs="?", help="major, minor, patch oder eine Version X.Y.Z")
    parser.add_argument("--tag", action="store_true", help="Änderung committen und Git-Tag vX.Y.Z anlegen")
    args = parser.parse_args()

    init_text = INIT.read_text(encoding="utf-8")
    old = current(init_text)
    if not args.part:
        print(old)
        return
    new = bump(old, args.part)
    if tuple(map(int, new.split("."))) <= tuple(map(int, old.split("."))):
        raise SystemExit(f"Die neue Version {new} muss größer sein als {old}.")

    changelog = CHANGELOG.read_text(encoding="utf-8")
    if not unreleased_entries(changelog):
        print(f"Hinweis: Im Abschnitt „{UNRELEASED}“ stehen keine Einträge.", file=sys.stderr)
    CHANGELOG.write_text(release_changelog(changelog, new, dt.date.today().isoformat()), encoding="utf-8")
    INIT.write_text(set_version(init_text, new), encoding="utf-8")
    print(f"Version {old} → {new}")

    if args.tag:
        files = [str(INIT.relative_to(ROOT)), str(CHANGELOG.relative_to(ROOT))]
        subprocess.run(["git", "commit", "-m", f"Version {new}", "--", *files], cwd=ROOT, check=True)
        subprocess.run(["git", "tag", "-a", f"v{new}", "-m", f"Version {new}"], cwd=ROOT, check=True)
        print(f"Commit und Tag v{new} angelegt. Installer bauen: build.bat")
    else:
        print("Nächste Schritte: Änderungen committen, git tag -a v" + new + ", dann build.bat")


if __name__ == "__main__":
    main()
