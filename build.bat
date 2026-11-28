@echo off
rem Baut das eigenstaendige Programm und den Installer: dist\YTMP3Editor-Setup-<Version>.exe
rem Optionen: --skip-tests  --no-installer
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Bitte zuerst einmal start.bat ausfuehren - das legt die Python-Umgebung an.
  goto :fail
)
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements-build.txt
if errorlevel 1 goto :fail
".venv\Scripts\python.exe" installer\build.py %*
if errorlevel 1 goto :fail
call :maybe_pause
exit /b 0

:fail
echo.
echo Build fehlgeschlagen.
call :maybe_pause
exit /b 1

:maybe_pause
rem Nur bei Doppelklick warten, nicht in einer offenen Konsole
echo %cmdcmdline% | find /i "%~0" >nul && pause
exit /b 0
