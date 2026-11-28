"""Startet den lokalen Dienst und öffnet die Oberfläche als Desktop-Fenster.

Aufruf:  python -m ytmp3            (Desktop-Fenster über pywebview)
         python -m ytmp3 --browser  (im Standard-Browser / Edge-App-Fenster)
         YTMP3Editor.exe            (installierte Version, gleiche Optionen)
"""
from __future__ import annotations

import argparse
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable

from . import APP_NAME, __version__
from .paths import is_frozen, logs_dir, web_dir

APP_ID = "YTMP3Editor"  # Taskleisten-Gruppe – identisch mit der AppUserModelID der Verknüpfungen im Installer
MUTEX_NAME = "YTMP3EditorRunning"  # daran erkennt der Installer ein laufendes Programm (AppMutex)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class JsApi:
    """Wird in pywebview als window.pywebview.api bereitgestellt (native Dialoge)."""

    def __init__(self) -> None:
        # Unterstrich: pywebview gibt nur öffentliche Attribute an JavaScript weiter. Ein öffentliches
        # Fensterobjekt würde rekursiv durchsucht (Endlosschleife über window.native …).
        self._window = None

    def _dialog(self, kind: str):  # type: ignore[no-untyped-def]
        import webview

        fd = getattr(webview, "FileDialog", None)
        if kind == "folder":
            return fd.FOLDER if fd else webview.FOLDER_DIALOG
        return fd.OPEN if fd else webview.OPEN_DIALOG

    def pick(self, kind: str = "audio", multiple: bool = True) -> list[str]:
        from .dialogs import KINDS

        if self._window is None:
            return []
        if kind == "folder":
            res = self._window.create_file_dialog(self._dialog("folder"))
        else:
            types = tuple(f"{label} ({pattern.replace(' ', ';')})" for label, pattern in KINDS.get(kind, KINDS["audio"]))
            res = self._window.create_file_dialog(self._dialog(kind), allow_multiple=multiple, file_types=types)
        if not res:
            return []
        return [str(r) for r in (res if isinstance(res, (list, tuple)) else [res])]


def _open_app_window(url: str) -> bool:
    """Öffnet Edge/Chrome im App-Modus (fensterartig, ohne Adressleiste)."""
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        shutil.which("msedge") or "",
        shutil.which("chrome") or "",
    ]
    for exe in candidates:
        if exe and os.path.isfile(exe):
            subprocess.Popen([exe, f"--app={url}", "--window-size=1400,900"])
            return True
    return False


