# Производство / Fabrication

## Русский

Справочник проверен 18.12.2026. Нажмите на название поставщика для перехода к первоисточнику. Регион относится к поставщику или услуге. Место изготовления уточняйте при заказе. Столбец L показывает доступные в помощнике варианты. Для старых PDF и Wiki обязательно перепроверьте условия. Минимумы могут требовать доплаты и быть несовместимы в одном заказе.

1. Сохраните плату рядом с одноимённым проектом KiCad. Откройте **Производство**. Выберите исходник или сохранённый результат и технологию. Для Резонита укажите толщину исходной фольги. Для смешанного стека сверьте каждый слой вручную.
2. Нажмите **Проверить и собрать ZIP**. Под каждой платой понимается сохранённый файл на диске. Помощник создаёт отдельную папку в каталоге запусков. Он обновляет заливки на копии, проверяет замкнутый контур, активные ошибки DRC, обрывы и соответствие одноимённой схеме при наличии. Действуют правила проекта. Замыкание, пересечение дорожек или обрыв останавливает архив, даже если проверка в проекте отключена. [Подробнее](#hidden).
3. Загляните в **Папку результата**. В report.json записаны исходный путь, SHA-256 платы, профиль, размеры, замечания и SHA-256 файлов. В drc.json есть подробности. Отдельная проверка готовой меди по профилю создаёт clearance.json и dfm.html. При ошибке ZIP не выдаётся. Предупреждения требуют просмотра.
4. В ZIP для голой платы входят Gerber X2 всех слоёв меди, обе маски и шелкографии, Edge.Cuts и непустые файлы сверловки Excellon PTH/NPTH. Паста, BOM, координаты, проект и отчёты остаются за пределами ZIP. Проверьте совмещение слоёв, окон контактов и пазов в GerbView и предпросмотре завода. Отправка выполняется вручную.

## English

Sources reviewed on 2026-12-18. Vendor links lead to the published process limits. Region identifies the service or supplier. Confirm plant location, current terms (especially archived PDFs and wikis), possible surcharges and combinations of minima. L shows layer counts offered in this tool.

1. Save the board beside the matching KiCad project. In **Fabrication** select the saved source or result and a service. Rezonit uses starting foil thickness. Check each layer of mixed stacks manually.
2. **Check and build ZIP** creates a separate run. It refills a snapshot and checks the closed outline, active DRC errors, opens and parity with the matching schematic when present. Project rules apply. A short, a track crossing or an open blocks the archive even when the project turns that check off. [Details](#hidden).
3. **Output folder** opens the run. Inspect report.json for the source path, board SHA-256, profile, measurements, findings and file hashes. See drc.json for details. A separate process check on filled copper produces clearance.json and dfm.html. Errors block ZIP creation. Review warnings.
4. The bare-board ZIP includes all copper, masks, legends, Edge.Cuts in Gerber X2 and nonempty PTH/NPTH Excellon files. Paste, BOM, positions, project and reports are excluded. Check layer registration, exposed contacts and slots in GerbView and the vendor preview before manual submission.

## Профили / Profiles

[JSON](../assets/fabricators.json) · L — слои / layers · W/S — дорожка и зазор / track and gap (mm)

| Регион / Region | Завод / Vendor | Услуга / Service | L | W/S | ID |
|---|---|---|---|---|---|
| RU | [Резонит](https://www.rezonit.ru/pcb/odnostoronnie-i-dvustoronnie/urgent/) | Базовый / Basic · 18 µm | 2 | 0.125 / 0.125 | `rezonit-2-18-base` |
| RU | [Резонит](https://www.rezonit.ru/pcb/odnostoronnie-i-dvustoronnie/urgent/) | Продвинутый / Advanced · 18 µm | 2 | 0.1 / 0.1 | `rezonit-2-18-adv` |
| RU | [Резонит](https://www.rezonit.ru/pcb/odnostoronnie-i-dvustoronnie/urgent/) | Базовый / Basic · 35 µm | 2 | 0.2 / 0.2 | `rezonit-2-35-base` |
| RU | [Резонит](https://www.rezonit.ru/pcb/odnostoronnie-i-dvustoronnie/urgent/) | Продвинутый / Advanced · 35 µm | 2 | 0.15 / 0.15 | `rezonit-2-35-adv` |
| RU | [Резонит](https://www.rezonit.ru/pcb/mnogosloynye-platy-tipovye-sborki/) | Базовый / Basic · 18 µm | 4 | 0.125 / 0.125 | `rezonit-4-18-base` |
| RU | [Резонит](https://www.rezonit.ru/pcb/mnogosloynye-platy-tipovye-sborki/) | Продвинутый / Advanced · 18 µm | 4 | 0.1 / 0.1 | `rezonit-4-18-adv` |
| RU | [Резонит](https://www.rezonit.ru/pcb/mnogosloynye-platy-tipovye-sborki/) | Базовый / Basic · 35 µm | 4 | 0.2 / 0.2 | `rezonit-4-35-base` |
| RU | [Резонит](https://www.rezonit.ru/pcb/mnogosloynye-platy-tipovye-sborki/) | Продвинутый / Advanced · 35 µm | 4 | 0.15 / 0.15 | `rezonit-4-35-adv` |
| RU | [ЭЛЕКТРОконнект](https://pselectro.ru/tehnologiceskie-vozmoznosti-izgotovlenia-pecatnyh-plat-77980/) | Стандарт / Standard · 12 µm | 2/4 | 0.1 / 0.1 | `ec-12` |
| RU | [ЭЛЕКТРОконнект](https://pselectro.ru/tehnologiceskie-vozmoznosti-izgotovlenia-pecatnyh-plat-77980/) | Стандарт / Standard · 18 µm | 2/4 | 0.125 / 0.125 | `ec-18` |
| RU | [ЭЛЕКТРОконнект](https://pselectro.ru/tehnologiceskie-vozmoznosti-izgotovlenia-pecatnyh-plat-77980/) | Стандарт / Standard · 35 µm | 2/4 | 0.175 / 0.175 | `ec-35` |
| RU | [ПСБ технологии](https://www.pcbtech.ru/tekhnologicheskie-vozmozhnosti-po-pechatnym-platam) | Упрощённые / Simplified · 18/35 µm | 4 | 0.1 / 0.1 | `pcbtech` |
| CN | [JLCPCB](https://jlcpcb.com/capabilities/Capab) | 1 oz | 2 | 0.1 / 0.1 | `jlcpcb-2-1` |
| CN | [JLCPCB](https://jlcpcb.com/capabilities/Capab) | 2 oz | 2 | 0.16 / 0.16 | `jlcpcb-2-2` |
| CN | [JLCPCB](https://jlcpcb.com/capabilities/Capab) | 1 oz | 4 | 0.09 / 0.09 | `jlcpcb-4-1` |
| CN | [JLCPCB](https://jlcpcb.com/capabilities/Capab) | 2 oz | 4 | 0.15 / 0.15 | `jlcpcb-4-2` |
| CN | [PCBWay](https://www.pcbway.com/capabilities.html) | Standard | 2/4 | 0.1 / 0.1 | `pcbway` |
| CN | [Seeed Studio](https://wiki.seeedstudio.com/Service_for_Fusion_PCB/) | Fusion · Wiki · 6 mil | 2/4 | 0.1524 / 0.1524 | `seeed` |
| CN | [Elecrow](https://www.elecrow.com/download/quote/PCB_Specification_FAQ.pdf) | Regular · 1 oz | 2/4 | 0.15 / 0.15 | `elecrow-1` |
| CN | [Elecrow](https://www.elecrow.com/download/quote/PCB_Specification_FAQ.pdf) | Regular · 2 oz | 2/4 | 0.25 / 0.25 | `elecrow-2` |
| EU | [AISLER](https://community.aisler.net/t/2-layer-1-6-mm-35-m-hasl-design-rules/3735) | HASL · 1.6 mm · 35 µm | 2 | 0.2 / 0.15 | `aisler` |
| EU | [Eurocircuits](https://www.eurocircuits.com/services/pcb-proto/) | PCB Proto · 18/35 µm | 2/4 | 0.15 / 0.15 | `eurocircuits` |
| EU | [Multi-CB](https://www.multi-circuit-boards.eu/leiterplatten-design-hilfe/design-parameter.html) | Standard | 2/4 | 0.1 / 0.1 | `multi-cb` |
| US | [OSH Park](https://docs.oshpark.com/services/four-layer/) | 4 Layer Prototype | 4 | 0.127 / 0.127 | `oshpark` |
| US | [Bay Area Circuits](https://bayareacircuits.com/pcb-capabilities/) | Standard | 2/4 | 0.1016 / 0.1016 | `bay` |
| US | [Royal Circuits](https://www.royalcircuits.com/wp-content/uploads/2020/11/Royal-PCB-Capabilities-Chart.pdf) | Standard · PDF 2020 | 2/4 | 0.0762 / 0.0762 | `royal` |
| US | [AdvancedPCB / APCT](https://www.advancedpcb.com/getmedia/68280c59-ac23-43ab-8163-8365cf127d5e/CorpManCapabilities6-19-2023.pdf) | Standard · PDF 2023 | 2/4 | 0.0762 / 0.0762 | `apct` |

## Границы проверки / Scope

Проверки зависят от заполненных полей профиля. Пропуски означают отсутствие проверки. Ширина дорожек, номинал отверстий, площадки и пояски сквозных переходов берутся из платы. Локальная настройка заливки записывается для справки. KiCad проверяет фактическую медь после перезаливки. Сверло завода и готовое отверстие могут отличаться. Для предварительного сравнения используется номинал KiCad. Уточните компенсацию металлизации. Толщина платы в профиле проверяется на совпадение. Толщину меди выбирает пользователь.

Контроль файлов сверяет назначение и полярность слоёв с заданием KiCad, начало координат, идентификатор проекта, наличие рисунка, центры отверстий, диаметр инструмента и концы пазов G85 с учётом поворота. Поддерживаются обычные сквозные отверстия. Проверка не сравнивает весь рисунок меди с исходником. Согласуйте стек, импеданс, допуски, отступы от края, маску и формат данных с заводом. См. [проверки DFM](#dfm).

Checks depend on populated fields. Missing fields are unchecked. The tool reads track widths, nominal holes, through-via pads and rings from the board. Zone settings are informational. KiCad checks the actual refilled copper. Drill tools and finished diameters may differ. The nominal KiCad value is a screening proxy. Confirm plating compensation. Board thickness, if specified, must match. Copper weight is user-selected.

File checks cover job layer functions, polarity, origin, project ID, graphics presence, hole centres, tool diameter and rotated G85 slot endpoints. Through holes only. Full copper image comparison is outside scope. Confirm stackup, impedance, tolerances, edge distances, mask and file conventions with the fabricator. See [DFM checks](#dfm).

<a id="dfm"></a>
## DFM · № 49

Проверено 19.12.2026 по таблицам Резонита для [двусторонних](https://www.rezonit.ru/pcb/odnostoronnie-i-dvustoronnie/urgent/) и [многослойных](https://www.rezonit.ru/pcb/mnogosloynye-platy-tipovye-sborki/) плат. Checked against the Rezonit two-layer and multilayer tables on 2026-12-19. All dimensions in mm.

| Параметр / Parameter | Базовый / Basic | Продвинутый / Advanced |
|---|---:|---:|
| Дорожка и зазор, фольга 18 мкм / Track and gap, 18 µm | 0.125 | 0.100 |
| Зазор от заливки, 18 мкм / Zone gap, 18 µm | 0.200 | 0.150 |
| Дорожка и зазор, 35 мкм / Track and gap, 35 µm | 0.200 | 0.150 |
| Зазор от заливки, 35 мкм / Zone gap, 35 µm | 0.200 | 0.200 |
| Металлизированное отверстие / Plated hole | 0.300 | 0.200 |
| Поясок via / Via ring | 0.150 | 0.100 |
| Поясок монтажной площадки / Component pad ring | 0.200 | 0.150 |
| От края отверстия до отверстия / Hole to hole | 0.200 | 0.200 |
| NPTH / Зазор до меди / Copper gap | 0.500 / 0.200 | 0.500 / 0.200 |
| От PTH до внутренней меди / PTH to inner copper | 0.250 | 0.250 |
| Фрезеровка, включая вырезы / Routed edges and cutouts | 0.250 | 0.250 |
| От окна H-9100 до чужой меди / Mask opening to foreign copper | 0.100 | 0.075 |
| Маркировка, высота / штрих · Legend height / stroke | 1.000 / 0.150 | 1.000 / 0.150 |
| Толщина / диаметр до 2 мм включительно · Aspect ratio ≤ 2 mm | 7 | 10 |
| Свыше 2 до 2,5 мм / Above 2 through 2.5 mm | 7 | 7 |
| Свыше 2,5 мм / Above 2.5 mm | 5 | 5 |

**Как читать результат.** DRC учитывает правила проекта и схему при её наличии. DFM повторно проверяет ту же медь на отдельной копии. Для разных цепей действуют минимумы профиля с сохранением более строгих общих минимумов платы. Пользовательские правила проекта проверяются в первом проходе. Маркировка проверяется по высоте и толщине текста. Тонкие графические примитивы требуют просмотра, поскольку вместе могут образовывать залитый рисунок. Разрешённые общие окна маски тоже требуют проверки. Для пазов берётся меньший размер сверловки. Согласуйте инструмент, припуски, специальные окна, полуотверстия, цвет маски и монтажные отверстия с заводом. При скрайбировании нужен отдельный отступ 0,40 мм. Профили рассчитаны на фрезеровку.

Счётчик показывает число сообщений. Один объект может нарушать несколько правил или фигурировать в обоих проходах. KiCad может ограничить выдачу однотипных ошибок. Пустой профильный параметр означает отсутствие отдельной проверки. Толщина меди в готовом стеке может отличаться от исходной фольги. Автоматического выбора фольги по готовой меди нет.

**Interpretation.** Project DRC uses project rules and the schematic when available. A second copy checks the same filled copper against process limits, retaining stricter board-wide minima. Project-specific custom rules run in the first pass. Legend text height and stroke are checked. Review thin graphics manually since they may form filled artwork. Review intentional shared mask openings as well. Slots use their minor drill dimension. Confirm tool allowances, special openings, castellations, mask colour and mounting holes with the vendor. The profiles assume milling. V-scoring requires a separate 0.40 mm clearance.

Counts refer to findings. An object can trigger several rules or appear in both passes. KiCad may cap repeated violations. Missing values mean no dedicated process check. Starting foil is user-selected because finished copper thickness can differ.

<a id="hidden"></a>
### Проверки, отключённые в проекте / Checks disabled in the project

- **Всегда ошибка.** Замыкание, пересечение дорожек разных цепей, наложение заливок, обрыв, незамкнутый контур, вывод без отверстия и медь на отключённом слое. Уровень проверки в проекте и правила `.kicad_dru` этого не меняют. Файлы проекта остаются прежними.
- **Исключено вручную.** Место, которое вы исключили в окне DRC KiCad, не останавливает архив. Оно попадает в отчёт как предупреждение вместе с вашим комментарием. Просмотрите такие места перед заказом.
- **Проверки отключены.** Остальные отключённые проверки и правила `.kicad_dru` с уровнем `ignore` или `exclusion` перечислены в одном предупреждении. Если отключён зазор, указано, что проверен только предел завода. Проверки, которые KiCad отключает сам в новых проектах и шаблонах, не упоминаются.
- **Перерезанная медь.** Место, где отверстие или край платы разрезает медь, показано всегда. Если такая проверка в проекте отключена, это предупреждение. KiCad считает такую цепь целой, а на готовой плате будет обрыв.
- PCB Assist просит KiCad показать все ошибки каждой дорожки. Если рядом с исключённым местом появилось ещё одно, включите в окне DRC «Сообщать о всех ошибках для каждой дорожки» и решите по нему отдельно.
- **Особые правила не применились.** Из-за одной опечатки в `.kicad_dru` KiCad отбрасывает весь файл и не сообщает об этом. PCB Assist проверяет, что правила прочитаны. Если нет, это ошибка, и архив не создаётся. Откройте «Параметры платы», раздел «Особые правила», и исправьте файл.
- **Схема не читается.** Пустой или повреждённый файл схемы KiCad пропускает молча, а повреждённый вложенный лист считает пустым. PCB Assist открывает каждый лист отдельно. Повреждённый или потерянный лист останавливает архив, даже если он лежит вне папки проекта. Лист, в пути к которому есть переменная вида `${KIPRJMOD}`, KiCad не загружает, поэтому он считается потерянным. Если схемы рядом с платой нет, исправный лист лежит вне папки проекта или KiCad на этом компьютере не умеет открывать схемы, это предупреждение: плата не сверена или сверена не полностью.
- **Вывод без меди.** Металлизированный вывод с цепью останавливает архив, если на верхней или нижней стороне отверстие не оставляет вокруг себя меди площадки. Учитываются форма, смещение, поворот и другие площадки той же цепи в этом же посадочном месте, например под тепловыми отверстиями. Дорожки и заливки площадку не заменяют. Полоска тоньше 0,02 мм медью не считается. Если часть площадки у отверстия осталась или срезан только внутренний слой, действуют проверки KiCad и предел завода. Крепёжные отверстия без цепи архив не останавливают.

In English:

- **Always an error.** Shorts, crossing tracks of different nets, overlapping pours, opens, an open outline, a through-hole pad without a hole and copper on a disabled layer. Severity settings and `.kicad_dru` rules cannot change this. Project files stay untouched.
- **Excluded by hand.** A place you excluded in the KiCad DRC window does not block the archive. The report lists it as a warning with your comment. Review these places before ordering.
- **Checks disabled.** Other disabled checks and `.kicad_dru` rules with `ignore` or `exclusion` severity appear in one warning. If clearance is off, the report says that only the factory limit was checked. Checks that KiCad itself turns off in new projects and templates are not mentioned.
- **Cut copper.** A place where a hole or the board edge cuts copper is always shown. It is a warning when the project turns that check off. KiCad treats the net as connected, but the finished board has an open.
- PCB Assist asks KiCad for every error of each track. If another place appears next to an excluded one, enable "Report all errors for each track" in the DRC window and decide on it separately.
- **Custom rules not applied.** One typo in `.kicad_dru` makes KiCad drop the whole file without a message. PCB Assist checks that the rules were read. If they were not, this is an error and no archive is built. Open Board Setup, Custom Rules, and fix the file.
- **Unreadable schematic.** KiCad silently skips an empty or damaged schematic and treats a damaged sub-sheet as empty. PCB Assist opens every sheet separately. A damaged or lost sheet blocks the archive, even outside the project folder. KiCad does not load a sheet whose path has a variable such as `${KIPRJMOD}`, so it counts as lost. If there is no schematic next to the board, a readable sheet lies outside the project folder or KiCad on this computer cannot open schematics, this is a warning: the board was not compared, or only in part.
- **Pad without copper.** A plated pad with a net blocks the archive if its hole leaves no pad copper around itself on the top or bottom side. Shape, offset, rotation and other pads of the same net in the footprint count, for example the exposed pad over thermal vias. Tracks and pours do not replace the pad. A strip thinner than 0.02 mm does not count as copper. If part of the pad remains at the hole, or only an inner layer is cut, the KiCad checks and the factory limit apply. Mounting holes without a net do not block the archive.

## Шелкография / Silkscreen

Профиль задаёт минимальную высоту текста `silk_height_mm` и толщину штриха `silk_stroke_mm` в миллиметрах. Для `rezonit-4-18-adv` в каталоге указаны 1,00 и 0,15 мм соответственно. Автокоррекция применяет только заданные нормы. Нарушения высоты и толщины текста блокируют экспорт. Тонкая графика остаётся предупреждением, поскольку штрих может быть частью залитой фигуры. Проверьте графику вручную. [Порядок проверки в GUI](GUI.md#автокоррекция-шелкографии--fix-silkscreen).

Profiles specify minimum text height (`silk_height_mm`) and stroke (`silk_stroke_mm`) in millimetres. The catalog sets 1.00 and 0.15 mm respectively for `rezonit-4-18-adv`. Automatic correction uses only supplied limits. Text height and stroke failures block export. Thin artwork triggers a warning because strokes may belong to filled shapes. Review it manually. [GUI walkthrough](GUI.md#автокоррекция-шелкографии--fix-silkscreen).
