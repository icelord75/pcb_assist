# PCB Assist · GitHub Pages

[English](https://icelord75.github.io/pcb_assist/?lang=en) · [Русский](https://icelord75.github.io/pcb_assist/?lang=ru) · [Deutsch](https://icelord75.github.io/pcb_assist/?lang=de) · [简体中文](https://icelord75.github.io/pcb_assist/?lang=zh)

Run from the repository root with Python 3. Use a fresh directory on each build.

```sh
work=$(mktemp -d)
python3 website/build.py "$work/site"
python3 website/smoke.py "$work/site"
python3 -m http.server -b 127.0.0.1 -d "$work/site" 8080
```

The browser check requires Python Playwright and its Chromium browser with MP4 support.
Open http://127.0.0.1:8080/ to inspect the site. The workflow publishes only the files selected by build.py.

PA–01 is an illustration. Its density view sums sampled track lengths weighted by line width per cell and scales colors relative to the busiest cell. It does not predict routing feasibility.

The real report uses divider.json from the public example. To reproduce, run
`python3 -B grid2.py examples/divider/divider.kicad_pcb "$work/divider" --seed 7`.
Review report/metrics.json for local paths and identifiers before updating the fixture. Keep the matching soldering demo and the four translated summaries in sync.

## Five-minute lesson / Первая плата за пять минут

Link to `?lang=en#first` (also ru, de, zh). The lesson uses the same four fixed positions and seed 7 as the report. Its animated reveal follows stored segments, not the router's search order. The desktop profile additionally checks C1 against J1. Progress is a local step index and can be reset without affecting soldering marks.

В уроке используется прямоугольный делитель с исходными позициями деталей. Анимация показывает сохранённые отрезки. Профиль программы отдельно проверяет расстояние C1–J1. Кнопка «Сначала» не сбрасывает отметки пайки.

## Trellis Core · automatic SMD placement / Авторасстановка SMD

[Trellis Core source](https://github.com/protolux-electronics/trellis_core/tree/db4fe71623c14bcea47d7457d0db4c99d3899124/src) © 2025 Protolux Electronics SARL-S, [CERN-OHL-P-2.0](trellis-license.txt). PCB Assist modification, 2026-12-22. We removed the old tracks, vias and five local front pours on a copy. We kept two zones, the connector, buttons, mounting holes and marking. We moved 81 SMDs outside, reset their angles, generated an ordered profile from connectivity and routed with Grid 4, seed 42. The animation compresses the tray and reveals final copper in stored order. No live routing runs in the browser.

With the pinned source directory, KiCad 10, the project dependencies and a C++ compiler, reproduce in a fresh folder outside the checkout.

```sh
work=$(mktemp -d)
python3 -B website/trellis.py /path/to/trellis_core/src "$work/test"
cmp website/trellis.json "$work/test/trellis.json"
```

For your own unrouted board, position connectors, mechanical and through-hole parts first. Leave the movable SMDs fully outside. At least one connected part must be on the board. The experimental CLI keeps sides, checks four rotations and uses unique numbered pads as anchors. It rejects rule areas and existing tracks. Review local pours and functional constraints yourself. Keep the generated JSON order. The desktop release does not generate this profile automatically.

```sh
python3 -B src/auto_profile.py input.kicad_pcb "$work/profile.json" --step 0.5 --gap 0.65
python3 -B src/assist.py input.kicad_pcb "$work/placed" --profile "$work/profile.json" --place --placement-only
```

На копии исходной платы удалены дорожки, переходные и пять локальных заливок верхнего слоя. Сохранены две зоны, разъём, кнопки, отверстия и маркировка. Скрипт вынес 81 SMD за контур и обнулил углы. Из 81 детали повернулись 59. Браузер показывает результат в ускоренном темпе, лоток уменьшен. При seed 42 получились 107 переходных, 694,69 мм дорожек, 0 ошибок DRC, обрывов и расхождений со схемой. Остались 213 предупреждений. До производства требуется проверка питания и целостности сигналов.

Автоподбор доступен в экспериментальном скрипте CLI. На плате без дорожек и запретных зон сначала расставьте разъёмы, механику, выводные детали и хотя бы один компонент со связями. Подвижные SMD вынесите полностью за контур. Скрипт сохраняет сторону, проверяет четыре угла и ищет привязки по уникальным номерам площадок. Параметры step и gap задают шаг и отступ в мм. Сохраните порядок правил в JSON. Проверьте местные заливки и требования схемы вручную.
