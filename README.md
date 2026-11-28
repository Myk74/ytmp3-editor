# YTMP3 Editor

Lädt Audio aus einer URL, zerlegt die Aufnahme automatisch in einzelne Tracks, versieht sie mit Tags und speichert sie nach einem Benennungsschema – oder macht jeden dieser Schritte einzeln, auch mit lokalen Dateien.

## Installieren

**Installer:** `YTMP3Editor-Setup-<Version>.exe` ausführen (liegt nach dem Bauen in `dist\`). Es sind keine Administratorrechte nötig; das Programm landet in `%LOCALAPPDATA%\Programs\YTMP3 Editor`, mit Startmenü-Eintrag und optionaler Desktop-Verknüpfung. Python wird auf dem Zielrechner nicht gebraucht, FFmpeg ist enthalten.

- **Aktualisieren:** einfach die neuere Setup-Datei ausführen – Einstellungen, Profile und Verlauf bleiben erhalten. Läuft das Programm noch, fordert der Installer zum Schließen auf.
- **Deinstallieren:** *Windows-Einstellungen → Apps → Installierte Apps → YTMP3 Editor*. Dabei wird gefragt, ob auch Einstellungen und Verlauf gelöscht werden sollen; die gespeicherte Musik bleibt immer erhalten.
- **yt-dlp aktualisieren** (wenn Downloads plötzlich scheitern): *Einstellungen → Allgemein → yt-dlp jetzt aktualisieren* oder automatisch einmal täglich. Die installierte Version lädt dazu das offizielle Paket von PyPI (Prüfsumme und Probe-Import), aktiv ab dem nächsten Start.
- Die Setup-Datei ist nicht signiert. Wird sie aus dem Internet geladen, warnt Windows SmartScreen („Weitere Informationen → Trotzdem ausführen“).

## Aus dem Quellcode starten (Entwicklung)

Voraussetzung: **Python 3.10+** (getestet mit 3.14) unter Windows. FFmpeg wird automatisch mitinstalliert (`imageio-ffmpeg`); ein vorhandenes FFmpeg im `PATH` wird bevorzugt.

```bat
start.bat
```

Beim ersten Start wird eine virtuelle Umgebung `.venv` angelegt und alles installiert. Danach öffnet sich die App als Desktop-Fenster (pywebview/WebView2).

Alternativen:

```bat
start.bat --browser                     :: im Edge-App-Fenster bzw. Browser
.venv\Scripts\python -m ytmp3 --no-open --port 8765   :: nur den Dienst starten
```

## Installer bauen

```bat
build.bat                 :: Tests → Programm (PyInstaller) → Selbsttest → Installer (Inno Setup)
build.bat --skip-tests
build.bat --no-installer  :: nur dist\YTMP3Editor\YTMP3Editor.exe
```

Ergebnis: `dist\YTMP3Editor-Setup-<Version>.exe`. Benötigt wird [Inno Setup 6](https://jrsoftware.org/isinfo.php), einmalig und ohne Administratorrechte:

```bat
winget install --id JRSoftware.InnoSetup -e --scope user
```

Der Selbsttest startet das gebaute Programm mit `--selftest` in einem leeren Datenordner und prüft Oberfläche, yt-dlp, FFmpeg, Schlüsselspeicher, Desktop-Fenster und alle Module.

## Versionierung

- **Git:** Jede Änderung wird committet, jede veröffentlichte Version bekommt ein Tag `vX.Y.Z`.
- **Versionsnummer:** einzige Quelle ist `ytmp3/__init__.py` (`__version__`). Programm, EXE-Eigenschaften, Installer und Dateiname übernehmen sie automatisch.
- **Semantic Versioning:** `MAJOR.MINOR.PATCH` – Fehlerbehebung → Patch, neue Funktion → Minor, grundlegende Änderung → Major.
- **Änderungsprotokoll:** [CHANGELOG.md](CHANGELOG.md); neue Einträge unter „Unveröffentlicht“.

Ablauf für eine neue Version:

```bat
git add -A && git commit -m "Beschreibung der Änderung"
.venv\Scripts\python tools\version.py minor --tag    :: Version erhöhen, CHANGELOG datieren, Commit + Tag
build.bat                                             :: Installer der neuen Version bauen
```

`tools\version.py` ohne Angabe zeigt die aktuelle Version; statt `minor` gehen auch `patch`, `major` oder eine feste Nummer wie `1.4.0`.

## Ablauf (automatischer Modus)

1. **URL prüfen** – Plattform, Länge, Kapitel, Playlist oder Einzelvideo, Duplikat-Hinweis aus dem Verlauf
2. **Herunterladen** – beste Audiospur (meist Opus/AAC) ohne Umwandlung, mit Thumbnail; Wiederaufnahme und automatische Wiederholung bei Netzwerkfehlern
3. **Trackliste** – feste Reihenfolge: Kapitelmarken → Beschreibung → Kommentare (angepinnte zuerst). Erkennt Startzeiten (`03:45 Künstler – Titel`), Dauern (`1. Titel (4:12)`, werden aufsummiert, Abweichung zur Gesamtlänge wird gemeldet), Bereiche (`00:00 - 03:45`) und Cue-Sheets
4. **Analyse** – Stille, Lautstärke-Einbrüche und Klangfarben-Wechsel; jeder Kandidat wird im Suchfenster (±10 s) auf den besten Übergang verschoben und erhält eine Konfidenz (0–100 %)
5. **Prüfung (nur wenn nötig)** – Schnittpunkte unter der Konfidenzschwelle, fehlende Trackliste oder Einzelschritt-Modus öffnen den Editor
6. **Schneiden, taggen, speichern** – direkt aus der Originalspur (nur eine verlustbehaftete Kodierung), Fades gegen Knacken, optional Trimmen, ReplayGain, M3U und Cue-Sheet

## Oberfläche

| Bereich | Inhalt |
|---|---|
| Start | URL einfügen (auch aus der Zwischenablage), Automatisch/Einzelschritt, optionale eigene Trackliste, Playlists mit Auswahl |
| Warteschlange | alle Aufträge nacheinander, Status, Fortschritt, Abbrechen/Wiederholen |
| Editor | Wellenform mit Übersicht und Zoom, Marken ziehen (rasten an Stille ein, Alt = ohne), Doppelklick = neue Marke, verknüpfte Tracktabelle, Albumdaten, Cover, Rückgängig/Wiederholen, Vorschau aller Dateinamen und Tags |
| Tag-Editor | mehrere Dateien, Mehrfachbearbeitung, Cover setzen/entfernen, Bereinigen, Aufteilen, Nummerieren, Rückgängig |
| Werkzeuge | Nur herunterladen · Trackliste holen (URL/Text, als Text oder Cue kopieren) · Lokale Datei schneiden · Umbenennen/Verschieben (mit Rückgängig) |
| Duplikate | Ordner mit MP3-Dateien prüfen: gleicher Inhalt, gleiche Audiodaten mit anderen Tags, ähnlicher Klang (akustischer Fingerabdruck), gleiche Tags, ähnlicher Dateiname. Gruppen mit Empfehlung, welche Datei bleibt, Anhören, Entfernen nur nach Auswahl (Papierkorb, Ordner `_Duplikate` mit Rückgängig, oder endgültig) |
| Verlauf | verarbeitete URLs, erneut verarbeiten |
| Einstellungen | Speicherort, Audio, Erkennung, Tags, Profile (Album, DJ-Mix, Hörbuch, eigene) |

Alle Schaltflächen haben Hover-Effekte und Tooltips; Seitenwechsel sind animiert (abschaltbar unter *Einstellungen → Allgemein → Animationen*).

### Tastenkürzel im Editor

`Leertaste` Abspielen/Pause · `Enter` ab Marke abspielen · `P` Schnitt anhören (±3 s) · `M` Marke setzen · `Entf` Marke löschen · `←/→` vorherige/nächste Marke · `Shift+←/→` ±0,1 s · `Alt+←/→` ±1 s · `+`/`−`/`0` Zoom · `Strg+Z`/`Strg+Y` Rückgängig/Wiederholen · `Strg+S` Schneiden & Speichern · `?` Übersicht

## Duplikate finden

*Duplikate → Ordner wählen → Duplikate suchen.* Verglichen wird – ähnlich wie bei AntiTwin – auf mehreren Ebenen; jede lässt sich einzeln abschalten:

| Vergleich | Erkennt | Wie |
|---|---|---|
| Gleicher Inhalt | Byte-gleiche Kopien | Prüfsumme (nur bei gleicher Dateigröße) |
| Gleiche Audiodaten | gleiche MP3, nur andere Tags/Cover | Prüfsumme ohne ID3v1/v2-, APE- und Lyrics3-Tags |
| Ähnlicher Klang | dieselbe Aufnahme in anderer Bitrate, anderem Format, lauter/leiser, mit Stille am Anfang | akustischer Fingerabdruck der ersten 120 s (32-Bit-Energiedifferenzen je 46 ms, Abgleich mit Zeitversatz); Schwelle einstellbar, Standard 60 % |
| Gleiche Tags | gleicher Künstler + Titel bei ähnlicher Länge | normalisierter Vergleich (Groß-/Kleinschreibung, Akzente, „feat.“ …) |
| Ähnlicher Dateiname | „Titel (1)“, „Titel - Kopie“, „01 - Titel“, „Titel (Official Video)“ | Normalisierung + Ähnlichkeitsmaß; Zahlen müssen übereinstimmen („Teil 2“ ≠ „Teil 3“) |

- Zusammengehörige Dateien bilden eine Gruppe. Je Gruppe wird die Datei mit der besten Qualität (Bitrate, vollständige Tags, kein „(1)“/„Kopie“) als **behalten** empfohlen.
- **Vorschlag markieren** markiert nur Dateien, die über Inhalt oder Klang sicher gleich sind. Treffer nur nach Name oder Tags (z. B. eine Live-Version mit gleichen Tags) sind mit „bitte anhören“ gekennzeichnet und werden nie automatisch markiert.
- Gelöscht wird nur, was du markierst und bestätigst; aus jeder Gruppe bleibt mindestens eine Datei erhalten. Der Ordner `_Duplikate` wird bei späteren Suchen übersprungen.

## Docker

Die App läuft auch als Container – die Oberfläche öffnet sich dann im Browser unter <http://localhost:8765/>. Voraussetzung: [Docker Desktop](https://www.docker.com/products/docker-desktop/).

```bat
docker-start.bat          :: baut das Image, startet den Container, öffnet den Browser
docker-start.bat stop     :: Container beenden
```

- Alle lokalen Laufwerke (außer C:) und der eigene Benutzerordner werden eingebunden (`tools\docker-drives.ps1` erzeugt dazu `docker-compose.override.yml`). Im Programm erscheinen sie als normale Windows-Pfade: Ordner über „Ordner wählen → Dieser PC“ auswählen oder z. B. `F:\Musik` direkt eintippen.
- Neue Laufwerke? Einfach `docker-start.bat` erneut ausführen.
- Einstellungen, Verlauf und Temp-Dateien liegen im Docker-Volume `ytmp3-data`.
- Der Port ist nur von diesem Rechner aus erreichbar (`127.0.0.1:8765`). Papierkorb gibt es im Container nicht – dort stehen „Nach `_Duplikate` verschieben“ und „Endgültig löschen“ zur Wahl.
- Dateien: `Dockerfile`, `docker-compose.yml`, `requirements-docker.txt`, `docker-start.bat`, `tools\docker-drives.ps1`.

### Fertiges Image mit Docker Compose (ohne Quellcode)

Zu jeder Version gibt es ein fertiges Image für `linux/amd64` und `linux/arm64`:

| Registry | Image |
|---|---|
| GitHub | `ghcr.io/myk74/ytmp3-editor` |
| Docker Hub | `docker.io/vikiller94/ytmp3-editor` |

Tags: `latest`, `1.1`, `1.1.2` (je Version). Eine Datei `docker-compose.yml` in einem beliebigen Ordner anlegen:

```yaml
services:
  ytmp3:
    image: ghcr.io/myk74/ytmp3-editor:latest   # oder vikiller94/ytmp3-editor:latest
    container_name: ytmp3-editor
    ports:
      - "127.0.0.1:8765:8765"        # Oberfläche: http://localhost:8765/ (nur dieser Rechner)
    volumes:
      - ytmp3-data:/data             # Einstellungen, Verlauf, Temp-Dateien
      # Ordner unter /host/<Name> einbinden. Ein Buchstabe erscheint als Laufwerk (F:\), ein Name als
      # eigener Eintrag unter „Dieser PC“ (Musik → Musik:\YTMP3):
      - "C:/Users/DeinName/Music:/host/C/Users/DeinName/Music"
      - "F:/:/host/F"
      # NAS/Linux: - "/volume1/music:/host/Musik"
    environment:
      YTMP3_MUSIC_DIR: /host/C/Users/DeinName/Music/YTMP3   # Standard-Zielordner
    restart: unless-stopped

volumes:
  ytmp3-data:
```

```bash
docker compose up -d        # starten (lädt das Image beim ersten Mal)
docker compose pull && docker compose up -d   # auf die neueste Version aktualisieren
docker compose down         # beenden
```

**Auf einem NAS oder Server im Heimnetz** (z. B. Synology): Port für das Netzwerk freigeben und die Adresse des Servers erlauben – sonst antwortet die App aus Sicherheitsgründen mit „Forbidden“:

```yaml
    ports:
      - "8765:8765"
    environment:
      YTMP3_ALLOWED_HOSTS: 192.168.1.50   # IP oder Name des Servers, mehrere mit Komma
```

Die Oberfläche ist dann unter `http://192.168.1.50:8765/` erreichbar – für **alle Geräte im Netzwerk** und ohne Anmeldung. Nur im eigenen, vertrauenswürdigen Netz verwenden, nicht ins Internet freigeben.

Ohne Compose: `docker run -d -p 127.0.0.1:8765:8765 -v ytmp3-data:/data -v "F:/:/host/F" ghcr.io/myk74/ytmp3-editor:latest`

Das Image entsteht automatisch über GitHub Actions (`.github/workflows/docker.yml`), sobald ein Versions-Tag `vX.Y.Z` hochgeladen wird – lokal ist dafür kein Docker nötig. Für Docker Hub müssen im GitHub-Repository die Variable `DOCKERHUB_USERNAME` und das Secret `DOCKERHUB_TOKEN` (Docker-Hub-Zugriffstoken) gesetzt sein.

## Veröffentlichen (Release)

```bat
.venv\Scripts\python tools\version.py minor --tag     :: Version erhöhen, Commit + Tag
build.bat                                            :: dist\YTMP3Editor-Setup-<Version>.exe
git push --follow-tags                               :: Code + Tag hochladen → Docker-Image wird gebaut
gh release create v<Version> dist\YTMP3Editor-Setup-<Version>.exe --notes-file <Notizen>
```

## Platzhalter

`{Künstler}` `{Titel}` `{Album}` `{Albumkünstler}` `{Jahr}` `{Nr}` `{Gesamt}` `{Genre}` `{Disc}` `{Komponist}` `{Videotitel}` `{Kanal}` `{URL}` `{Datum}` `{Dauer}`

- Formatangaben: `{Nr:02}` → `03`, `{Titel:.30}` kürzt auf 30 Zeichen
- Rückfallwerte: `{Komponist|Künstler}`, `{Genre|"Unbekannt"}`
- Vorlagen, deren Platzhalter alle leer sind, werden nicht geschrieben (z. B. `Quelle: {URL}` bei lokalen Dateien)
- Ungültige Zeichen in Dateinamen werden ersetzt (`/` → `-`, `:` → ` -` …), reservierte Namen (`CON`, `NUL` …) entschärft, zu lange Pfade gekürzt

## Speicherorte

| Was | Wo |
|---|---|
| Einstellungen, Profile, Verlauf | `%APPDATA%\YTMP3Editor\` |
| Temporäre Dateien / Originale | `%LOCALAPPDATA%\YTMP3Editor\temp\` (je Auftrag ein Ordner, Aufbewahrung einstellbar) |
| Protokolle (je Auftrag, `app.log` für Programmmeldungen) | `%LOCALAPPDATA%\YTMP3Editor\logs\` |
| Nachgeladene yt-dlp-Versionen (installierte Version) | `%LOCALAPPDATA%\YTMP3Editor\packages\` |
| Programm (installierte Version) | `%LOCALAPPDATA%\Programs\YTMP3 Editor\` |

Mit der Umgebungsvariable `YTMP3_HOME` lässt sich alles in einen anderen Ordner umleiten (z. B. für Tests).

## Projektaufbau

```
ytmp3/
  downloader.py   M1 Download & Metadaten (yt-dlp), verständliche Fehlermeldungen, yt-dlp-Update
  tracklist.py    M2 Trackliste aus Kapiteln/Beschreibung/Kommentaren/Cue
  analysis.py     M3 Wellenform, Stille, Übergänge, Schnittpunkte mit Konfidenz
  cutter.py       M4 Schneiden/Kodieren mit FFmpeg, Fades, Kopieren ohne Neukodierung, ReplayGain
  storage.py      M5 Benennungsschema, Konflikte, M3U, Cue-Sheet
  tagger.py       M6 Tags für MP3 (ID3v2.3/2.4), M4A, Opus, FLAC
  duplicates.py   Duplikat-Finder: Prüfsummen, Audio ohne Tags, akustischer Fingerabdruck, Tags, Dateinamen
  ai.py           Stufe 3: Textauswertung mit Claude (Zustimmung, Schlüssel im keyring)
  musicbrainz.py  Stufe 3: MusicBrainz-Suche/-Abgleich, Cover Art Archive
  pipeline.py     Gesamtablauf und Editor-Aktionen
  jobs.py         Warteschlange (ein Hintergrund-Thread, Aufträge überstehen einen Neustart)
  server.py       lokale API (nur 127.0.0.1, Sitzungs-Token)
  ytdlp_update.py yt-dlp in der installierten Version aktualisieren
web/              Oberfläche (HTML/CSS/JS ohne Build-Schritt)
tests/            pytest – synthetische Audiodateien, keine Netzwerkzugriffe
installer/        build.py, PyInstaller-Spezifikation, Inno-Setup-Skript, Programmsymbol
tools/version.py  Versionsnummer erhöhen, CHANGELOG datieren, Git-Tag
```

Tests:

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```

## Ausbaustufen

Alle drei Stufen sind umgesetzt.

### Stufe 3 – KI und Musikdatenbank

| Funktion | Wie | Daten |
|---|---|---|
| **Globale Segmentierung** (Modus „Lokal“, Standard) | Dynamische Programmierung über Pausen, Lautstärke-Einbrüche und Klangfarben-Wechsel. Richtet Track-Längen (z. B. aus MusicBrainz) oder eine Titelliste ohne Zeiten **gemeinsam** auf die Aufnahme aus – ein falsch erkannter Übergang zieht nicht alle folgenden Schnitte mit. Mit „Erwartete Anzahl Tracks“ auch für DJ-Mixe und Live-Alben ohne Trackliste. | bleibt lokal |
| **Textauswertung mit Claude** (Modus „Cloud“) | Wandelt unstrukturierte Beschreibungen/Kommentare in eine Trackliste (Startzeiten, Dauern oder nur Titel). Läuft automatisch als Schritt 4 nach Kapiteln → Beschreibung → Kommentaren, oder per Knopf „KI-Trackliste“ im Editor. | Titel, Kanal, Länge, Beschreibung, optional bis zu 20 Kommentare – **nie Audio**; nur nach Zustimmung |
| **MusicBrainz** | Automatisch: Jahr/Genre ergänzen, ohne Trackliste Titel + Längen übernehmen (nur wenn Treffer, Trackanzahl und Gesamtlänge passen). Manuell im Editor: suchen, Veröffentlichung wählen, Titel/Längen/Albumdaten/Cover übernehmen. | Album- und Künstlername |

**Einrichtung der Cloud-KI:** *Einstellungen → Erkennung → KI-Modus „Cloud“* → Zustimmungsdialog (zeigt genau, was gesendet wird) → API-Schlüssel eintragen → „Verbindung testen“ (kostenlos). Der Schlüssel liegt in der Windows-Anmeldeinformationsverwaltung, nie in der Einstellungsdatei und nie in der Oberfläche; alternativ wird `ANTHROPIC_API_KEY` verwendet. Standardmodell ist Claude Opus 5.5; für die reine Textauswertung genügen auch Sonnet 5.5 oder Haiku 5.5 (günstiger). Bei Opus/Sonnet ist der serverseitige Ersatz bei Ablehnungen (`fallbacks: "default"`) aktiv.

**Bewusste Abweichung vom Konzept:** Statt eines vortrainierten neuronalen Struktur-Modells (mehrere GB, unter Python 3.14 kaum installierbar, erkennt eher Strophe/Refrain als Track-Grenzen) nutzt die lokale Segmentierung eine Optimierung mit Randbedingungen aus Trackanzahl bzw. -längen. Das ist leichtgewichtig, schnell (60 Minuten in < 1 s) und für Track-Grenzen besser geeignet.

## Rechtliche Hinweise

Der Download von Plattformen wie YouTube ist rechtlich heikel (keine Rechtsberatung). Die Nutzungsbedingungen erlauben das Herunterladen meist nur dort, wo die Plattform es selbst anbietet. Lade nur eigene, gemeinfreie oder frei lizenzierte Inhalte – bzw. dort, wo erlaubt, als Privatkopie ohne Umgehung eines Kopierschutzes. Die App zeigt beim ersten Start einen Hinweis und enthält keine Funktionen zum Umgehen von Kopierschutz. Vor einer Veröffentlichung oder kommerziellen Nutzung ist eine juristische Prüfung nötig.