def _redirect_output() -> None:
    """Ohne Konsole (pythonw, installierte Version) landen Meldungen und Abstürze in logs\\app.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    path = logs_dir() / "app.log"
    try:
        if path.exists() and path.stat().st_size > 1_000_000:
            path.replace(path.with_name("app.old.log"))
        stream = open(path, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 – bleibt bis Programmende offen
    except OSError:
        return
    stream.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} · {APP_NAME} {__version__} ---\n")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def _windows_integration() -> Any:
    """Eigene Taskleisten-Gruppe und Laufzeit-Mutex. Der Rückgabewert muss bis Programmende gehalten werden."""
    if os.name != "nt":
        return None
    import ctypes

    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except Exception:
        pass
    try:
        return ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    except Exception:
        return None


def _selftest(out_file: str) -> int:
    """Prüft, ob alle Bestandteile geladen werden können (für den Build). Schreibt das Ergebnis als JSON."""
    result: dict[str, Any] = {"version": __version__, "frozen": is_frozen(), "errors": []}

    def probe(name: str, fn: Callable[[], Any]) -> None:
        try:
            result[name] = fn()
        except Exception as exc:  # noqa: BLE001 – jede Störung soll im Bericht stehen
            result[name] = f"FEHLER: {exc!r}"
            result["errors"].append(name)

    def need(cond: bool, msg: str) -> None:
        if not cond:
            raise RuntimeError(msg)

    def web() -> str:
        need((web_dir() / "index.html").is_file(), f"index.html fehlt in {web_dir()}")
        return str(web_dir())

    def ytdlp() -> str:
        import yt_dlp
        from yt_dlp.version import __version__ as v

        return f"{v} ({Path(yt_dlp.__file__).parent})"

    def ffmpeg() -> str:
        from .ffmpeg_util import NO_WINDOW, find_ffmpeg

        exe = find_ffmpeg()
        out = subprocess.run([exe, "-hide_banner", "-version"], capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        need(out.returncode == 0, "ffmpeg -version schlug fehl")
        return out.stdout.splitlines()[0]

    def keyring_backend() -> str:
        import keyring

        name = type(keyring.get_keyring()).__name__
        need("fail" not in name.lower() and "null" not in name.lower(), f"kein nutzbarer Schlüsselspeicher ({name})")
        return name

    def desktop() -> str:
        import clr  # noqa: F401 – pythonnet/.NET für das WinForms-Fenster
        import webview
        from webview.platforms import winforms  # noqa: F401

        return getattr(webview, "__version__", "ok")

    def modules() -> str:
        import anthropic
        import mutagen
        import numpy
        import PIL
        import tkinter  # noqa: F401 – Ersatzdialoge

        from . import server  # noqa: F401 – FastAPI, uvicorn, gesamte Pipeline

        return f"numpy {numpy.__version__}, mutagen {mutagen.version_string}, Pillow {PIL.__version__}, anthropic {anthropic.__version__}"

    for name, fn in [("web", web), ("ytdlp", ytdlp), ("ffmpeg", ffmpeg), ("keyring", keyring_backend), ("desktop", desktop), ("modules", modules)]:
        probe(name, fn)
    Path(out_file).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if result["errors"] else 0


def main() -> None:
    parser = argparse.ArgumentParser(prog="ytmp3", description=APP_NAME)
    parser.add_argument("--browser", action="store_true", help="im Browser statt im Desktop-Fenster öffnen")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--host", default="127.0.0.1", help="Adresse des Dienstes (im Docker-Container 0.0.0.0)")
    parser.add_argument("--no-open", action="store_true", help="nur den Dienst starten")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--check-ytdlp", metavar="ORDNER", help=argparse.SUPPRESS)
    parser.add_argument("--selftest", metavar="DATEI", help=argparse.SUPPRESS)
    args = parser.parse_args()

    from . import ytdlp_update

    if args.check_ytdlp:
        sys.exit(ytdlp_update.check(args.check_ytdlp))
    if is_frozen():
        try:
            ytdlp_update.activate()  # vor dem ersten import yt_dlp
        except Exception:
            pass
    if args.selftest:
        sys.exit(_selftest(args.selftest))

    _redirect_output()
    mutex = _windows_integration()  # noqa: F841 – Handle bleibt bis Programmende offen

    import uvicorn

    from .server import AppState, allowed_hosts_for, create_app

    token = secrets.token_urlsafe(24)
    state = AppState()
    state.auto_update_ytdlp()
    app = create_app(state, token, allowed_hosts=allowed_hosts_for(args.host))
    port = args.port or _free_port()
    config = uvicorn.Config(app, host=args.host, port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(200):
        if server.started:
            break
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}/"
    if args.host in ("0.0.0.0", "::", ""):
        print(f"{APP_NAME} {__version__} läuft auf Port {port} – im Browser: http://<IP-oder-Name-des-Servers>:{port}/")
    else:
        print(f"{APP_NAME} {__version__} läuft unter http://{args.host}:{port}/")

    def stop() -> None:
        state.jobs.shutdown()
        server.should_exit = True

    if args.no_open:
        try:
            thread.join()
        except KeyboardInterrupt:
            stop()
        return

    if not args.browser:
        try:
            import webview

            api = JsApi()
            window = webview.create_window(
                APP_NAME, url, js_api=api, width=1400, height=900, min_size=(1000, 680),
                background_color="#0d0f15", text_select=True,
            )
            api._window = window
            webview.start()
            stop()
            return
        except Exception as exc:  # pywebview nicht verfügbar → Browser
            print(f"Desktop-Fenster nicht verfügbar ({exc}) – öffne im Browser.")

    if not _open_app_window(url):
        webbrowser.open(url)
    print("Zum Beenden Strg+C drücken.")
    try:
        while thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        stop()


if __name__ == "__main__":
    main()
