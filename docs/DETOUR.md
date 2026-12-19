# Contact windows and local repair · Защита окон и локальный обход

[English](../README.md) · [Русский](../README.ru.md)

[GUI instructions · Настройка в GUI](GUI.md#contact-windows)

## Experimental CLI · Grid 2

For a two-layer board with a row of SMD contacts under a shared solder mask opening, add `"contact_refs": ["J1"]` to your grid2.json, replacing J1 with your footprint reference. Each opening must be a filled, axis-aligned rectangle or rectangular polygon without a stroke on F.Mask or B.Mask inside the footprint. Pads must have distinct center positions along the long axis. Do not use pad offsets for these contacts.

The router allows each contact to exit along its own grid line across the narrow dimension. The opposite side remains available. Saved KiCad rule areas block vias and pours with a 0.05 mm margin. The track restriction belongs to PCB Assist. Recheck after manual edits. Optional `"contact_retry": true` temporarily lowers the search penalty when routing stalls. Final acceptance still requires zero grid conflicts.

The following example assumes your own single-sheet two-layer project, with matching project settings, rules and a schematic. Supply the placement/audit profile, a frozen-copper snapshot and your own routing settings. A complete reroute requires unlocked tracks. For a two-layer project without frozen nets, `protected.json` can contain `{"layers":2,"pads":{},"copper":{}}`. Use a new directory for every run.

```bash
python3 -B src/detour.py board.kicad_pcb runs/try-01 --reroute --seed 7 \
  --grid2 grid2.json --profile profile.json --frozen protected.json --via-limit 98
```

The limit applies to the entire board. The command runs Grid 2, optimizes copper, checks KiCad clearance findings and tries a local replacement. It tries planar paths first, then paths using an existing via and up to one new via. It can accept one replacement that resolves all new violations. It may fail on unrelated errors, off-grid endpoints or multiple independent faults. For an already smoothed board replace `--reroute` with `--base original.kicad_pcb` and pass the resolved grid2.json from the routing run.

Inspect `attempts.json`, `report/contacts.json`, `report/exhaustive.json` and `report/index.html`. The original DRC findings may remain. The final project is in `report/`. Intermediate candidates are diagnostic copies.

## Двухслойная плата

Добавьте в grid2.json поле `"contact_refs": ["J1"]`, заменив J1 обозначением своей детали. Общее окно на F.Mask или B.Mask должно быть заполненным прямоугольником без обводки внутри посадочного места. Поддерживается также прямоугольный полигон со сторонами вдоль осей платы. Внутри нужен один ряд SMD-площадок. Координаты центров вдоль длинной стороны должны различаться. Не задавайте offsets для этих контактов.

Собственная дорожка выходит поперёк ряда по линии сетки своей площадки. На обратной стороне можно вести дорожки. Для переходов и заливок сохраняются области запрета с запасом 0,05 мм. Выходы дорожек контролирует помощник, поэтому после правок в KiCad нужна повторная проверка. Опция `"contact_retry": true` ненадолго снижает штраф при застое поиска. Для завершения нужны нулевые конфликты сетки.

Для команды выше подготовьте свою двухслойную плату с одноимёнными схемой, настройками и правилами проекта. Передайте профиль, настройки сетки и снимок защищённой меди. Полная переразводка требует отсутствия закреплённых дорожек. Если нет защищённых цепей, допустим файл protected.json с содержимым `{"layers":2,"pads":{},"copper":{}}`. Выберите новую папку результата.

Программа разводит плату, сглаживает дорожки и ищет локальный обход по ошибкам зазоров KiCad. Сначала проверяет пути без новых переходов, затем варианты с существующим переходом и максимум одним дополнительным. Лимит задаётся для всей платы. За запуск принимается одна замена, устраняющая все новые нарушения. При нескольких независимых ошибках решение может не найтись. Для уже сглаженной платы вместо `--reroute` укажите `--base original.kicad_pcb` и передайте grid2.json с фактическим началом сетки.

Смотрите журнал attempts.json, проверку окон report/contacts.json, полный DRC report/exhaustive.json и сравнение report/index.html. В проекте могут оставаться исходные нарушения. Итоговая плата находится в report/.
