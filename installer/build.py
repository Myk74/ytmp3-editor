"""Baut YTMP3 Editor als eigenständiges Programm und den Windows-Installer.

    build.bat                  Tests → Programm (PyInstaller) → Selbsttest → Installer (Inno Setup)
    build.bat --skip-tests
    build.bat --no-installer   nur dist\\YTMP3Editor\\ (ohne Inno Setup)

Ergebnis: dist\\YTMP3Editor-Setup-<Version>.exe
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "installer"
DIST = ROOT / "dist"
WORK = ROOT / "build"


def version() -> str:
    text = (ROOT / "ytmp3" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def step(msg: str) -> None:
    print(f"\n==> {msg}", flush=True)


def run(cmd: list, **kw) -> None:  # type: ignore[type-arg]
    print("    " + " ".join(f'"{c}"' if " " in str(c) else str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def find_iscc() -> Path | None:
    candidates = [
        os.environ.get("ISCC"),
        shutil.which("iscc"),
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"),
        os.path.expandvars(r"%ProgramFiles%\Inno Setup 6\ISCC.exe"),
    ]
    for c in candidates:
        if c and Path(c).is_file():
            return Path(c)
    return None


def selftest(exe: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="ytmp3-selftest-") as td:
        out = Path(td) / "selftest.json"
        env = os.environ | {"YTMP3_HOME": td}  # echte Einstellungen bleiben unberührt
        code = subprocess.run([str(exe), "--selftest", str(out)], env=env, timeout=300).returncode
        if not out.is_file():
            raise SystemExit(f"Selbsttest lieferte kein Ergebnis (Code {code}).")
        res = json.loads(out.read_text(encoding="utf-8"))
    for key, value in res.items():
        if key != "errors":
            print(f"    {key:<8} {value}")
    if res.get("errors") or code != 0:
        raise SystemExit(f"Selbsttest fehlgeschlagen: {', '.join(res.get('errors') or ['?'])}")


def main() -> None:
    parser = argparse.ArgumentParser(description="YTMP3 Editor bauen")
    parser.add_argument("--skip-tests", action="store_true", help="pytest überspringen")
    parser.add_argument("--no-installer", action="store_true", help="nur das Programm bauen, keinen Installer")
    args = parser.parse_args()
    v = version()
    started = time.time()
    print(f"YTMP3 Editor {v}")

    if not args.skip_tests:
        step("Tests")
        run([sys.executable, "-m", "pytest", "-q"], cwd=ROOT)

    if not (HERE / "app.ico").is_file():
        step("Programmsymbol erzeugen")
        run([sys.executable, HERE / "make_icon.py"])

    step("Programm bauen (PyInstaller)")
    run(
        [sys.executable, "-m", "PyInstaller", HERE / "ytmp3.spec", "--noconfirm", "--clean",
         "--distpath", DIST, "--workpath", WORK / "pyinstaller", "--log-level", "WARN"],
        cwd=ROOT,
    )
    exe = DIST / "YTMP3Editor" / "YTMP3Editor.exe"

    step("Selbsttest des gebauten Programms")
    selftest(exe)

    if args.no_installer:
        print(f"\nFertig: {exe}")
        return

    step("Installer bauen (Inno Setup)")
    iscc = find_iscc()
    if iscc is None:
        raise SystemExit(
            "Inno Setup 6 wurde nicht gefunden. Installation (ohne Administratorrechte):\n"
            "    winget install --id JRSoftware.InnoSetup -e --scope user\n"
            "Alternativ den Pfad zu ISCC.exe in der Umgebungsvariable ISCC angeben."
        )
    run([iscc, f"/DAppVersion={v}", "/Qp", HERE / "YTMP3Editor.iss"])
    setup = DIST / f"YTMP3Editor-Setup-{v}.exe"
    size = setup.stat().st_size / 1024 / 1024
    print(f"\nFertig nach {time.time() - started:.0f} s: {setup} ({size:.0f} MB)")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"\nBuild fehlgeschlagen (Code {exc.returncode}).") from None
