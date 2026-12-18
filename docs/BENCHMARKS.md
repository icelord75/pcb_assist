# Placement and routing tests · Сравнение расстановки и трассировки

[English](../README.md) · [Русский](../README.ru.md) · [Routing CSV](routing.csv) · [Placement CSV](placement.csv)

## Routing · 18 Dec 2026

KiCad 10.0.9 checked saved copies after zone refill. The comparison uses the original fixed placements. iCESIO V2 started from the two-layer b21 copy without tracks or vias. P13Live Pro v0.6 used a four-layer intermediate board with locked circuits, the core rail and GND on In1.Cu. The audit added the In2.Cu 3.3 V pour when absent. PCB Assist retained the 26 protected Pro nets.

| Board | Initial opens | Initial DRC errors | Nominal tracks | Via / drill |
|---|---:|---:|---|---|
| iCESIO V2 | 111 | 226 | 0.10 mm, 0.20 mm clearance | 0.50 / 0.20 mm |
| Pro v0.6 | 320 | 0 | 0.10 mm signal, 0.15 mm power | 0.45 / 0.20 mm |

The CSV gives the percentage of initial opens removed, calculated as `100 × (1 − remaining / initial)`. Opens and schematic discrepancies are separate from DRC errors. Counts include pre-existing violations. Length includes existing traces and excludes pours. Comparing length or via count across incomplete routes is misleading.

- PCB Assist used seed 7 for iCESIO and 61 for Pro. It had MODE and PRGM entry offsets and Pro-specific routing priorities. Other tools did not receive those hints.
- Freerouting 2.6.0 and FastRoute 0.2.0 received the same DSN per board. Only copper was imported from SES to avoid placement rounding. Freerouting completed eight passes on iCESIO. Only one pass produced a checkable file on Pro. FastRoute had a 540 s limit. Track width accounts for 153 of its 199 Pro errors.
- KiCadRoutingTools 0.24.18 used `--keep-placement` and `--board-rules`. The 660 s limit left snapshots from steps 5 and 8 respectively. Its Pro result predates the main routing step. Vulcan’s Trials 1.0.0 did not produce a board within the tested CPU limits, so it has no routing score.
- Runs shared CPU time and included different amounts of compilation and verification. The outcomes describe these runs only. The test boards are not distributed here. The contact-window experiment used a later revision and is excluded from the comparison.

## Placement · Отдельный тест расстановки

The figures below are **before routing**. Each cell shows **parts outside the board / pairs of overlapping bounding boxes / estimated minimum spanning tree length in mm**. The last measure estimates wire length from pad coordinates. It omits obstacles, layers and vias. Bounding boxes are a conservative proxy for collisions.

| Method / Метод | iCESIO V2 | Pro v0.6 |
|---|---:|---:|
| Input / Исходная плата | 0 / 3 / 683.69 | 0 / 7 / 2422.56 |
| PCB Assist | 0 / 0 / 698.02 | 0 / 0 / 2303.24 † |
| KiCadRoutingTools · 5k | 3 / 14 / 922.32 | 5 / 31 / 3656.47 |
| Vulcan’s Trials | 29 / 0 / 1826.82 | 0 / 62 / 4395.08 |

† Experimental Pro placement, trial 2. The normal placement search stopped at U1. During the experiment U1 drill sizes were temporarily zeroed in memory for its placement and restored before placing other parts. Duplicate SW1 pad names were temporarily distinguished. C51, C50 and C19 were prioritised after U1. This procedure is outside the standard workflow. There were 37 silk warnings. Vulcan’s Trials changed pad data on both boards. The [CSV](placement.csv) includes the other trials and schematic discrepancy counts.

## Условия испытаний

18 декабря 2026 года проверяли сохранённые копии в KiCad 10.0.9 после пересчёта зон. Положение деталей при трассировке сохранялось. Для iCESIO взяли двухслойный вариант b21 без дорожек и переходов. Для Pro — промежуточную плату v0.6 с закреплёнными узлами, шиной питания ядра и землёй на In1.Cu. Если заливка 3,3 В на In2.Cu отсутствовала, её добавляли при проверке. PCB Assist сохранил 26 защищённых цепей Pro.

В CSV процент показывает, какая доля исходных обрывов устранена. Обрывы и расхождения со схемой считаются отдельно от ошибок DRC. Начальные ошибки входят в итоговые счётчики. Длина учитывает уже проложенные дорожки и не включает заливку. Сравнивать длину и число переходов у недоведённых до конца вариантов некорректно.

- У PCB Assist были дополнительные подсказки для точек подключения MODE и PRGM и приоритетов Pro. Для iCESIO использовали seed 7, для Pro — 61.
- Freerouting и FastRoute получили одинаковый DSN для каждой платы. Из SES переносили только медь, чтобы избежать округления координат компонентов. У Freerouting на iCESIO было восемь проходов, на Pro сохранился результат одного прохода. Лимит FastRoute составил 540 с. На Pro 153 из 199 ошибок относятся к ширине дорожек.
- KiCadRoutingTools с параметрами `--keep-placement` и `--board-rules` за 660 с сохранил только промежуточные результаты шагов 5 и 8. На Pro до сохранения основного этапа трассировки дело не дошло. Vulcan’s Trials не успел сохранить плату в отведённое время.
- Программы работали на CPU параллельно с разными лимитами. Прогоны различались объёмом подготовки и проверок. Из этих данных нельзя делать вывод о скорости движков. Поздний опыт с контактными окнами в таблицу не входит.

В таблице расстановки указаны число деталей за контуром, число пар пересекающихся габаритных прямоугольников и оценка длины минимального остовного дерева в мм. Оценка не учитывает препятствия, слои и переходы. Расстановка проверялась до разводки.

† На Pro показан второй экспериментальный вариант. Штатный поиск остановился на U1. Для поиска позиции U1 в памяти временно обнулили размеры сверления и восстановили их до размещения остальных деталей. Одноимённые выводы SW1 временно различили. После U1 первыми ставили C51, C50 и C19. Эта процедура не входит в штатный запуск. Осталось 37 предупреждений шелкографии. Vulcan’s Trials изменил данные площадок на обеих платах.
