# Änderungsprotokoll

Alle nennenswerten Änderungen an YTMP3 Editor. Aufbau nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionsnummern nach [Semantic Versioning](https://semver.org/lang/de/):

- **MAJOR** – grundlegende Änderungen (z. B. Einstellungen müssen neu angelegt werden)
- **MINOR** – neue Funktionen
- **PATCH** – Fehlerbehebungen

Neue Einträge kommen unter „Unveröffentlicht“; `python tools/version.py minor` macht daraus eine Version.

## [Unveröffentlicht]

## [1.3.0] – 2026-11-28

### Neu
- **Für Handy und Tablet optimiert:** Navigation als ausklappbares Menü (☰, Wischen nach links schließt es), auf Tablets im Querformat schmale Symbolleiste; alle Seiten ohne seitliches Scrollen; Dialoge als Blatt von unten; größere Tippflächen; Eingabefelder ohne automatisches Hineinzoomen (iPhone); Rücksicht auf Notch und Home-Leiste
- **Wellenform per Finger:** Tippen = Springen, Marke ziehen, Wischen verschiebt die Ansicht, Doppeltippen setzt eine Marke, zwei Finger zoomen; Marken sind mit dem Finger leichter zu greifen
- Tooltips auf Touch-Geräten per langem Drücken statt Hover; Aktionen, die am PC erst beim Überfahren erscheinen, sind auf Touch-Geräten immer sichtbar
- Statusleiste des Handys passt sich dem hellen/dunklen Design an; „Zum Startbildschirm hinzufügen“ öffnet die App ohne Browserleiste

## [1.2.1] – 2026-11-28

### Behoben
- Docker: Das Protokoll meldete beim Start „läuft unter http://127.0.0.1:8765/“, obwohl der Dienst im ganzen Netzwerk erreichbar ist; jetzt steht dort der Port mit Hinweis auf die Server-Adresse

## [1.2.0] – 2026-11-28

### Geändert
- **Docker ist ein reiner Server-Container:** keine Beschränkung auf `localhost`/`127.0.0.1` mehr – Zugriff über IP, Gerätenamen, Handy und Reverse-Proxy (z. B. Synology) funktioniert ohne Einstellung. `YTMP3_ALLOWED_HOSTS` ist nur noch eine optionale Einschränkung
- Docker: normale Linux-Pfade statt Windows-Laufwerksanzeige; Standard-Volumes `/data` (Einstellungen) und `/music` (Zielordner); `docker-compose.yml` vereinfacht, Port im Netzwerk freigegeben
- Das Windows-Desktop-Programm bleibt aus Sicherheitsgründen nur lokal (127.0.0.1) erreichbar

## [1.1.2] – 2026-11-28

### Neu
- Docker: Ordner unter `/host` dürfen Namen statt Laufwerksbuchstaben haben (z. B. `/volume1/music:/host/Musik`); sie erscheinen im Programm als „Musik“ mit Pfaden wie `Musik:\YTMP3`

## [1.1.1] – 2026-11-28

### Neu
- Umgebungsvariable `YTMP3_ALLOWED_HOSTS`: Zugriff auf den Container über die IP oder den Namen eines NAS/Servers im Heimnetz (bisher nur `localhost`, sonst „Forbidden“)

## [1.1.0] – 2026-11-28

### Neu
- **Duplikate finden** (neuer Menüpunkt): durchsucht einen Ordner nach doppelten und ähnlichen MP3-Dateien – gleicher Inhalt, gleiche Audiodaten mit anderen Tags, ähnlicher Klang (akustischer Fingerabdruck, erkennt auch andere Bitrate/Format), gleiche Tags, ähnlicher Dateiname. Ergebnis in Gruppen mit Empfehlung, welche Datei bleibt, Anhören direkt in der Liste, Entfernen nur nach Auswahl und Bestätigung (Papierkorb, Ordner `_Duplikate` mit Rückgängig oder endgültig)
- **Docker:** `Dockerfile`, `docker-compose.yml` und `docker-start.bat` – die App läuft als Container, Oberfläche im Browser unter http://localhost:8765. Alle lokalen Laufwerke und der Benutzerordner sind eingebunden und werden als Windows-Pfade angezeigt
- **Fertiges Docker-Image** auf `ghcr.io` und Docker Hub (`linux/amd64`, `linux/arm64`), automatisch gebaut über GitHub Actions; Docker-Compose-Anleitung in der README
- Ordnerauswahl in der Oberfläche, wenn kein Windows-Dialog verfügbar ist (z. B. im Container)
- Startoption `--host` und Umgebungsvariablen `YTMP3_MUSIC_DIR`, `YTMP3_BROWSE_ROOT`, `YTMP3_HOST_ROOT`, `YTMP3_CONTAINER`
- Neue Abhängigkeit `Send2Trash` (Papierkorb unter Windows)

### Behoben
- Tag-Editor: Bei mehreren markierten Dateien mit „verschiedenen Werten“ ließ sich ein Feld (z. B. Tracknummer) nicht für alle leeren. Jedes Feld hat jetzt „Leeren“ (×) und „Wiederherstellen“; geänderte bzw. zu löschende Felder sind markiert

## [1.0.0] – 2026-11-13

Erste installierbare Version.

### Neu
- Windows-Installer `YTMP3Editor-Setup-1.0.0.exe`: Installation ohne Administratorrechte, Startmenü-Eintrag, optionale Desktop-Verknüpfung, Eintrag unter *Einstellungen → Apps*, Aktualisieren durch Installieren einer neueren Version, Deinstallation mit Rückfrage, ob Einstellungen und Verlauf ebenfalls gelöscht werden sollen
- Eigenständiges Programm (PyInstaller): Python muss auf dem Zielrechner nicht installiert sein, FFmpeg ist enthalten
- yt-dlp lässt sich auch in der installierten Version aktualisieren (Paket von PyPI mit Prüfsumme, Probe-Import vor der Aktivierung, wirkt ab dem nächsten Start)
- Programmsymbol, eigene Taskleisten-Gruppe, Versionsangaben in der EXE
- Ausgaben und Absturzmeldungen ohne Konsole landen in `%LOCALAPPDATA%\YTMP3Editor\logs\app.log`
- Versionsverwaltung mit Git, dieses Änderungsprotokoll und `tools/version.py`
- `build.bat` baut Programm und Installer in einem Schritt (mit Tests und Selbsttest)

### Behoben
- Das Desktop-Fenster schloss sich direkt nach dem Start (pywebview durchsuchte das Fensterobjekt der Dialog-Schnittstelle endlos)

## [0.2.0] – 2026-11-13

### Neu
- Stufe 3 – KI und Musikdatenbank: globale Segmentierung (Ausrichten von Track-Längen bzw. Trackanzahl auf die Aufnahme), Textauswertung unstrukturierter Tracklisten mit Claude (nur nach Zustimmung, nie Audio, Schlüssel in der Windows-Anmeldeinformationsverwaltung), MusicBrainz-Abgleich mit Cover Art Archive

## [0.1.0] – 2026-11-13

### Neu
- Stufe 1 und 2: Download per yt-dlp, Trackliste aus Kapiteln/Beschreibung/Kommentaren/Cue, Erkennung der Schnittpunkte mit Konfidenz, Wellenform-Editor, verlustarmes Schneiden mit Fades, Tags (ID3v2.3/2.4, M4A, Opus, FLAC) mit Vorlagen und Cover, Benennungsschema, Warteschlange, Profile, Verlauf mit Duplikaterkennung, Tag-Editor, Werkzeuge, Rückgängig
