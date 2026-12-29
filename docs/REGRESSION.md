# Routing regression · Проверка трассировки на 6 и 9 платах

[English](#english) · [Русский](#русский) · [Benchmark archive / Предыдущие сравнения](BENCHMARKS.md)

## English

The first path printed by the runner is the private work tree under `~/tmp`. After all cases finish, the runner copies the variants, audits and summaries once to `~/tmp/pcb-assist-runs/regression/<timestamp>` and prints the final README path. After successful publication the working copy goes to Trash.

Run from the repository root with the standard PCB Assist dependencies. The local test pack lives in `tests/fixtures/boards/` and stays out of Git. A fresh clone needs the matching pack. Supply its directory with `--fixtures PATH`. The pinned manifest in `tests/regression/inputs.sha256` covers board, project, rules, schematic sheets and routing profiles. Each top-level directory must contain exactly one PCB.

```bash
python3 tests/regression/run.py --check
python3 tests/regression/run.py --quick --jobs 4
python3 tests/regression/run.py --jobs 2
python3 tests/regression/run.py --quick --boards pro icesio --compare ~/tmp/pcb-assist-runs/regression/RUN_ID/summary.json
```

Replace RUN_ID with the earlier run directory. Compare the same mode, KiCad version, inputs and seeds. The default runs all six with full engine limits. Quick limits only Micro 8088 to three passes. PROBE means no final board was scored. A successful probe can still produce a full result. Use --jobs 1 on memory-constrained systems. Times include compilation and the router's own audit. Shared CPU load affects timings.

Each run keeps placements fixed, replaces unlocked copper on a private copy and preserves the Pro locks. Grid 2 uses seed 7 and up to 350 passes. Grid 4 uses seed 42 and up to 550 passes. This isolates the routing engines. GUI retries, placement, smoothing, contact detours and seed races are outside this test. KiCad audits the reference and routed copies with all track errors and all available sheets, including nested ones. Use the independent audit in the after folder for sign-off on connectivity. A working circuit or manufacturing readiness requires additional review.

Find the Markdown table and summary.json in the printed directory under ~/tmp/pcb-assist-runs/regression. Per-board folders include before, after (only for completed routes), route.log, route/passes.log, audit.log and changes.json where available. Marker matching uses rule type, object descriptions and coordinates. KiCad may choose different markers over identical tracks. The report retains changed_markers even when identical track geometry and equal per-rule counts suppress a false positive. Check localised descriptions under the same locale.

OK means zero errors, opens and schematic differences. BASE flags inherited findings or missing schematic checks. CHECK means new errors, opens, parity findings or assistant issues. FAILED means no verified result. Without a reference, CHECK fails the run. Exit 1 also flags FAILED or a measured increase against --compare in errors, opens, parity, vias, length, bends, short segments or probe conflicts. Warning and timing deltas are informational. Review trade-offs before accepting a new reference. No run promotes its output automatically.

## Русский

Первый путь в журнале указывает на рабочую папку в `~/tmp`. После расчёта всех плат варианты, проверки и сводки копируются один раз в `~/tmp/pcb-assist-runs/regression/<время запуска>`. В конце печатается путь к итоговому README. После успешного сохранения рабочая копия отправляется в корзину.

Запускайте команды из корня проекта. Нужны штатные зависимости PCB Assist и локальная папка `tests/fixtures/boards/`. Сами проекты в Git не входят. На другой машине передайте путь к копии набора через `--fixtures ПУТЬ`. Файл `tests/regression/inputs.sha256` фиксирует версии плат, схем, проектов, правил и настроек трассировки. В каждой папке должна быть одна плата.

```bash
python3 tests/regression/run.py --check
python3 tests/regression/run.py --quick --jobs 4
python3 tests/regression/run.py --jobs 2
python3 tests/regression/run.py --quick --boards pro icesio --compare ~/tmp/pcb-assist-runs/regression/RUN_ID/summary.json
```

1. Первая команда проверяет комплектность и контрольные суммы.
2. Вторая запускает шесть плат на отдельных копиях. Только для Micro 8088 действует предел в три прохода. PROBE означает, что готовой платы пока нет.
3. Третья запускает полный набор с двумя параллельными процессами. Для слабой машины выберите `--jobs 1`.
4. В четвёртой замените RUN_ID именем предыдущей папки. Для сравнения должны совпадать версия KiCad, режим, входы и seed. Допускается выбрать часть плат из предыдущего запуска.

Расстановка фиксирована. На копии заменяется незакреплённая медь, блокировки Pro сохраняются. Для Grid 2 выбран seed 7, максимум 350 проходов. Для Grid 4 выбран seed 42, максимум 550 проходов. Тест измеряет работу движка до сглаживания и автообходов. Повторные попытки GUI и соревнование seed отключены. Время включает компиляцию и встроенную проверку движка, зависит от нагрузки.

Откройте README.md и summary.json в созданной папке ~/tmp/pcb-assist-runs/regression. Внутри каждой платы лежат исходная копия before, журналы route.log и route/passes.log, проверка audit.log и при успешном расчёте копия after с полной схемой и перечень изменений changes.json. Для вложенных листов смотрите независимый audit.json рядом с платой в after. Движок копирует вложенные листы проекта по относительным ссылкам. Проверка включает все ошибки дорожек. Для старой схемы Micro 8088 сверка недоступна.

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

## Automatic routing safeguards · Автоматическая защита при трассировке

### English

Run the full command above without `--margin`. Grid 2 and Grid 4 derive working dimensions from the routing profile, board minima and active net classes. The source project and the reference JSON stay unchanged.

1. Inspect `route/routing-rules.json`. Compare `requested` and `effective` in mm. `reasons` explains additional sampling and drill margins. An odd diagonal offset on the 0.05 mm grid can hide a clearance violation between samples. When this happens the router adds 0.01 mm to the affected clearance.
2. `hole_mm` measures copper clearance from the drill edge. `hole_to_hole_mm` also applies to drills on the same net. The engines receive actual drill segments and radii for holes and rotated slots. Where needed, the router increases the via diameter on a 0.05 mm increment to cover the drill envelope. Check the final DRC for project-specific rules.
3. After refill, look for `route/thermal/summary.json` if KiCad reported `starved_thermal`. The router first tries local 45° offsets on straight horizontal or vertical tracks. On two layers it can then connect overlapping GND fills with up to eight verified vias, subject to a supplied via limit. This step skips configured contact windows and shared multilayer zones.
4. For remaining failures it tries local spoke angles, widths and gaps, including minimum-width spokes at the original zone gap. A pad with an explicit width or gap keeps it. An angle alone can be rotated. Locked items, protected nets and zone rules stay fixed. No automatic cutouts are made. On two layers the last stages, `detour` and `link`, lay the closing tracks anew and join a closed piece of the GND pour with a via, see the [reference](REFERENCE.md#grid2-spokes).
5. Review `history` for the candidate stages, pad UUIDs, dimensions [width in mm, angle in degrees, gap in mm] and acceptance. `selected` identifies the saved candidate. KiCad refills and reopens candidates. If KiCad hangs while filling zones for a variant, the tool stops that process, tries once more and then skips the variant with a `fill_error` entry. A change must remove thermal failures without introducing new diagnostics. Existing multi-net mask apertures are checked as groups with separate copper and fill checks. This protects the thermal repair step. Always compare the entire reroute against the input using `changes.json`.

### Русский

Запускайте полный прогон командой выше без `--margin`. Grid 2 и Grid 4 учитывают профиль, минимумы платы и активные классы цепей. Исходный проект и эталонный JSON сохраняются без изменений.

1. В `route/routing-rules.json` сравните запрошенные размеры `requested` и принятые `effective` в мм. В `reasons` перечислены дополнительные запасы из-за сетки и сверлений. Если на сетке 0,05 мм минимальный зазор между диагоналями нарушается между узлами, движок добавляет к этому зазору 0,01 мм.
2. Параметр `hole_mm` задаёт отступ меди от края сверления. Зазор `hole_to_hole_mm` действует и между отверстиями одной цепи. Движки получают ось и радиус сверления, включая повёрнутые пазы. При необходимости диаметр переходного увеличивается с шагом 0,05 мм. Особые правила проекта проверяйте по итоговому DRC.
3. Если KiCad после заливки нашёл `starved_thermal`, откройте `route/thermal/summary.json`. Сначала помощник пробует обойти площадку, смещая участок горизонтальной или вертикальной дорожки с поворотами на 45°. На двух слоях он затем может соединить перекрывающиеся заливки GND. Допускается до восьми проверенных переходных с учётом переданного лимита. Шаг пропускается при настроенной защите контактов или общей многослойной зоне.
4. Для оставшихся нарушений помощник подбирает угол, ширину и зазор мостиков на конкретной площадке. Один из вариантов сохраняет зазор зоны и берёт минимально допустимую ширину. Локально заданные ширину и зазор помощник сохраняет. Если задан только угол, его можно изменить. Блокировки, защищённые цепи и правила зон сохраняются. Вырезы автоматически не создаются. На двух слоях последние этапы, `detour` и `link`, перекладывают дорожки, закрывшие заливку, и соединяют оторванный кусок заливки GND переходным, см. [справочник](REFERENCE.md#grid2-spokes).
5. В `history` видны этапы, UUID площадок, параметры [ширина в мм, угол в градусах, зазор в мм] и принятые варианты. Поле `selected` указывает выбранную копию. KiCad пересчитывает заливки и повторно открывает плату. Если KiCad завис на заливке варианта, помощник останавливает этот процесс и пробует ещё раз. После второй неудачи вариант пропускается, причина записана в поле `fill_error`. Для принятия варианта должно стать меньше нарушений термобарьеров без новых замечаний. Для общих окон маски проверка группирует сообщения и отдельно сверяет медь и заливки. Эта защита действует на этапе исправления термобарьеров. Изменения за всю трассировку смотрите в `changes.json`.

## Verified changes · Результаты проверки 19.12.2026

KiCad 10.0.9 · Grid 2 seed 7 · Grid 4 seed 42

The comparison below uses the **previous full reroute** as its baseline. All six fresh routes had zero opens. The reference remains unchanged. Timings vary with concurrent runs. No additional schematic findings appeared on boards with a usable schematic.

Сравнение с **предыдущей полной трассировкой**. Все шесть новых расчётов завершились без обрывов. Эталон сохранён. Время зависит от параллельной нагрузки. На платах с доступной схемой новых расхождений нет.

| Board / Плата | DRC | Vias / Переходные | Δ mm | Warnings / Предупреждения | SCH |
|---|---:|---:|---:|---:|---:|
| Pro v0.6 | 0 → 0 | 307 → 307 | 0 | 1 | 0 |
| 16Ch Sensor Hub | 97 → 0 | 201 → 201 | +11.67 | 14 | 0 |
| Trellis Core | 21 → 0 | 85 → 84 | +14.69 | 158 | 0 |
| iCESIO | 224 → 224 | 98 → 101 | +21.27 | 53 | 236 |
| THAT Mic Pre | 0 → 0 | 8 → 8 | +1.04 | 211 | 81 |
| Micro 8088 | 11 → 0 | 396 → 399 | +0.82 | 154 | — |

Micro 8088 completed 142 passes. Local detours resolved two thermal failures, three verified GND vias resolved three more and local spoke changes resolved six. The legacy schematic was unavailable for parity checks. On iCESIO 111 mask markers disappeared and 111 appeared elsewhere. Review the contact windows before use. Increased length, bends or via counts still trigger the strict regression comparison.

На Micro 8088 за 142 прохода получена полная связность. Два нарушения термобарьеров устранены обходом дорожками, три — тремя переходными GND, шесть — настройкой мостиков. Проверка соответствия старой схеме недоступна. На iCESIO исчезли 111 отметок маски и появились 111 других. Перед использованием проверьте контактные окна. Увеличение длины, числа изгибов или переходных по-прежнему отмечается как ухудшение при строгом сравнении.

## 2026-12-20 · 3D · № 56, 71, 72

Проверены копии исходных плат из манифеста без перетрассировки. Для каждой открыли сборку, запустили вращение, осмотрели разрезы первого и последнего переходов. Контрольные суммы исходников не изменились. Считаются позиции с геометрией в GLB и условные корпуса, без графики вроде LOGO1. Числа зависят от локальной библиотеки KiCad. На Pro дополнительно проверили скрытие J1, чтобы увидеть U1.

Tested copies of the manifest inputs without rerouting. Each assembly was opened and rotated, and the first and last via sections were selected. The original checksums stayed unchanged. Counts cover references with GLB geometry and approximate bodies, excluding artwork such as LOGO1. Results depend on the local KiCad model library. On Pro we also hid J1 to inspect U1.

| Плата / Board | С моделью / Modeled | Условные / Approximate | Переходы / Vias | Стек / Stack |
|---|---:|---:|---:|---|
| P13Live Pro v0.6 | 137 | 6 | 307 | Шаблон / Estimated |
| 16Ch Sensor Hub | 139 | 31 | 236 | KiCad |
| Micro 8088 | 0 | 71 | 139 | Шаблон / Estimated |
| iCESIO | 0 | 38 | 98 | Шаблон / Estimated |
| THAT Mic Pre | 73 | 12 | 21 | Шаблон / Estimated |
| Trellis Core | 83 | 5 | 80 | KiCad |

[Управление и ограничения](GUI.md#3d-просмотр-сборки-и-разреза) · [Controls and limitations](GUI.md#3d-assembly-and-stack-section)

## 2026-12-20 · № 57, 16 · Механика и выбор стороны / Mechanical checks and side selection

Проверка 3D выполнена на копиях шести сборок. Первые два числовых столбца относятся к парам деталей без корпуса. Для каждой платы отдельно добавили тестовую стойку 2 × 2 мм над одной деталью. Проверка нашла все шесть стоек. Размеры искусственные. На Pro все 11 пересечений моделей и обе оценки связаны с J1. Установленный в проекте сплошной DIP-28 следует сверить с реальным разъёмом.

Checked six assembly copies in 3D. The first two numeric columns count part pairs before adding any enclosure. A 2 × 2 mm test post placed over one part per board was detected in all six cases. These were synthetic dimensions. All 11 model crossings and both estimates on Pro involve J1. Check the assigned solid DIP-28 model against the actual connector.

| Плата / Board | Пересечения / Crossings | На проверку / Review | Стойка / Post | SMD | Свободно / Open | Низ занят / Bottom blocked | Верх занят / Top blocked | DRC |
|---|---:|---:|---|---|---|---|---|---:|
| Pro v0.6 | 11 | 2 | J4 | C1 | B | F | B | 0 |
| iCESIO | 0 | 8 | IC1 | C1 | B | F | B | 225 |
| Micro 8088 | 0 | 6 | P1 | C9001 | F | F | B | 0 |
| THAT Mic Pre | 0 | 3 | C4 | C9001 | B | F | B | 0 |
| 16Ch Sensor Hub | 0 | 4 | J3 | C1 | B | F | B | 25 |
| Trellis Core | 0 | 0 | J1 | C1 | B | F | B | 0 |

Для 18 учебных вариантов убрали дорожки и переходы только на отдельных копиях. Вынесли C1 за контур. На двух выводных платах вместо C1 добавили учебный C9001. Использовали шаг 0,25 мм, зазор 0,12 мм и доступную высоту 20 или 0,01 мм на каждой стороне. Проверили сохранённые стороны, цепи и позы остальных деталей. DRC показывает число ошибок после перезаливки без обрывов и сверки схемы. Для каждого проекта оно одинаково во всех трёх вариантах. На Sensor Hub остаются термобарьеры. На iCESIO большую часть ошибок даёт общая маска U$1. Перетрассировка шести плат не проводилась. На отдельном делителе через GUI проверили переворот C1, трассировку и соответствие схеме. Все четыре счётчика KiCad равны нулю.

For 18 placement scenarios we removed tracks and vias on separate training copies only. C1 was moved outside the outline. On the two through-hole boards we added a synthetic C9001 instead. The grid step was 0.25 mm, clearance 0.12 mm and free height 20 or 0.01 mm per side. Saved sides, net assignments and other part poses were verified. DRC counts errors after refill excluding opens and schematic parity. Each board had the same count across all three variants. Sensor Hub retains thermal relief issues and the common U$1 mask accounts for most iCESIO errors. The six boards were not rerouted. A separate divider GUI test flipped C1, routed the board and verified schematic parity with all four KiCad counts at zero.

## Grid 6 / 8 · 2026-12-20

Пробы на отдельных копиях / Independent working copies, KiCad 10, 0.05 mm, seed 42, `--trial`.

| Проект / Project | Слоёв / Cu | Деталей / Parts | Исключены / Reserved In*.Cu | Конфликтные точки / Conflict points | Цепей с конфликтами в конце / Final conflicting nets |
|---|---:|---:|---|---|---:|
| [OpenFC Lite Mini](https://github.com/OpenDrone-hw/OpenFC-Lite-Mini/tree/ac645d25b5395089878845c6c40ed2e4f47457b4) | 6 | 131 | 1, 4 | 1238 → 795 → 472 | 35 |
| [Zest](https://github.com/BerkeleyLab/Zest/tree/abbbb3610970ca570d49cd2b61e20887058db8e5) | 8 | 441 | 1, 3, 5, 6 | 55950 → 19262 → 13128 | 267 |
| [Marble Mini](https://github.com/BerkeleyLab/Marble-Mini/tree/fd0d18ece617ad60b4d7705a722e69548a63c6da) | 8 | 931 | 1, 3, 6 | 114747 → 58677 → 41252 | 622 |

**RU.** Без исходной меди OpenFC остановилась на U18.2, Zest на U701.HTAB. Для трёх проходов на OpenFC закреплены все шесть цепей U18 и /OSD/OSD_SYNC (410 объектов). На Zest сохранены 32 перехода GND внутри площадок HTAB. На Marble Mini вся разводка снята. Ни одна проба не дала готовой платы, число конфликтных точек не измеряет связность или ошибки DRC. Во время работы над поддержкой слоёв менялась обработка фигурных площадок и порядок подключения GND. Приведены наблюдения отдельных запусков.

**EN.** With all copper removed, OpenFC stopped at U18.2 and Zest at U701.HTAB. The three-pass runs retained the six U18 nets plus /OSD/OSD_SYNC on OpenFC (410 items), and 32 original GND vias inside HTAB pads on Zest. Marble Mini started without tracks or vias. All trials ended with conflicts. These counts measure solver contention, not connectivity or DRC errors. Custom pad handling and GND ordering evolved during the trials. Numbers are observations from individual runs.

**Контроль / Controls.** `python3 -B -m pytest -q tests/test_multilayer.py` проверяет карту, запреты и сохранение. На копиях делителя запреты вынуждают провести дорожки через In4.Cu и In6.Cu. Оба полных запуска через GUI прошли с нулём обрывов, ошибок и предупреждений DRC и расхождений со схемой. Замечание профиля о положении C1, которое было в тех запусках, позже устранено в самом примере.

The controls force tracks through In4.Cu and In6.Cu on divider copies. Both full GUI runs had zero opens, KiCad errors, warnings and schematic mismatches. The C1 placement advisory seen in those runs has since been fixed in the example itself.

## Девять плат / Nine boards

**RU.** Обычный запуск по-прежнему использует шесть плат. Для полного набора добавьте в локальный каталог три проекта по ссылкам из таблицы выше. Скопируйте файлы из зафиксированных ревизий по путям в `tests/regression/multilayer.sha256`. Сохраните подкаталоги `openfc/hardware`, `zest/board` и `marble`. Проверка хешей обязательна. На копиях OpenFC и Zest скрипт ставит блокировки из описания трёх пробных проходов. Положение компонентов не меняется.

**EN.** The default suite still runs six boards. To extend it, use the three revisions linked in the table above. Copy the files listed in `tests/regression/multilayer.sha256` into the fixture directory, preserving `openfc/hardware`, `zest/board` and `marble`. The runner verifies checksums and applies the documented three-pass locks on copies of OpenFC and Zest. Placement stays fixed.

```bash
pack="$HOME/tmp/boards"
python3 -B tests/regression/run.py --fixtures "$pack" --nine --check
python3 -B tests/regression/run.py --fixtures "$pack" --nine --jobs 2
out=$(mktemp -d "$HOME/tmp/seed-race-XXXXXXXX")
for name in pro icesio 16Ch trellis_core thatmicpre openfc zest
do
    python3 -B tests/regression/race.py "$pack" "$name" "$out/$name"
done
python3 -B -m pytest -q tests/test_stack_race.py
```

**RU.** Соревнование использует процессы GUI, seed 42 и 7 и цель «Баланс». Укажите новую папку для каждого запуска. Проверьте `race.json`, включая причины отклонения. У Micro 8088 и Marble Mini только старые схемы `.sch`, поэтому в этом наборе они проходят одиночную проверку. Контрольные платы на 6 и 8 слоях создаются из примера делителя со схемой. Барьеры вынуждают использовать последний внутренний слой.

**EN.** The race uses GUI workers with seeds 42 and 7 and the balanced goal. Use a fresh output directory per run. Inspect `race.json` for rejection reasons. Micro 8088 and Marble Mini have legacy `.sch` files only and run individually in this pack. The 6- and 8-layer controls use the divider example with its schematic and barriers forcing the last inner layer.

### 2026-12-20 · KiCad 10.0.9 · Grid 2/4/6/8

Полные прогоны, фиксированная расстановка, до → после. Справа отдельные соревнования с оптимизацией, seed 42 и 7, цель «Баланс». / Full runs, fixed placement, before → after. The last column shows separate optimized races, seeds 42 and 7, balanced goal.

| Плата / Board | Проходы / Passes | Обрывы / Opens | Ошибки DRC | Схема / SCH | Переходы / Vias | Победитель / Winner |
|---|---:|---:|---:|---:|---:|---|
| Pro v0.6 | 106 | 0 → 0 | 0 → 0 | 0 → 0 | 307 → 307 | 7 |
| iCESIO | 268 | 0 → 0 | 224 → 224 | 236 → 236 | 98 → 101 | DRC, SCH |
| 16Ch | 12 | 0 → 0 | 0 → 0 | 0 → 0 | 236 → 201 | 42 |
| trellis_core | 18 | 0 → 0 | 0 → 0 | 0 → 0 | 80 → 84 | 84/85 > 80 |
| thatmicpre | 9 | 0 → 0 | 0 → 0 | 81 → 81 | 21 → 8 | SCH |
| Micro 8088 | 142 | 0 → 0 | 502 → 0 | — | 139 → 399 | .sch |
| OpenFC Lite Mini | 175 | 0 → — | 3 → — | 17 → — | 317 → — | +3.3V |
| Zest | 28 | 0 → 0 | 2 → 10 | 206 → 206 | 1118 → 854 | DRC, SCH |
| Marble Mini | — | 499 → — | 629 → — | — | 2797 → — | .sch |

**RU.** На обеих контрольных платах прошли оба seed с проверкой схемы и DRC. Для 6 слоёв победил 7 (28,03 мм, 4 перехода), для 8 слоёв — 42 (27,22 мм, 4 перехода). В отдельном запуске оптимизатора запрещённые внутренние дорожки сохранили UUID и геометрию. На Pro у seed 7 меньше длина и число изгибов (2830,47 мм и 1376), у 42 меньше переходов (306 против 316).

На OpenFC после перезаливки обнаружены обрывы закреплённой +3.3V, на Marble Mini нет пути к R143.2 в /MMC/SW. Итоговые платы отклонены. На Zest полный аудит с `--all-track-errors` добавил к исходным нарушениям шесть ошибок маски и две ошибки зазоров. На iCESIO при неизменном числе ошибок изменились 129 маркеров. На Micro 8088 осталось 154 предупреждения. Во всех строках «—» означает отсутствие проверенного значения.

**EN.** Both seeds passed DRC and parity on both controls. Seed 7 won on six layers (28.03 mm, four vias) and 42 on eight (27.22 mm, four vias). Standalone optimization preserved UUIDs and geometry on excluded inner layers. Pro seed 7 had shorter traces and fewer bends (2830.47 mm and 1376), while 42 used fewer vias (306 versus 316).

OpenFC failed frozen +3.3V connectivity after refill. Marble Mini could not reach R143.2 on /MMC/SW. Neither produced an accepted board. The independent Zest audit with `--all-track-errors` found six additional solder mask errors and two additional clearances. On iCESIO, 129 markers changed despite equal error counts. Micro 8088 retained 154 warnings. A dash indicates an unavailable verified measurement.
