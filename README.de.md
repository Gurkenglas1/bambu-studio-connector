# Bambu-Studio-Konnektor für Claude (inoffiziell, Beta)

[English](README.md) · **[Herunterladen](https://github.com/Gurkenglas1/bambu-studio-connector/releases)** · [Installieren](#installieren) · [Fehler melden](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new/choose)

[![Check](https://github.com/Gurkenglas1/bambu-studio-connector/actions/workflows/check.yml/badge.svg)](https://github.com/Gurkenglas1/bambu-studio-connector/actions/workflows/check.yml)
[![Release](https://img.shields.io/github/v/release/Gurkenglas1/bambu-studio-connector?include_prereleases)](https://github.com/Gurkenglas1/bambu-studio-connector/releases)
[![MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)
![Windows, macOS experimentell](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20(experimental)-lightgrey)

Ein lokaler MCP-Server. Claude slict damit Modelle mit **deinem installierten Bambu Studio** und deinen eigenen
Profilen, fragt den Drucker im Heimnetz ab und kann, nur wenn du es erlaubst, Drucke starten und steuern.

> **Kein Produkt von Bambu Lab, weder geprüft noch unterstützt.** „Bambu Studio“ und „Bambu Lab“ sind Namen ihres
> Inhabers und stehen hier nur, um zu sagen, womit der Konnektor arbeitet.

> **Beta. Benutzung auf eigene Gefahr, bleib beim Drucker.** Siehe [Teststand](#teststand).

Einstellungen und Meldungen sind englisch, Claude antwortet trotzdem auf Deutsch. Die Rückfrage-Fenster am PC erscheinen
auf einem deutschen System auf Deutsch.

## Beispiele

<img src="docs/example.png" alt="Regalwinkel in der Vorschau von Bambu Studio" width="230" align="right">

> **Du:** Vergleiche bei bracket.stl 15 % und 30 % Infill, und 30 % mit 4 Wänden.

| Variante | Zeit | Filament |
|---|---|---|
| 15 % Infill | 34 min | 15,1 g |
| 30 % Infill | 35 min | 17,6 g |
| 30 % Infill, 4 Wände | 37 min | 21,7 g |

Schätzwerte von Bambu Studio, ausgelesen vom Konnektor: X2D, 0,4-mm-Düse, Bambu PLA Basic, 0.20mm Standard. Das kannst du auch fragen:

- „Slice C:\Modelle\halter.stl mit meinem PETG-Profil und 30 % Infill.“
- „Leg 4 Halter und 2 Deckel auf eine Platte, die Halter mit 5 Wänden.“
- „Vergleiche 15 % und 30 % Infill bei halter.step.“
- „Mach bei 12 mm eine Pause, damit ich Magnete einlegen kann.“
- „Speichere mein Druckprofil mit 4 Wänden als neues Profil ‚Stabil‘.“
- „Passt die Datei zu dem, was gerade im Drucker geladen ist?“
- „Teste die Verbindung zum Drucker.“

## Was geht

- STL, OBJ, STEP und 3MF slicen; fast alle Druck- und Filamentwerte für einen Slice ändern (STEP-Farben gehen verloren)
- Mehrere Modelle, Kopien und Platten; Werte je Objekt oder Höhenbereich; Modifikatoren, Aussparungen, Stützen-Blocker
- Pausen und Filamentwechsel in einer bestimmten Höhe
- Modelle prüfen, gute Ausrichtung suchen, Varianten nach Zeit, Gewicht und Kosten vergleichen
- Neue Profile speichern; vorhandene werden nie überschrieben. Sichtbar nach einem Neustart von Bambu Studio
- Druckerstatus, geladene Spulen, Fehlermeldungen im Klartext, Kamerabild, Abgleich von Datei und Drucker
- Auf Wunsch: Drucke starten, Pause, Fortsetzen, Abbrechen, Tempo, einzelne Teile überspringen

## Voraussetzungen

- Windows oder macOS (experimentell, siehe [Mac](#mac))
- [Bambu Studio](https://bambulab.com/de/download/studio), mindestens einmal gestartet. Entwickelt mit 2.9.2
- Claude Desktop in aktueller Version

## Installieren

**Als Erweiterung:** `bambu-studio.mcpb` unter [Releases](https://github.com/Gurkenglas1/bambu-studio-connector/releases) herunterladen
(oder mit `uv run --no-project build.py` selbst bauen). In Claude Desktop Einstellungen → Erweiterungen → erweiterte Einstellungen → Erweiterung installieren und die Datei wählen. Ein
Doppelklick geht nur, wenn Windows `.mcpb`-Dateien mit Claude verknüpft hat. Claude lädt Python und die nötigen Pakete selbst,
der erste Start kann deshalb eine Minute dauern und braucht Internet. Meldet eine ältere Claude-Version, dass `uv` fehlt,
aktualisiere Claude oder installiere es mit `winget install astral-sh.uv`.

**Oder über die Konfigurationsdatei:** Dafür brauchst du [uv](https://docs.astral.sh/uv/): `winget install astral-sh.uv`. Diesen Ordner dauerhaft ablegen und in `claude_desktop_config.json` ergänzen:

```json
{
  "mcpServers": {
    "bambu-studio": {
      "command": "uv",
      "args": ["run", "--directory", "C:\\Pfad\\zu\\bambu-studio-connector", "src/server.py"]
    }
  }
}
```

Wird `uv` nicht gefunden, den vollen Pfad eintragen. Claude ganz beenden und neu starten. Beim ersten Start werden die
nötigen Python-Pakete geladen. Nur einen der beiden Wege benutzen.

Liegt Bambu Studio nicht im üblichen Programmordner, den Pfad in den Einstellungen der Erweiterung oder als
`BAMBU_STUDIO_EXE` angeben.

### Mac

**Experimentell: noch auf keinem Mac eines Nutzers ausprobiert.** Installieren wie oben; für den Weg über die
Konfigurationsdatei `uv` mit `brew install uv` installieren und einen Pfad wie `/Users/du/bambu-studio-connector`
eintragen. Bambu Studio wird im Ordner „Programme“ erwartet.

Das Slicen besteht die automatischen Tests auf Macs mit Apple- und Intel-Chip mit Bambu Studio 2.9.2, für alle
Bambu-Modelle. Ältere Versionen [stürzen beim Slicen über die Kommandozeile ab](https://github.com/bambulab/BambuStudio/issues/9968),
also bitte Bambu Studio aktualisieren. Rückfrage-Fenster und das Öffnen von Dateien in Bambu Studio muss noch jemand an
einem echten Mac ausprobieren.

## Drucker (optional)

Zum Slicen ist das nicht nötig. Für Status und Kamera IP-Adresse, Seriennummer und LAN-Zugangscode in den Einstellungen
der Erweiterung eintragen, oder als `BAMBU_HOST`, `BAMBU_SERIAL` und `BAMBU_ACCESS_CODE` unter `env` in der
Konfigurationsdatei. Mehrere Drucker mit Komma trennen, überall in derselben Reihenfolge. Für das Kamerabild muss am
Drucker das LAN-Livebild an sein. Den Zugangscode nie in einen Chat oder ein Issue schreiben. In der
Konfigurationsdatei steht er als lesbarer Text.

### Drucke starten und steuern

Alles ist **ab Werk aus**, und Claude hat kein Werkzeug, um es einzuschalten:

| Einstellung | Variable | Wirkung bei `true` |
|---|---|---|
| Drucke starten („Allow starting prints“) | `BAMBU_ALLOW_PRINT` | Vor jedem Start fragt ein Fenster am PC |
| Start ohne Rückfrage („Start prints without asking“) | `BAMBU_PRINT_WITHOUT_ASKING` | Nur für Dateien, die in dieser Sitzung geslict wurden |
| … nach fertigem Druck | `BAMBU_PRINT_AFTER_FINISH` | **Riskant:** Das alte Teil kann noch auf der Platte liegen |
| … trotz Warnungen | `BAMBU_PRINT_DESPITE_WARNINGS` | Sonst wird gefragt |
| Steuern („Allow controlling the printer“) | `BAMBU_ALLOW_CONTROL` | Pause, Fortsetzen, Licht, Tempo |
| Abbrechen, Teile überspringen („Allow stopping prints or single parts“) | `BAMBU_ALLOW_STOP` | Eigener Schalter |
| Steuern ohne Rückfrage („Resume, stop and skip without asking“) | `BAMBU_CONTROL_WITHOUT_ASKING` | Fortsetzen, Abbrechen, Überspringen ohne Fenster |

`BAMBU_MAX_AUTO_HOURS` (etwa `4`) und `BAMBU_QUIET_HOURS` (etwa `22:00-07:00`) begrenzen automatische Starts weiter.

Bei der Konfigurationsdatei könnte ein Claude mit Zugriff auf deine Dateien diese Werte ändern. Die Einstellungen der
Erweiterung sind der sicherere Weg.

Der Drucker braucht den Nur-LAN-Modus mit Entwicklermodus, das **schaltet Bambu-Cloud und Handy-App ab**, und einen
USB-Stick oder eine SD-Karte. H2C, H3C und P3C wechseln Düsen selbst; dort über Bambu Studio starten.

## Was gesperrt bleibt

- Bewegen, Heizen und freier G-Code am Drucker
- G-Code, Maschinenlimits, Bauraum, Kollisionsmaße, Düsengröße und Skripte zur Nachbearbeitung in Profilen
- Düsentemperaturen außerhalb des Filamentbereichs, stark abweichende Betttemperaturen, Trocknungstemperaturen
- Profile überschreiben oder löschen, Programmeinstellungen von Bambu Studio

## Teststand

| | Bambu Studio 2.9.2, Windows 11 | Simulierter Drucker | Echter Drucker |
|---|---|---|---|
| Slicen | ja, alle 16 Bambu-Modelle mit allen Düsengrößen | – | ein kleiner einfarbiger Druck am X2D |
| Status, Spulen, Verbindungstest, Druckcheck | – | ja | X2D |
| Start, Pause, Abbrechen, Tempo, Teile überspringen | – | X2D, P1S | **nein** |
| Kamerabild | – | beide Kameraarten | **nein** |
| Cloud-Abgleich gespeicherter Profile | **nein** | – | – |

Auf einem Mac liefen bisher nur die automatischen Tests auf GitHub, siehe [Mac](#mac).

## Wenn etwas nicht klappt

Bitte Claude direkt nach dem Fehler: *„Erstelle einen Fehlerbericht zum Bambu-Konnektor.“* Darin stehen Versionen, Druckermodell und
die letzten Fehler, aber kein Zugangscode, keine Seriennummer, keine Adressen, Pfade, Dateinamen oder Namen eigener Profile. Es wird
nichts automatisch gesendet. Prüf ihn und füge ihn dann in eine
[Fehlermeldung](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new?template=bug_report.yml) ein.

Mit deinem Drucker getestet? Schick bitte einen [Bericht](https://github.com/Gurkenglas1/bambu-studio-connector/issues/new?template=printer_report.yml).

## Entwicklung

    uv run --group dev pytest  # braucht Windows oder macOS und Bambu Studio, keinen Drucker
    uv run --no-project build.py  # schreibt bambu-studio.mcpb

Die Tests benutzen einen eigenen Datenordner und einen simulierten Drucker auf 127.0.0.1 (Ports 322, 990, 6000, 8883).
Eigene Profile und echte Drucker bleiben unberührt. Der Windows-Rechner auf GitHub hat kein Bambu Studio,
dort werden die meisten Tests übersprungen.

Siehe auch [Mitmachen](CONTRIBUTING.md), [Sicherheit](SECURITY.md) und [Änderungen](CHANGELOG.md) (englisch).

## Lizenz und Quellen

[MIT](LICENSE). Die benutzten Bibliotheken behalten ihre Lizenzen. Bambu Studio ist ein eigenes Programm (AGPL-3.0) und
nicht enthalten. `src/extra_defaults.json` nennt Einstellungsnamen und Standardwerte aus dessen Ausgabe. Die
Druckerverbindung baut auf den öffentlichen Arbeiten von [OpenBambuAPI](https://github.com/Doridian/OpenBambuAPI),
[bambu-lan](https://github.com/canndurmaz/bambu-lan) und
[open-bamboo-networking](https://github.com/ClusterM/open-bamboo-networking) auf.
