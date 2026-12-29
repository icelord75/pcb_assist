# PCB Assist

![PCB Assist für KiCad](assets/pcb-assist-banner.jpg)

[English](README.md) · [Русский](README.ru.md) · **Deutsch** · [简体中文](README.zh-CN.md) · **[Interaktive Demo](https://icelord75.github.io/pcb_assist/?lang=de)**

[![Windows Setup](https://img.shields.io/badge/Windows%20Setup-1261a0?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Setup.exe) [![Portable ZIP](https://img.shields.io/badge/Portable%20ZIP-325577?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Portable.zip) [![Linux](https://img.shields.io/badge/Linux-087e68?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Linux.tar.gz) [![Trailer 1:30](https://img.shields.io/badge/Trailer%201%3A30-b73736?style=for-the-badge)](video-guide/trailers/de.mp4)

Pakete 0.2.0 mit RU, EN, DE und ZH · [SHA-256](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/SHA256SUMS.txt)

[![v0.2.0](https://img.shields.io/badge/release-v0.2.0-16836f)](https://github.com/icelord75/pcb_assist/releases/tag/v0.2.0) [![Downloads](https://img.shields.io/github/downloads/icelord75/pcb_assist/total)](https://github.com/icelord75/pcb_assist/releases)

[![GPL-3.0-only](https://img.shields.io/badge/Code-GPLv3-blue)](LICENSE)
[![CC BY 4.0](https://img.shields.io/badge/Docs-CC_BY_4.0-00897b)](LICENSE-CC-BY-4.0.txt)
![Python 3](https://img.shields.io/badge/Python-3-3776AB)
![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C)
![KiCad 10](https://img.shields.io/badge/KiCad-10-314CB0)
![Linux](https://img.shields.io/badge/Platform-Linux-555555)
![Windows x64](https://img.shields.io/badge/Platform-Windows_x64-0078D4)
![RU / EN / DE / ZH](https://img.shields.io/badge/Language-RU%20%2F%20EN%20%2F%20DE%20%2F%20ZH-6758A5)

[Desktop-Handbuch](docs/GUI.md#english) · [Vergleichstests](docs/BENCHMARKS.md) · [Experimentelles Routing](docs/DETOUR.md) · [Roadmap](ROADMAP.md) · [Neun Testplatinen](docs/REGRESSION.md#девять-плат--nine-boards)

**[YouTube-Anleitung](https://www.youtube.com/playlist?list=PLPI3tn-B4AdE)** · 18 Kapitel, 41 Minuten · [Русский](https://youtu.be/7cOzL9xGvRI) · [English](https://youtu.be/qaHU3awlMLg) · [Deutsch](https://youtu.be/5PxOMhJqsL0) · [简体中文](https://youtu.be/lwwNzAFbDik)

**PCB Assist** platziert Bauteile und routet **2-, 4-, 6- und 8-lagige Platinen** für KiCad 10 unter Linux und Windows x64. Öffne eine gespeicherte Platine direkt oder über das KiCad-Plugin. Jeder Lauf arbeitet auf einer Kopie und erstellt einen offline lesbaren HTML-Bericht.

- **Assistent starten.** Fixiere Steckverbinder, erlaube das Verschieben und Drehen geeigneter SMD-Bauteile und prüfe Engstellen auf der Heatmap.
- **Varianten vergleichen.** Verfolge die Leiterbahnen live oder [teste mehrere Seeds parallel](docs/GUI.md#parallel-seed-race). Prüfe Verbindungen, DRC und Schaltplanabgleich, dann vergleiche Durchkontaktierungen, Länge und Knicke.
- **Fertigung und Montage.** Prüfe die Bestückung in 3D, [kontrolliere die Fertigungsregeln und exportiere Gerber X2 und Excellon](docs/FAB_PROFILES.md#english). Der [Offline-Lötassistent](soldering/README.md) führt dich von Bauteil zu Bauteil.

![Platzierung und Kupfervergleich auf der Pro v0.6](docs/screenshots/pro-tour.gif)

*Ausschnitt der Pro v0.6. Nach der gespeicherten Platzierung zeigt der Schieber das fertige Routing über dem fixierten Kupfer. [Standbild](docs/screenshots/pro-en.png).*

## Schnellstart

**v0.2.0** · [Windows-Installer](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Setup.exe) · [Portables ZIP](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Portable.zip) · [Linux](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Linux.tar.gz) · [SHA-256](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/SHA256SUMS.txt)

### Windows 10/11 x64

Installiere KiCad 10 x64 und wähle ein Paket. Beide Pakete sind unsigniert.

- **Portables ZIP** komplett entpacken und `PCB Assist.exe` starten.
- **Installer** mit optionalem KiCad-Plugin ausführen. Starte den Leiterplatteneditor neu und speichere die Platine. Über **Werkzeuge → Externe Plugins → PCB Assist** öffnest du den letzten gespeicherten Stand.

[Windows-Installation und Fehlerbehebung](docs/WINDOWS.md#english) · [Test unter Windows 11](https://github.com/icelord75/pcb_assist/actions/runs/50626003590)

### Linux

Entpacke das Linux-Archiv. Führe in `PCB-Assist-0.2.0` ohne sudo `python3 -B tools/install.py` aus. Starte `~/.local/bin/pcb-assist`. [Abhängigkeiten und Plugin](docs/GUI.md#english). Für den Start aus Git siehe unten.

Python muss KiCads `pcbnew` importieren können. Die Oberfläche braucht PyQt6 mit `QProcess.UnixProcessFlag.CreateNewSession` (getestet mit 6.10). Die Router benötigen g++ mit C++17. Java ist nur für Freerouting nötig.

```bash
git clone https://github.com/icelord75/pcb_assist.git
cd pcb_assist
kicad-cli version
python3 -c 'import pcbnew, PyQt6.QtWidgets'
g++ --version
python3 -B gui.py
```

Die Oberfläche gibt es in vier Sprachen. Beim Start siehst du einen Spannungsteiler mit abgerundeter Kontur und Ausschnitt. Wähle die Sprache, lasse Platzierung und Drehung aktiv, aktiviere die Prüfung der Pad-Ausgänge und das Routing und starte den Lauf. Mausrad zum Zoomen, Ziehen zum Verschieben, Doppelklick für die Gesamtansicht. KiCad-Meldungen und einzelne Berichtsteile behalten ihre Sprache.

Für einen zweilagigen Lauf ohne Oberfläche verwende ein neues Ausgabeverzeichnis im Projektstamm.

```bash
python3 -B grid2.py examples/divider/divider.kicad_pcb runs/divider --seed 7
```

Öffne `runs/divider/report/index.html` im Browser. Halte bei eigenen Projekten Platine, Schaltplan, Projekteinstellungen, Regeln und Bibliotheken zusammen. Prüfe externe Bibliothekspfade und hierarchische Schaltplanblätter separat.

### MCP für Codex und Claude Code

Unter Linux kannst du per lokalem stdio Platinen prüfen, DRC und DFM ausführen und mit Grid 2 zweilagige Kopien routen. Installiere `pcb-assist-mcp` von PyPI und verbinde dich direkt oder über das PCB-Assist-Plugin. [Anleitung](docs/MCP.md) · [PyPI](https://pypi.org/project/pcb-assist-mcp/) · [MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.icelord75%2Fpcb-assist/versions/0.1.0)

## Vom Start bis zur Stromanalyse

![Geroutete vierlagige P13Live Pro v0.6](docs/screenshots/pro-en.png)

*Detail der Pro v0.6. Die Prüfung bezieht sich auf das gespeicherte Ergebnis. Der Seed gilt für den nächsten Lauf.*

**Routing-Assistent.** Öffne die Platine und starte den Assistenten. Im Beispiel vergleicht das Kfz-Profil zwei Kopien der Pro v0.6 und schützt 222 fixierte Kupferelemente.

Blende die Funktionsblöcke für Versorgung, USB, Analog- und Digitaltechnik ein. Ziehe unter **Vergleichen → A/B** die Trennlinie über die Platine.

![Einsteigermodus mit Kfz-Profil und zwei Varianten](docs/screenshots/wizard-en.png)

<details>
<summary>Farbig markierte Funktionsblöcke anzeigen</summary>

![Farbige Funktionsblöcke](docs/screenshots/blocks-en.png)

</details>

**Wo wird es eng?** Öffne die Karte im Assistenten. Bei J3 liegt der geschätzte Platzbedarf bei 147 % der verfügbaren Fläche. Wähle eine Zeile für Netze und Bauteile. Ein Umweg kann noch möglich sein.

![Engstelle bei J3](docs/screenshots/channels-en.png)

**Welche Netze brauchen breite Leiterbahnen?** Klicke im Assistenten auf **Wichtige Netze…**. Das Programm listet Netze auf, die vermutlich viel Strom führen, und fragt nach dem Strom. Es berechnet die Breite nach IPC-2221 und nennt die schwächsten Stellen im Bericht. Grid 2 hält beim Routing Platz dafür frei. Auf vier Lagen verbreiterst du die Leiterbahnen danach unter **Versorgung…**.

![Wichtige Netze der P13Live Pro v0.6 mit Strömen und Breiten](docs/screenshots/important-en.png)

**Wären andere Plätze besser?** **Bauteile neu anordnen…** routet eine fertige zweilagige Platine mit neuen Plätzen und vergleicht die Ergebnisse. Grüne Zahlen sind besser als auf deiner Platine. Die Funktion ist experimentell.

![Vergleich der eigenen Platine mit zwei neuen Varianten](docs/screenshots/rearrange-en.png)

**Wo konzentriert sich der Strom?** Öffne nach dem Routing **Versorgung → DC**. Bei 100 mA Prüflast beträgt der geschätzte Spannungsabfall von L2.2 bis U2.8 etwa 9,42 mV. Die Farbe zeigt die Stromdichte in der +3V3-Fläche auf In2.Cu. Die Kupfertemperatur gibst du vor.

Aktiviere **Stromfluss ▶**. Die weißen Punkte folgen der berechneten Stromrichtung. Ihre Geschwindigkeit dient der Veranschaulichung.

![Stromrichtung in der +3V3-Fläche](docs/screenshots/flow.gif)

![Stromdichte bei 35 µm Kupfer](docs/screenshots/current-en.png)

Die [DC-Analyse](docs/GUI.md#dc) berücksichtigt gefüllte Zonen. Sie nutzt NumPy und für große Netze SciPy oder SuiteSparse UMFPACK.

## Bestückung in 3D prüfen

Drehe die Baugruppe, prüfe Abstände zu Gehäusestützen und untersuche Durchkontaktierungen im Querschnitt. Markierte Ersatzkörper für fehlende Modelle liefern nur geschätzte Kollisionen.

[![Gehäuseprüfung](docs/screenshots/3d-enclosure-en.png)](docs/GUI.md#3d-assembly-and-stack-section)

## Funktionen

- [Live-Routing](docs/GUI.md#live-routing) zeigt Leiterbahnen während der Berechnung. [iCESIO-Aufnahme](docs/screenshots/live-icesio.gif)
- **Platzierung.** Fixiere Steckverbinder. Lege bewegliche Teile, Winkel, Bereiche und Zielabstände im JSON-Profil fest. Prüfe mögliche Ausgänge der Pads vor der Platzierung.
- [Probelauf und erneute Platzierung](docs/GUI.md#adaptive-placement) erkennen Engstellen und testen andere Positionen oder Winkel für bewegliche SMD-Teile vor einem neuen Einzel- oder Parallelversuch.
- **[Platzierung von SMD- und THT-Bauteilen](docs/THT.md#de).** Lege bewegliche Bauteile außerhalb der Kontur ab und prüfe die vorgeschlagenen Positionen. Vergleiche Compact, Grid und Balanced und bestätige eine Variante für den Lauf. THT-Bauteile bleiben auf ihrer Seite und belegen auf beiden Seiten Platz.
- **[DIP-Platzierung mit Routing-Prüfung](docs/ROUTE-PLACEMENT.md#local-improvement-of-a-routed-board) (experimentell, Anleitung auf Englisch).** Auf der Kopie einer gerouteten zwei- oder vierlagigen Platine werden DIP-Gehäuse verschoben, getauscht oder als Gruppe bewegt. Eine Änderung bleibt nur, wenn sie Vias, Länge oder Knicke verringert und KiCad nichts Neues meldet. Die Versuche lassen sich im Assistenten abspielen.
- **[Bauteile neu anordnen](docs/GUI.md#rearrange) (experimentell).** Das Programm sucht neue Plätze für die Bauteile einer fertigen zweilagigen Platine, routet bis zu vier Varianten und vergleicht sie mit deiner Platine. Empfohlen wird eine Variante nur, wenn die Leiterbahnen nicht länger werden und weder Vias noch Fehler hinzukommen. Vias, die für den Strom auf breiten Leiterbahnen hinzukommen, zählen gesondert.
- **[Wichtige Netze](docs/GUI.md#important-nets).** Gib vor dem Routing an, welcher Strom durch Versorgung und Lasten fließt. Das Programm berechnet die Leiterbahnbreite, hält auf zwei Lagen Platz dafür frei und nennt im Bericht die schwächste Stelle jedes Netzes.
- [Bereich neu routen](docs/GUI.md#area-routing) auf zwei oder vier Lagen. Zeichne ein Rechteck. Grenzüberschreitende Segmente bleiben ganz. Außenliegende Flächen werden nach dem Speichern geprüft.
- [Differenzpaare](docs/GUI.md#diff-pair) auf einer Lage mit Grenzen für Abstand, Längendifferenz und gekoppelten Anteil verlegen.
- [Rückstrompfade und Massevias](docs/GUI.md#ground) bei Lagenwechseln prüfen und überlappende Masseflächen auf einer geprüften Kopie verbinden.
- [Prioritäten und Übersprechen](docs/GUI.md#priority) festlegen, ausgewählte Netze zuerst oder zuletzt routen und parallele Abschnitte nach Länge und Abstand prüfen.
- [Leiterbahnen begradigen](docs/GUI.md#straighten) auf einer Kopie der Platine, in einem Rechteck oder für ein Netz. Vias bleiben fixiert.
- [Layouts vergleichen](docs/GUI.md#layout-comparison) mit synchronen Ansichten und markierten Änderungen. Ein Klick auf Leiterbahn, Pad oder Via wählt das Netz.
- [Signalprüfung](docs/GUI.md#signals) zeigt digitale Leitungen nahe empfindlicher Netze und Lücken in benachbarten Masseflächen.
- [Versorgungsleitungen](docs/GUI.md#power-widths) nach Engstellen durchsuchen und geeignete Abschnitte auf einer zwei- oder vierlagigen Kopie verbreitern.
- [Entkopplung](docs/GUI.md#decoupling) prüft Versorgungspins im Schaltplan, platziert bewegliche Kondensatoren und vergleicht Pad-Abstand, Leiterbahnlänge und Via-Anzahl.
- [Mechanik](docs/GUI.md#mechanics) berücksichtigt Sperrflächen, Platz für Gegenstecker und die Ausrichtung beweglicher SMD-Steckverbinder zur zugänglichen Kante.
- [Lötassistent](docs/GUI.md#solder-export) exportiert den gespeicherten Ausgangsstand oder das Ergebnis als eigenständige Anleitung und Platinenkonfiguration. [Offline-Beispiel](soldering/README.md)
- **Routing.** Bei 6 oder 8 Lagen wähle die inneren Signallagen und prüfe die Referenzflächen. Nur durchgehende Vias sind möglich. Grid 2 routet beide Kupferlagen einschließlich Masse. Grid 4 erwartet Masse auf In1.Cu und routet auf F.Cu, In2.Cu und B.Cu. Beide verwenden ein Raster von 0,05 mm und folgen Edge.Cuts einschließlich Bögen und Ausschnitten.
- **Kontrolle.** Zwischenstände können Konflikte enthalten. Vergleiche vorher und nachher, prüfe offene Verbindungen, DRC und Schaltplan. Kontrolliere vor der Fertigung Versorgung, Rückstrom, Längenabgleich, Abstände und Mechanik.
- **Experimentell in Grid 2.** [Einzel- und Parallelläufe](docs/GUI.md#contact-windows) schützen gemeinsame Kontaktfenster und können lokale Abstandsprobleme mit begrenzter Via-Anzahl beheben. [Befehle und Grenzen](docs/DETOUR.md)

## Vergleich mit anderen Routern

Einzelne Läufe mit fester Platzierung. Die Tabelle zeigt **offene Verbindungen / DRC-Fehler insgesamt** nach dem Füllen der Zonen. Abweichungen vom Schaltplan zählen separat. Anfangs waren 111 bzw. 320 Verbindungen offen.

| Router | iCESIO V2 · 2 Lagen | P13Live Pro v0.6 · 4 Lagen |
|---|---:|---:|
| PCB Assist | **0 / 224** | **0 / 0** |
| Freerouting 2.6.0 | 30 / 233 | 68 / 18 |
| FastRoute 0.2.0 | 33 / 231 | 28 / 199 |
| KiCadRoutingTools 0.24.18 · Zwischenstand | 19 / 339 | 300 / 0 |

iCESIO hatte bereits 226 DRC-Fehler und 236 Schaltplanabweichungen. Pro startete ohne DRC-Fehler. PCB Assist nutzte projektspezifische Vorgaben. Die Zeitlimits unterschieden sich. Für Pro lieferte nur ein Freerouting-Durchlauf ein nutzbares Ergebnis. **Vollständige Verbindungen allein reichen für die Fertigung nicht aus.** [Bedingungen und Platzierungsvergleich](docs/BENCHMARKS.md) · [Messdaten](docs/routing.csv)

## Weiterer Versuch mit iCESIO

Ein späterer Lauf schützte am korrigierten Projekt die Kontaktfenster für LCD und Tastatur. Nach dem Glätten mit Seed 7 blieb ein neuer Abstandsfehler am Befestigungsloch. Das experimentelle CLI führte SCL mit einem zusätzlichen Via über die Gegenseite. Ergebnis **98 Vias, 0 offene Verbindungen, 0 Schaltplanabweichungen**. Die beiden ursprünglichen Randfehler und eine Bibliothekswarnung blieben bestehen.

Im Repository findest du [Übungsplatinen](examples/). Die beiden Vergleichsplatinen sind nur als Bilder enthalten. Auf Russisch verfügbar sind die [JSON-Referenz](docs/REFERENCE.md) und die [KiCad-Anleitung](docs/GETTING_STARTED.md).

## Tests

```bash
python3 -B -m pytest -q -rs -p no:cacheprovider
```

Einige Tests benötigen die KiCad-Standardbibliotheken für Footprints. Tests ohne die erforderlichen externen Platinen werden übersprungen.

## Lizenzen

Copyright © 2026 icelord75.

- Der **Quellcode** einschließlich der Beispiele in der Dokumentation steht unter der [GNU GPL Version 3](LICENSE) (`GPL-3.0-only`).
- Für **Dokumentation und Bildschirmfotos** gilt [CC BY 4.0](LICENSE-CC-BY-4.0.txt). Nenne bei Weitergabe [PCB Assist von icelord75](https://github.com/icelord75/pcb_assist), verlinke die [Lizenz](https://creativecommons.org/licenses/by/4.0/) und kennzeichne Änderungen.

## Projektstruktur

Starte `gui.py`, `assist.py`, `grid2.py` (2 Lagen) oder `grid.py` (4, 6 oder 8 Lagen) im Projektstamm. Weitere Befehle liegen unter `src/`, etwa `python3 -B src/compare.py --help`. Relative Pfade beziehen sich auf das Arbeitsverzeichnis.

- [src](src/) enthält Python-Module und Hilfsprogramme, [native](native/) die C++-Quellen und Header.
- [assets](assets/) enthält Symbole, Berichtsvorlage und Fertigungsprofile.
- [tests](tests/), [examples](examples/) und [docs](docs/) enthalten Tests, Beispiele und Anleitungen. Git ignoriert lokale Läufe und Sicherungskopien.
