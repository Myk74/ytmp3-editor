@echo off
rem YTMP3 Editor im Docker-Container starten und im Browser oeffnen.
rem   docker-start.bat          baut das Image, startet den Container, oeffnet http://localhost:8765/
rem   docker-start.bat stop     Container beenden
rem Alle lokalen Laufwerke (ausser C:) und der eigene Benutzerordner sind im Programm waehlbar.
setlocal
cd /d "%~dp0"

where docker >nul 2>nul || (
  echo Docker wurde nicht gefunden. Bitte Docker Desktop installieren: https://www.docker.com/products/docker-desktop/
  pause
  exit /b 1
)
docker info >nul 2>nul || (
  echo Docker Desktop laeuft nicht. Bitte Docker Desktop starten und erneut versuchen.
  pause
  exit /b 1
)

if /i "%~1"=="stop" (
  docker compose down
  exit /b %errorlevel%
)

powershell -NoProfile -ExecutionPolicy Bypass -File "tools\docker-drives.ps1"
if errorlevel 1 (
  echo Die Laufwerksliste konnte nicht erstellt werden.
  pause
  exit /b 1
)

docker compose up -d --build
if errorlevel 1 (
  echo Der Container konnte nicht gestartet werden.
  pause
  exit /b 1
)

echo Warte auf den Dienst ...
for /l %%i in (1,1,40) do (
  curl -s -o nul http://localhost:8765/ && goto :open
  timeout /t 1 /nobreak >nul
)
:open
start "" http://localhost:8765/
echo YTMP3 Editor laeuft unter http://localhost:8765/
