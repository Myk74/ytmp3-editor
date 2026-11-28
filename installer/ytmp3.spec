# PyInstaller-Spezifikation für YTMP3 Editor (Ordner-Build: dist\YTMP3Editor\YTMP3Editor.exe).
# Nicht direkt aufrufen – installer\build.py setzt Pfade, prüft das Ergebnis und baut danach den Installer.
import re
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo,
    StringFileInfo,
    StringStruct,
    StringTable,
    VarFileInfo,
    VarStruct,
    VSVersionInfo,
)

ROOT = Path(SPECPATH).parent  # noqa: F821 – von PyInstaller gesetzt
INIT = (ROOT / "ytmp3" / "__init__.py").read_text(encoding="utf-8")
VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', INIT).group(1)
NUMS = tuple((list(map(int, re.findall(r"\d+", VERSION)[:4])) + [0, 0, 0, 0])[:4])

version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMS, prodvers=NUMS, mask=0x3F, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([
            StringTable("040704B0", [  # Deutsch, Unicode
                StringStruct("CompanyName", "YTMP3 Editor"),
                StringStruct("FileDescription", "YTMP3 Editor"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", "YTMP3Editor"),
                StringStruct("OriginalFilename", "YTMP3Editor.exe"),
                StringStruct("ProductName", "YTMP3 Editor"),
                StringStruct("ProductVersion", VERSION),
            ])
        ]),
        VarFileInfo([VarStruct("Translation", [0x0407, 1200])]),
    ],
)

datas = [(str(ROOT / "web"), "web")]
datas += collect_data_files("imageio_ffmpeg")  # mitgeliefertes ffmpeg.exe
datas += copy_metadata("yt-dlp")  # Versionsvergleich mit nachgeladenen yt-dlp-Versionen

hiddenimports = collect_submodules("uvicorn") + collect_submodules("send2trash") + ["imageio_ffmpeg.binaries", "keyring.backends.Windows"]

a = Analysis(  # noqa: F821
    [str(ROOT / "installer" / "launcher.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["pytest", "IPython", "matplotlib", "PyQt5", "PyQt6", "PySide2", "PySide6"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="YTMP3Editor",
    icon=str(ROOT / "installer" / "app.ico"),
    version=version_info,
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="YTMP3Editor", upx=False)  # noqa: F821
