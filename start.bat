@echo off
rem YTMP3 Editor starten (beim ersten Mal werden die Abhaengigkeiten installiert)
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Erstinstallation - das dauert einen Moment ...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if errorlevel 1 (
    echo Python 3.10 oder neuer wird benoetigt: https://www.python.org/downloads/
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Installation fehlgeschlagen.
    pause
    exit /b 1
  )
)

if /i "%~1"=="--browser" (
  ".venv\Scripts\python.exe" -m ytmp3 --browser
) else (
  start "" ".venv\Scripts\pythonw.exe" -m ytmp3
)
