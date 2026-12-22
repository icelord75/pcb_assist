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
