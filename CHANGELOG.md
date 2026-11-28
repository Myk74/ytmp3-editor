# Änderungsprotokoll

Alle nennenswerten Änderungen an YTMP3 Editor. Aufbau nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/), Versionsnummern nach [Semantic Versioning](https://semver.org/lang/de/):

- **MAJOR** – grundlegende Änderungen (z. B. Einstellungen müssen neu angelegt werden)
- **MINOR** – neue Funktionen
- **PATCH** – Fehlerbehebungen

Neue Einträge kommen unter „Unveröffentlicht“; `python tools/version.py minor` macht daraus eine Version.

## [Unveröffentlicht]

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
