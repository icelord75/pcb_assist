# Six-board routing regression · Проверка трассировки на шести платах

[English](#english) · [Русский](#русский) · [Benchmark archive / Предыдущие сравнения](BENCHMARKS.md)

## English

Run from the repository root with the standard PCB Assist dependencies. The local test pack lives in `tests/fixtures/boards/` and stays out of Git. A fresh clone needs the matching pack. Supply its directory with `--fixtures PATH`. The pinned manifest in `tests/regression/inputs.sha256` covers board, project, rules, schematic sheets and routing profiles. Each top-level directory must contain exactly one PCB.

```bash
python3 tests/regression/run.py --check
python3 tests/regression/run.py --quick --jobs 4
python3 tests/regression/run.py --jobs 2
python3 tests/regression/run.py --quick --boards pro icesio --compare runs/regression/RUN_ID/summary.json
```

Replace RUN_ID with the earlier run directory. Compare the same mode, KiCad version, inputs and seeds. The default runs all six with full engine limits. Quick limits only Micro 8088 to three passes. PROBE means no final board was scored. A successful probe can still produce a full result. Use --jobs 1 on memory-constrained systems. Times include compilation and the router's own audit. Shared CPU load affects timings.

Each run keeps placements fixed, replaces unlocked copper on a private copy and preserves the Pro locks. Grid 2 uses seed 7 and up to 350 passes. Grid 4 uses seed 42 and up to 550 passes. This isolates the routing engines. GUI retries, placement, smoothing, contact detours and seed races are outside this test. KiCad audits the reference and routed copies with all track errors and all available sheets, including nested ones. Use the independent audit in the after folder for sign-off on connectivity. A working circuit or manufacturing readiness requires additional review.

Find the Markdown table and summary.json in the printed directory under runs/regression. Per-board folders include before, after (only for completed routes), route.log, route/passes.log, audit.log and changes.json where available. Marker matching uses rule type, object descriptions and coordinates. KiCad may choose different markers over identical tracks. The report retains changed_markers even when identical track geometry and equal per-rule counts suppress a false positive. Check localised descriptions under the same locale.

OK means zero errors, opens and schematic differences. BASE flags inherited findings or missing schematic checks. CHECK means new errors, opens, parity findings or assistant issues. FAILED means no verified result. Without a reference, CHECK fails the run. Exit 1 also flags FAILED or a measured increase against --compare in errors, opens, parity, vias, length, bends, short segments or probe conflicts. Warning and timing deltas are informational. Review trade-offs before accepting a new reference. No run promotes its output automatically.

## Русский

Запускайте команды из корня проекта. Нужны штатные зависимости PCB Assist и локальная папка `tests/fixtures/boards/`. Сами проекты в Git не входят. На другой машине передайте путь к копии набора через `--fixtures ПУТЬ`. Файл `tests/regression/inputs.sha256` фиксирует версии плат, схем, проектов, правил и настроек трассировки. В каждой папке должна быть одна плата.

```bash
python3 tests/regression/run.py --check
python3 tests/regression/run.py --quick --jobs 4
python3 tests/regression/run.py --jobs 2
python3 tests/regression/run.py --quick --boards pro icesio --compare runs/regression/RUN_ID/summary.json
```

1. Первая команда проверяет комплектность и контрольные суммы.
2. Вторая запускает шесть плат на отдельных копиях. Только для Micro 8088 действует предел в три прохода. PROBE означает, что готовой платы пока нет.
3. Третья запускает полный набор с двумя параллельными процессами. Для слабой машины выберите `--jobs 1`.
4. В четвёртой замените RUN_ID именем предыдущей папки. Для сравнения должны совпадать версия KiCad, режим, входы и seed. Допускается выбрать часть плат из предыдущего запуска.

Расстановка фиксирована. На копии заменяется незакреплённая медь, блокировки Pro сохраняются. Для Grid 2 выбран seed 7, максимум 350 проходов. Для Grid 4 выбран seed 42, максимум 550 проходов. Тест измеряет работу движка до сглаживания и автообходов. Повторные попытки GUI и соревнование seed отключены. Время включает компиляцию и встроенную проверку движка, зависит от нагрузки.

Откройте README.md и summary.json в созданной папке runs/regression. Внутри каждой платы лежат исходная копия before, журналы route.log и route/passes.log, проверка audit.log и при успешном расчёте копия after с полной схемой и перечень изменений changes.json. Для вложенных листов смотрите независимый audit.json рядом с платой в after. Внутренний отчёт движка может терять вложенные листы. Проверка включает все ошибки дорожек. Для старой схемы Micro 8088 сверка недоступна.

Ошибки сопоставляются по типу, описаниям объектов и координатам. Сохраняйте одну локаль при сравнении. KiCad иногда указывает разные участки на неизменной меди. Если контрольная сумма дорожек и переходных совпала, а количество ошибок каждого типа осталось прежним, число изменившихся меток сохраняется отдельно в changed_markers.

- OK означает отсутствие ошибок, обрывов и расхождений.
- BASE обозначает исходные замечания или недоступную сверку схемы.
- CHECK требует проверки новых нарушений, обрывов, расхождений или замечаний помощника.
- FAILED означает отсутствие проверенного результата.

Без эталона CHECK даёт код выхода 1. FAILED и ухудшение относительно выбранного прогона тоже дают код 1. Сравниваются ошибки, обрывы, расхождения, переходные, длина, изгибы, отрезки до 0,15 мм включительно и конфликты в пробном режиме. Время и предупреждения приведены справочно. Эталоны автоматически не заменяются.

## Fixtures · Состав набора

| ID | Board / Плата | Layers / Слои | Assembly / Монтаж |
|---|---|---:|---|
| icesio | iCESIO V2 | 2 | SMD |
| pro | P13Live Pro v0.6 | 4 | Mixed |
| micro | [Micro 8088](https://github.com/skiselev/micro_8088/tree/adba7716086756a982420d3925c818f4771ae8de/KiCad) | 2 | THT |
| thatmicpre | [THAT Mic Pre v2](https://github.com/ojg/thatmicpre/tree/c9735275db939b22bd7b8fc5899793add46f3683/rack) | 2 | THT + mixed |
| trellis_core | [Trellis Core](https://github.com/protolux-electronics/trellis_core/tree/db4fe71623c14bcea47d7457d0db4c99d3899124/src) | 4 | SMD + USB-C |
| 16Ch | [16Ch Sensor Hub](https://github.com/sufst/pcb/tree/70456059d4c90443398f32a8662464a85a6c0b63/sensor-hub) | 4 | Mixed |

The two local fixtures come from earlier fixed-placement runs. External projects keep their upstream licenses. / Две наши платы взяты из предыдущих прогонов с фиксированной расстановкой. Внешние проекты сохраняют лицензии авторов.

## Reference results · Контрольные результаты

KiCad 10.0.9 · [Quick baseline / Быстрый эталон](../tests/regression/quick-baseline.json)

```bash
python3 tests/regression/run.py --quick --compare tests/regression/quick-baseline.json
python3 tests/regression/run.py --quick --margin --boards trellis_core 16Ch
```

With an explicit reference, existing CHECK findings remain visible. The same routing geometry, error types and counts, added count and assistant findings can pass comparison if there are no opens, new schematic findings or measured regressions. This only checks reproducibility. The manufacturing checks still apply.

С выбранным эталоном известные проблемы остаются видны под пометкой CHECK. При совпадении геометрии дорожек и переходных, типов и числа ошибок, количества новых ошибок и замечаний помощника сравнение может пройти. При этом не должно быть обрывов, новых расхождений со схемой или ухудшения показателей. Успех сравнения означает воспроизводимость результата. Перед производством требуется отдельная проверка.

| Board / Плата | Passes / Проходы | DRC before → after | Vias / Переходные | mm / мм |
|---|---:|---:|---:|---:|
| iCESIO | 232 | 224 → 224 | 98 → 98 | 1064.31 → 1064.31 |
| Pro v0.6 | 106 | 0 → 0 | 307 → 307 | 2894.04 → 2894.04 |
| THAT Mic Pre | 9 | 0 → 0 | 21 → 8 | 1522.44 → 1725.71 |
| Trellis Core | 22 | 0 → 21 | 80 → 85 | 853.21 → 872.01 |
| 16Ch Sensor Hub | 10 | 0 → 97 | 236 → 201 | 1594.98 → 1719.05 |
| Micro 8088 | 3 | 502 → — | 139 → — | 13270.25 → — |

All five completed routes had zero opens. Micro 8088 had 18,289 conflict points at the three-pass checkpoint. The optional `--margin` experiment keeps seed 42 and changes only the copies. Trellis Core at 0.16 mm gap produced 0 errors and 84 vias. Sensor Hub with 0.55 mm vias produced 208 vias, 7 hole clearance errors and 9 starved thermals.

На пяти завершённых платах обрывов нет. У Micro 8088 после трёх проходов осталось 18 289 конфликтных точек. Дополнительный режим `--margin` сохраняет seed 42 и меняет только копии. Trellis Core с зазором 0,16 мм получила 0 ошибок и 84 переходных. Sensor Hub с переходными диаметром 0,55 мм получила 208 переходных, 7 ошибок зазора до отверстий и 9 нарушений термобарьеров.

## Full run · Полный прогон

[Full baseline / Полный эталон](../tests/regression/full-baseline.json) · 19.12.2026 · KiCad 10.0.9

```bash
python3 tests/regression/run.py --compare tests/regression/full-baseline.json
```

The full reference combines the five completed quick cases with a separate full Micro 8088 run. CPU concurrency varied. All six finished with zero opens. Micro 8088 converged after 142 passes (2,791.79 s). Track length fell from 13,270.25 to 12,063.48 mm. Vias rose from 139 to 396. DRC went from 502 errors to 11 starved thermals. No schematic parity check was available for the legacy project.

Полный эталон объединяет пять завершённых расчётов быстрого режима и отдельный полный расчёт Micro 8088. Нагрузка на процессор различалась. У всех шести плат ноль обрывов. Micro 8088 сошлась за 142 прохода (46 мин 32 с). Длина дорожек уменьшилась с 13 270,25 до 12 063,48 мм, количество переходных выросло со 139 до 396. Из 502 исходных ошибок DRC общее число снизилось до 11. Все оставшиеся нарушения относятся к термобарьерам. Сверка со старой схемой недоступна.
