# PCB Assist

![PCB Assist for KiCad](assets/pcb-assist-banner.jpg)

**English** · [Русский](README.ru.md) · [Deutsch](README.de.md) · [简体中文](README.zh-CN.md) · **[Interactive demo](https://icelord75.github.io/pcb_assist/?lang=en)**

[![Windows installer](https://img.shields.io/badge/Windows%20installer-1261a0?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Setup.exe) [![Portable ZIP](https://img.shields.io/badge/Portable%20ZIP-325577?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Portable.zip) [![Linux](https://img.shields.io/badge/Linux-087e68?style=for-the-badge)](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Linux.tar.gz) [![Trailer 1:30](https://img.shields.io/badge/Trailer%201%3A30-b73736?style=for-the-badge)](video-guide/trailers/en.mp4)

Packages 0.2.0: RU, EN, DE and ZH · [SHA-256](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/SHA256SUMS.txt)

[![v0.2.0](https://img.shields.io/badge/release-v0.2.0-16836f)](https://github.com/icelord75/pcb_assist/releases/tag/v0.2.0) [![Downloads](https://img.shields.io/github/downloads/icelord75/pcb_assist/total)](https://github.com/icelord75/pcb_assist/releases)

[![GPL-3.0-only](https://img.shields.io/badge/Code-GPLv3-blue)](LICENSE)
[![CC BY 4.0](https://img.shields.io/badge/Docs-CC_BY_4.0-00897b)](LICENSE-CC-BY-4.0.txt)
![Python 3](https://img.shields.io/badge/Python-3-3776AB)
![C++17](https://img.shields.io/badge/C%2B%2B-17-00599C)
![KiCad 10](https://img.shields.io/badge/KiCad-10-314CB0)
![Linux](https://img.shields.io/badge/Platform-Linux-555555)
![Windows x64](https://img.shields.io/badge/Platform-Windows_x64-0078D4)
![RU / EN / DE / ZH](https://img.shields.io/badge/Language-RU%20%2F%20EN%20%2F%20DE%20%2F%20ZH-6758A5)

[Desktop guide](docs/GUI.md#english) · [Benchmark notes](docs/BENCHMARKS.md) · [Experimental routing](docs/DETOUR.md) · [Roadmap](ROADMAP.md) · [Nine-board results](docs/REGRESSION.md#девять-плат--nine-boards)

**[YouTube video guide](https://www.youtube.com/playlist?list=PLPI3tn-B4AdE)** · 18 chapters, 41 minutes · [Русский](https://youtu.be/7cOzL9xGvRI) · [English](https://youtu.be/qaHU3awlMLg) · [Deutsch](https://youtu.be/5PxOMhJqsL0) · [简体中文](https://youtu.be/lwwNzAFbDik)

**PCB Assist** helps you place components and route **2, 4, 6 and 8-layer boards** in KiCad 10 on **Linux and Windows x64**. Open a saved board in the desktop app or launch it from KiCad. Each run works on a copy and produces an offline HTML report.

- **Start with the Wizard.** Fix connectors in place, let eligible SMD parts move and rotate, and use the heatmap to spot crowded routing channels.
- **Compare routes.** Watch tracks appear live or [race several seeds in parallel](docs/GUI.md#parallel-seed-race). Compare vias, length and bends after checking connectivity, DRC and schematic parity.
- **Check the fit and prepare for assembly.** Inspect the board in 3D, [check fabrication rules and export Gerber X2 and Excellon](docs/FAB_PROFILES.md#english), then follow the [offline soldering guide](soldering/README.md) one part at a time.

![PCB Assist on Pro v0.6 showing placement, a copper comparison and the checked layout](docs/screenshots/pro-tour.gif)

*An illustrated sequence on part of Pro v0.6. Components appear in their saved positions, then the A/B slider reveals the finished routing over locked copper. [View a still image](docs/screenshots/pro-en.png).*

## Quick start

**v0.2.0** · [Windows installer](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Setup.exe) · [Portable ZIP](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Windows-x64-Portable.zip) · [Linux](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/PCB-Assist-0.2.0-Linux.tar.gz) · [SHA-256](https://github.com/icelord75/pcb_assist/releases/download/v0.2.0/SHA256SUMS.txt)

### Windows 10/11 x64

Install KiCad 10 x64 and choose one package. Both builds are unsigned.

- **Portable ZIP** — extract the entire ZIP and run `PCB Assist.exe`.
- **Installer** — select the optional KiCad plugin, restart PCB Editor and save your board. Choose **Tools → External Plugins → PCB Assist** to open the last saved version.

[Windows setup and troubleshooting](docs/WINDOWS.md#english) · [Windows 11 test build](https://github.com/icelord75/pcb_assist/actions/runs/50626003590)

### Linux

Extract the Linux archive and run `python3 -B tools/install.py` inside `PCB-Assist-0.2.0` without sudo. Launch `~/.local/bin/pcb-assist`. See [dependencies and plugin setup](docs/GUI.md#english). To run from Git instead, follow the steps below.

Use a Python interpreter that can import KiCad’s `pcbnew` bindings. The desktop uses PyQt6 with `QProcess.UnixProcessFlag.CreateNewSession` (tested with PyQt6 6.10). The built-in routers need g++ with C++17. Java is only needed for the optional Freerouting workflow.

```bash
git clone https://github.com/icelord75/pcb_assist.git
cd pcb_assist
kicad-cli version
python3 -c 'import pcbnew, PyQt6.QtWidgets'
g++ --version
python3 -B gui.py
```

The interface is available in four languages. The desktop opens a voltage divider with a rounded outline and a cutout. Select **EN**, **RU**, **DE** or **ZH** (Simplified Chinese), leave placement and rotation enabled, enable pad escape checks and routing, then click **Run**. Use the mouse wheel to zoom, drag to pan and double-click to fit. The language switch covers the desktop controls. KiCad messages and parts of the reports retain their own language.

For a headless two-layer run from the repository root, use a fresh output directory.

```bash
python3 -B grid2.py examples/divider/divider.kicad_pcb runs/divider --seed 7
```

Open `runs/divider/report/index.html` in a browser. For your own board, start with a saved project and keep the matching schematic, project settings, rules and libraries together. Review external library paths and hierarchical sheets separately.

### MCP for Codex and Claude Code

On Linux, inspect saved KiCad boards, run DRC and DFM checks, and route two-layer copies with Grid 2 over local stdio. Install `pcb-assist-mcp` from PyPI and connect to it directly or through the PCB Assist plugin. [Setup guide](docs/MCP.md) · [PyPI](https://pypi.org/project/pcb-assist-mcp/) · [MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.icelord75%2Fpcb-assist/versions/0.1.0)

## From setup to power checks

![PCB Assist in English showing the routed four-layer P13Live Pro v0.6](docs/screenshots/pro-en.png)

*P13Live Pro v0.6, zoomed in. The desktop is auditing a saved four-layer result. The seed field controls the next search.*

**Routing wizard.** Open a board and click **Wizard**. Here the automotive preset is selected for P13Live Pro v0.6. The wizard is set to compare two runs on copies while preserving 222 locked copper items.

Enable **Functional blocks** to distinguish power, USB, analog and digital parts. Open **Compare → A/B slider** and drag the divider across the board to inspect two layouts.

![Beginner mode with the automotive preset and a two-run comparison](docs/screenshots/wizard-en.png)

<details>
<summary>Show the color-coded functional blocks</summary>

![Show the color-coded functional blocks](docs/screenshots/blocks-en.png)

</details>

**Where will tracks compete for space?** Click **Map** in the wizard. Near J3, estimated demand reaches 147% of the available routing area. Select a row to identify the nets and parts involved. The router may still find a detour.

![Channel demand forecast with the busiest cell near J3 selected](docs/screenshots/channels-en.png)

**Which nets need wide tracks?** Click **Important nets…** in the wizard. The program lists the nets that probably carry much current and asks how much. It computes the width by IPC-2221 and names the weakest tracks in the report. Grid 2 keeps room for the widths while routing. On four layers, widen the tracks afterwards in the **Power…** window.

![Important nets of P13Live Pro v0.6 with currents and computed widths](docs/screenshots/important-en.png)

**Would other places be better?** **Rearrange parts…** routes a finished two-layer board with new places for its parts and compares the results. Green numbers are better than on your board. This feature is experimental.

![Comparison of the user's board with the present places and two new variants](docs/screenshots/rearrange-en.png)

**Where does current concentrate?** On the routed board, open **Power → DC**. A 100 mA test load gives an estimated 9.42 mV drop from L2.2 to U2.8. Color shows current density in the +3V3 pour on In2.Cu. Copper temperature is a user input.

Enable **Flow ▶**. White markers follow the calculated current direction in copper. Their speed is illustrative.

![Animated markers following calculated current in the +3V3 copper pour](docs/screenshots/flow.gif)

![Current density in the +3V3 pour with 35 µm copper](docs/screenshots/current-en.png)

[DC analysis](docs/GUI.md#dc) uses NumPy and, for large networks, SciPy or SuiteSparse UMFPACK. It includes filled zones.

## Inspect the assembly in 3D

Rotate the assembly, check clearances around enclosure posts and inspect vias in a stack section. Parts without models use marked placeholders. Treat their collision results as estimates.

[![PCB Assist showing an enclosure check](docs/screenshots/3d-enclosure-en.png)](docs/GUI.md#3d-assembly-and-stack-section)

## What it does

- **[Live routing](docs/GUI.md#live-routing)**. Watch nets take shape and see conflicts as the router works. [iCESIO run recording](docs/screenshots/live-icesio.gif).
- **Placement.** Keep connectors and other fixed parts in place. Specify movable parts, candidate angles, admissible areas and proximity targets in a JSON profile. Probe pad escape paths before committing to a position.
- [Trial routing and placement retries](docs/GUI.md#adaptive-placement) test competing paths, then try moving eligible SMD parts before repeating a single run or a whole seed race.
- **[SMD and through-hole placement](docs/THT.md#en).** Park movable parts outside the outline and preview the proposed positions. Compare Compact, Grid and Balanced layouts, then approve one for the run. Through-hole parts keep their side and reserve space on both.
- **[DIP placement checked by routing](docs/ROUTE-PLACEMENT.md#local-improvement-of-a-routed-board) (experimental).** On a copy of a routed two- or four-layer board, shift or swap DIPs, or move them as rigid groups. A move is kept only if it lowers the via count, length or bends without new KiCad findings. Replay the attempts in the wizard.
- **[Rearrange parts](docs/GUI.md#rearrange) (experimental).** Let the program look for new places for the parts of a finished two-layer board. It routes up to four variants and compares them with your board. A variant is recommended only when its tracks are not longer and it has no more vias and errors. Vias added for the current of wide tracks are counted apart.
- **[Important nets](docs/GUI.md#important-nets).** Tell the program the currents of supplies and loads before routing. It computes the track widths, keeps room for them on two layers and reports the weakest track of each net.
- **[Reroute a selection](docs/GUI.md#area-routing).** Drag a rectangle on a routed two- or four-layer board. Crossing segments stay whole and exterior fills are verified after saving.
- **[Differential pair routing](docs/GUI.md#diff-pair).** Connect two open nets together on one layer with gap, length difference and coupled coverage limits.
- **[Return paths and stitching](docs/GUI.md#ground).** Inspect ground vias at layer changes and stitch overlapping ground fills on a checked copy.
- **[Routing priorities and crosstalk](docs/GUI.md#priority).** Route selected nets first or last and inspect close parallel runs ranked by length and gap.
- **[Straighten tracks](docs/GUI.md#straighten).** Simplify existing copper on a copy of the board, within a rectangle or on a single net while keeping vias fixed.
- **[Compare layouts](docs/GUI.md#layout-comparison).** Click a track, pad or via to select its net. Compare two boards with synchronized views and highlighted routing differences.
- **[Signal checks](docs/GUI.md#signals).** Locate digital tracks near sensitive nets and inspect gaps in adjacent ground fills.
- **[Power tracks](docs/GUI.md#power-widths).** Find narrow sections by net and widen eligible tracks on a separate two- or four-layer copy.
- **[Power decoupling](docs/GUI.md#decoupling).** Review schematic supply pins, place loose capacitors and compare pad distance with routed length and via count.
- **[Mechanics](docs/GUI.md#mechanics).** Draw placement keepouts, reserve mating space and orient loose SMD connectors toward accessible edges.
- **[Soldering assistant](docs/GUI.md#solder-export).** Export a saved source or result as a standalone assembly guide and board configuration. Includes the [offline assistant and sample board](soldering/README.md).
- **Routing.** On 6/8-layer boards, select the inner signal layers and review the plane assignments before routing. These modes use through vias only. Grid 2 routes both copper layers including ground. Grid 4 expects a ground plane on In1.Cu and routes on F.Cu, In2.Cu and B.Cu. Both use a 0.05 mm grid and derive the work area from Edge.Cuts, including arcs and cutouts.
- **Review.** Inspect live routing passes, compare before and after, and check opens, DRC and schematic parity. Temporary routing frames may still contain conflicts. Validate power paths, return currents, matching, clearances and mechanics before fabrication.
- **Experimental GUI and CLI (Grid 2).** [Single runs and seed races](docs/GUI.md#contact-windows). Protect shared contact windows and try a local clearance repair with a via budget. [Commands and limitations](docs/DETOUR.md).

## How did other routers do?

These are **individual fixed-placement runs** on two boards. Each cell shows **remaining opens / total DRC errors** after zone refill. Schematic discrepancies are counted separately. The inputs started with 111 and 320 opens respectively.

| Router | iCESIO V2 · 2 layers | P13Live Pro v0.6 · 4 layers |
|---|---:|---:|
| PCB Assist | **0 / 224** | **0 / 0** |
| Freerouting 2.6.0 | 30 / 233 | 68 / 18 |
| FastRoute 0.2.0 | 33 / 231 | 28 / 199 |
| KiCadRoutingTools 0.24.18 · intermediate files | 19 / 339 | 300 / 0 |

iCESIO already had 226 DRC errors and 236 schematic discrepancies. Pro started with zero DRC errors. PCB Assist had project-specific routing hints. The runs had different time limits, and only one Freerouting pass on Pro produced a usable output. **Zero opens alone does not establish fabrication readiness.** See the [conditions, placement comparison and caveats](docs/BENCHMARKS.md) and [routing data](docs/routing.csv).

## A separate experiment on iCESIO

A later run used a corrected project and protected the LCD and keypad contact windows. With seed 7, smoothing left one new clearance error near a mounting hole. The experimental CLI rerouted SCL through the opposite side, used one extra via and finished with **98 vias, 0 opens and 0 schematic discrepancies**. Both original edge clearance errors and one footprint library warning remain.

The repository includes [small teaching boards](examples/). The two benchmark designs are shown in screenshots only. The [Russian reference](docs/REFERENCE.md) covers the JSON fields and the [walkthrough](docs/GETTING_STARTED.md) covers a complete KiCad project.

## Tests

```bash
python3 -B -m pytest -q -rs -p no:cacheprovider
```

Several tests use the standard KiCad footprint libraries. Tests requiring external board fixtures skip when those files are absent.

## Licenses

Copyright © 2026 icelord75.

- **Source code**, including code samples in the guides, is licensed under the [GNU General Public License version 3 only](LICENSE) (`GPL-3.0-only`).
- **Documentation and screenshots** are licensed under [Creative Commons Attribution 4.0 International](LICENSE-CC-BY-4.0.txt) (`CC-BY-4.0`). When sharing them, credit [PCB Assist by icelord75](https://github.com/icelord75/pcb_assist), link to the [license](https://creativecommons.org/licenses/by/4.0/) and indicate any changes.

## Project layout

Run `gui.py`, `assist.py`, `grid2.py` (2 layers) or `grid.py` (4, 6 or 8 layers) from the root. For other commands add `src/` before the script name, e.g. `python3 -B src/compare.py --help`. Relative board paths are resolved from your working directory.

- [src](src/) contains Python modules and auxiliary commands. [native](native/) holds C++ sources and headers.
- [assets](assets/) contains icons, the report template and fabrication profiles.
- [tests](tests/), [examples](examples/) and [docs](docs/) contain tests, example projects and guides. Local runs and backups are ignored by Git.
