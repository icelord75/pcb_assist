# THT-01 · SMD + THT

[Русский](#ru) · [English](#en) · [Deutsch](#de) · [简体中文](#zh)

## RU

1. Сохраните неразведённую плату с замкнутым Edge.Cuts. Установите разъёмы, органы управления и крепёж вручную. Нестандартные механические детали дополнительно заблокируйте в KiCad. Оставьте за контуром только подвижные детали. Для начала нужна хотя бы одна установленная деталь с общей цепью.
2. Откройте плату без ручных правил в **Мастере → Предпросмотр SMD + THT…**. Проверьте обозначения, тип, сторону, координаты в мм и угол. Нажмите **На этот запуск**. До старта можно сбросить предложение. Мастер сохраняет профиль только в папке запуска.
3. Запустите расстановку и трассировку. Проверьте зазоры, выходы дорожек, доступ для пайки, шелкографию, обрывы и DRC. Сверьте цепи со схемой. Без современной схемы доступен одиночный запуск без проверки соответствия.
4. Compact использует шаг 0,5 мм, зазор 0,65 мм и четыре поворота с шагом 90°. У каждой детали должна быть однозначная пара выводов в общей цепи с уже установленной деталью. При наличии надписей платы сравниваются два варианта. Области надписей резервируются, если детали помещаются и оценка длины связей по минимальному остовному дереву растёт не более чем на 5 %. Иначе проверьте шелкографию вручную. Предупреждение сохраняется в профиле как `review_silkscreen`.

Поддерживаются корпуса с нумерованными металлизированными отверстиями. Сторона THT сохраняется. Корпус, площадки и сверловка резервируют общий прямоугольник с обеих сторон, в том числе между рядами DIP. Центр корпуса или хотя бы один вывод внутри контура означает, что деталь уже установлена. Смешанные корпуса, NPTH и механика требуют ручной установки. Платы с дорожками, переходными или областями правил KiCad не поддерживаются в этом режиме. Распознавание разъёмов по обозначениям и названиям корпусов приблизительное. Вручную проверьте корпус устройства, полярность и направление разъёмов.

## EN

1. Save an unrouted board with a closed Edge.Cuts outline. Place connectors, controls and mounting hardware first. Lock custom mechanical parts in KiCad. Park movable parts outside. At least one placed part must share a net with a parked part.
2. Without manual rules, open **Wizard → Preview SMD + THT…**. Review references, type, side, coordinates in mm and angle. Choose **Use for this run** or reset the proposal. The profile is saved with the run only.
3. Start placement and routing. Inspect clearance, pad exits, solder access, silk, opens, DRC and schematic parity. Without a modern schematic only single runs without parity checks are available.

Compact uses a 0.5 mm pitch with 0.65 mm spacing and four orthogonal rotations. Each step requires a unique pad pair on a shared net. The planner prefers reserving board text unless this prevents placement or adds over 5% to the estimated spanning tree length. Without this reservation the planner sets `review_silkscreen`. A footprint origin or pad centre inside the board keeps the part fixed. Numbered plated through holes stay on the mounting side. The combined body, pad and drill rectangle is reserved on both sides, including between DIP rows. Place mixed footprints, NPTH and mechanics manually. Tracks, vias and KiCad rule areas block this mode. Connector detection is heuristic. Check enclosure fit, polarity and connector orientation manually.

## DE

1. Eine unverdrahtete Platine mit geschlossener Kontur speichern. Anschlüsse, Schalter und Befestigungen zuerst platzieren. Mechanische Sonderteile sperren. Bewegliche Bauteile außerhalb der Kontur ablegen. Ein bereits platziertes Bauteil muss ein gemeinsames Netz haben.
2. Im Assistenten ohne manuelle Regeln **SMD + THT Vorschau…** öffnen. Referenzen, Seite, Position und Winkel prüfen. **Für diesen Lauf** wählen.
3. Nach dem Routing Lötzugang, Beschriftungen, offene Verbindungen, DRC und Schaltplan prüfen. THT bleibt auf der ursprünglichen Seite und reserviert auf beiden Seiten Platz. Mischgehäuse und NPTH manuell platzieren. Leiterbahnen, Durchkontaktierungen und Regelbereiche verhindern diesen Modus.

## ZH

1. 保存板框闭合且尚未布线的电路板。先放好接插件、开关和安装件，锁定特殊机械件。将可移动元件放在板框外。至少有一个已放置的元件应与待放置元件共用网络。
2. 在没有手动规则的情况下打开向导，选择 **预览 SMD + THT…**，检查位号、安装面、坐标和角度，选择 **仅用于本次运行**。
3. 布线后检查焊接空间、丝印、未连接项、DRC 和原理图一致性。通孔元件保留原安装面，电路板两面均预留空间。混合封装及非金属化孔需手动放置。此模式不支持已有走线、过孔或规则区域的电路板。

## CLI

```bash
python3 src/auto_profile.py board.kicad_pcb tht.json --tht --lang RU
python3 src/assist.py board.kicad_pcb placed --place --placement-only --profile tht.json
```

`--lang RU|EN|DE|ZH` · `--step 0.5` · `--gap 0.65`

`--tht` → `"allow_tht": true` in the placement profile. Without opt-in the planner remains SMD-only. Use a new JSON file and a new output directory. The second command places components only. Open the saved copy in KiCad or route it in PCB Assist.

## Соревнование расстановок / Placement race

**RU.** В мастере выберите режим рядом с «Предпросмотр SMD + THT». По умолчанию мастер предлагает Balanced. Вариант Compact сохраняет прежний алгоритм и остаётся стандартным в CLI. Grid отдаёт приоритет рядам, промежуткам и одинаковой ориентации. Balanced слабее поощряет выравнивание и допускает более мелкий шаг. Нажмите «Соревнование расстановок» в списке режимов и откройте предпросмотр, чтобы сравнить все три варианта. В списке под картами можно выбрать любой вариант, прошедший проверку выходов. Подтверждение действует на один запуск. Повторное распределение по сторонам и пробная перестановка при этом отключены.

**EN.** Choose a mode next to Preview SMD + THT. The wizard defaults to Balanced. Compact preserves the earlier algorithm and remains the CLI default. Grid prioritizes rows, spacing and common orientation. Balanced gives alignment less weight and allows finer steps. Choose Placement race and preview all three layouts. The selector below the maps lets you override the recommendation with any layout that passed the escape check. Approval applies to one run, with automatic side changes and adaptive repositioning disabled.

**DE.** Neben der Vorschau Compact (bisherige Methode), Grid (Reihen und einheitliche Ausrichtung) oder Balanced (Kompromiss, voreingestellt) wählen. Mit „Platzierungsvergleich“ alle drei Varianten prüfen. Unter den Karten eine Variante mit freien Ausgängen auswählen und für diesen Lauf bestätigen. Die geschätzte Länge ist keine gemessene Leiterbahnlänge.

**ZH.** 在预览旁选择 Compact（原有算法）、Grid（优先对齐和统一方向）或 Balanced（默认折中模式）。选择“布局比较”并打开预览，可对比三种布局。在图下方选择通过引出检查的方案，仅对本次运行生效。估算长度并非实际走线长度。

```bash
python3 src/auto_profile.py board.kicad_pcb profile.json --tht --mode balanced
python3 src/auto_profile.py board.kicad_pcb candidates --tht --mode race --lang RU
python3 assist.py board.kicad_pcb placed --place --placement-only --profile candidates/placement-grid.json
```

**RU.** Для соревнования задайте новую папку. В ней появятся `comparison.json` и профили `placement-*.json`. При необходимости укажите `--rules grid2.json` или `--rules grid.json`. При отсутствии победителя CLI возвращает код 2. Профиль с ошибкой или заблокированными цепями можно изучить, но он не участвует в выборе. Отдельный режим строит профиль без соревнования и проверки выходов в предпросмотре.

**EN.** Race output must be a new directory. It contains `comparison.json` and `placement-*.json`. Supply `--rules grid2.json` or `--rules grid.json` if needed. No winner returns exit code 2. A profile that failed the probe may be inspected but cannot win. Single-mode preview generates a profile without the race or its escape check.

### Оценки / Scoring

- **Шаг / Pitch.** Grid выбирает 1,27 мм при нескольких DIP, 2,54 мм для полностью дюймовых двухвыводных наборов, 0,25 мм для SMD и 0,5 мм в остальных случаях. Balanced делит шаг пополам до нижней границы 0,25 мм. Явный `--step` имеет приоритет. / Grid uses 1.27 mm for multiple DIPs, 2.54 mm for all-imperial two-pin sets, 0.25 mm for SMDs and 0.5 mm otherwise. Balanced halves the pitch with a 0.25 mm floor. An explicit `--step` overrides this.
- **Связи / Connections.** Сумма длин минимальных остовных деревьев по центрам площадок в проекции. Дополнительный вес получают небольшие общие цепи и группы от трёх цепей с общим префиксом и числовым индексом. Для конденсаторов учитывается ближайший вывод крупной микросхемы на общей цепи. Схемное назначение цепей нужно проверить вручную. / The sum of projected minimum spanning tree lengths across pad centres. Small shared nets and groups of at least three numbered nets receive extra weight. Capacitors favour nearby shared pins of larger devices. Verify circuit intent manually.
- **Ровность / Regularity.** Среди повторяющихся семейств 70% веса получает доля параллельных деталей с совпадением X или Y центров в пределах 0,05 мм, 30% — доля деталей с самым частым углом в семействе. Одиночные корпуса исключены. / Among repeated families, 70% measures parallel parts sharing a centre axis within 0.05 mm and 30% measures common orientation. Unique packages are excluded.
- **Рекомендация / Recommendation.** После проверки каждой цепи по отдельности минимизируется `mm / shortest_mm - 0.002 × order`, где `order` от 0 до 100. При равенстве предпочтителен Balanced. Конкуренция цепей за место, реальная длина дорожек и переходные станут известны только после трассировки. / Among layouts with every net reachable in isolation, minimize the formula above using order on a 0–100 scale. Ties favour Balanced. Congestion, actual length and via count require routing.
