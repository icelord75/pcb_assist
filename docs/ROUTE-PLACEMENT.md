# Расстановка DIP с проверкой трассировкой

Экспериментальная команда из корня исходников PCB Assist. Нужны Python с pcbnew, kicad-cli и компилятор C++17. В Linux рабочий каталог лучше создать в ~/tmp. Выходная папка должна быть новой и вне проекта.

```sh
python3 -B src/route_placement.py /path/board.kicad_pcb \
  "$HOME/tmp/pcb-assist-runs/board-test-01" \
  --allow U5 U6 U7 --seed 7 --step 1.27 --trials 2 --seconds 900
```

1. Сохрани плату в KiCad. Рядом должны находиться файлы проекта и схемы с их исходными именами. Для старых плат проверь правила после преобразования формата.
2. В --allow перечисли только компоненты, которые можно двигать. Например, --allow E2 B9 --unlock E2 B9 разрешает разблокировать выбранный DIP в копии. Без --unlock закреплённый корпус вызовет отказ. Пины не переназначаются.
3. --step задаёт сдвиг в мм. Проверяются один и два шага в обе стороны и разворот на 180° вокруг центра корпуса. Для рядов учитывается общая ось. --trials ограничивает число реальных проб от 1 до 32. В каждой до трёх проходов. --seconds ограничивает каждый вызов движка отдельно. Проверки KiCad и компиляция в это время не входят.
4. Открой index.html и comparison.json. Авторская плата лежит в original, новая медь на старых местах в control/routed, кандидат в search/candidate/routed. При неудаче в placement может остаться только расстановка без дорожек. Журнал passes.log содержит номер прохода с нуля, число конфликтных точек и число затронутых цепей. Эти числа не равны обрывам KiCad.

## Что проверяется

Входом служит сохранённая плата на двух слоях или четырёх с двумя внешними сигнальными слоями. Команда отклоняет заблокированную медь. На четырёх слоях внутренние плоскости оставляются для заливок. Сквозные выводы сети питания можно исключить из трассировки только после проверки связности на копии без дорожек с перезаливкой. Grid 2 читает соседний grid2.json. Контактные профили и смещённые точки подключения не поддерживаются.

Поиск проверяет одно изменение за запуск. Для первичного отбора используются расстояния до соседних выводов, число переходных на цепях, пересечения проекций линий шины и доступные сообщения движка о конфликтах. Оценка геометрии учитывает габариты с обеих сторон. После проб выбирается вариант с минимумом конфликтных точек. Для него и контроля выполняется полная трассировка с одинаковыми правилами, seed и бюджетом. Без сглаживания и ручной правки. Сравниваются сохранённые файлы после DRC с заполнением зон.

Приоритеты отбора — переходные, затем длина и изгибы. Допустимый рост длины относительно контроля до 2%. Новые ошибки и расхождения проверяются по типу, объектам и месту. Не допускаются обрывы. Сравнение ведётся с контролем, а авторская медь показана отдельно. Новые предупреждения, отсутствие схемы и существующие ошибки требуют ручной проверки. Метка improved не гарантирует электромагнитную совместимость, задержки шин, соблюдение требований к развязке или производственную готовность.

* improved — контроль пройден, best указывает на копию кандидата.
* diagnostic — требуется ручная проверка схемы или DRC.
* rejected — ухудшение, новое нарушение либо отсутствие выигрыша.
* incomplete — нет двух готовых разводок. В том числе по лимиту времени.

Во всех случаях, кроме improved, best указывает на original. Исходный проект остаётся на месте. Для отката достаточно открыть его. Ничего не устанавливается и не отправляется в сеть.

## Локальное улучшение готовой разводки

Открой сохранённую плату с дорожками и деталями внутри контура. Выбери **Мастер → Улучшить расстановку DIP**. Укажи разрешённые детали через пробел. Группы вводятся отдельно, например `U1 U2; U3 U4`. Участники группы перемещаются вместе. Закреплённые DIP требуют явного разрешения на копии. Блокировки профиля остаются в силе. Заверши ручные правки перед запуском.

```sh
python3 -B src/local_placement.py /path/board.kicad_pcb \
  "$HOME/tmp/pcb-assist-runs/local-test-01" \
  --allow U1 U2 U3 U4 --group U1 U2 --step 0.25 \
  --rounds 2 --breadth 3 --seed 7 --margin 5 --seconds 45
```

Каждый раунд проверяет до `--breadth` предложений. Первый принятый вариант становится основой следующего раунда. Шаг и запас рамки задаются в мм. Лимит времени относится к одному запуску локального движка. Для закреплённого U1 добавь `--unlock U1` только с разрешения владельца. Выбери новую выходную папку вне проекта.

Поиск сравнивает число переходных, длину и изгибы по порядку. Допускается рост длины до 2% от исходной при снижении числа переходных. Обрывы, новые замечания KiCad и изменения заливок вне рамки запрещены. Исходные ошибки могут сохраниться. Проверь итоговый отчёт DRC перед использованием платы. Работают два слоя и четыре с сигнальными дорожками только снаружи. Профили с контактными окнами или смещениями точек подключения не поддерживаются.

В мастере можно повторить анимацию попыток. График показывает лучший принятый вариант. В `result.json` поле `best` указывает на итоговую плату, включая исходную копию при отсутствии выигрыша. В `events.jsonl` записан ход поиска. Для отката открой исходный проект.

## Local improvement of a routed board

Open a saved board with tracks and all footprints inside the outline. Choose **Wizard → Improve DIP placement**. Enter movable references separated by spaces. Use `U1 U2; U3 U4` for two rigid groups. Finish pending edits first. Profile locks remain in force. Use the command above with a new output directory outside the project. Add `--unlock U1` only with permission to unlock that DIP on the copy.

Each round tries up to `--breadth` single moves, compatible DIP swaps or rigid group translations. The first accepted candidate starts the next round. Step and window margin use mm. The timeout applies to each local router call. Only two layers or four with outer signal tracks are supported. Contact windows and offset anchors are unsupported.

The search minimizes vias, then length, then bends. A via reduction may add up to 2% of the original length. Opens, new KiCad findings and fill changes outside the window block acceptance. Review existing DRC issues independently. Replay attempts in the dialog and follow the best result on the chart. See `events.jsonl` for progress and `best` in `result.json` for the selected copy. Reopen the original project to roll back.

## Повторная локальная трассировка / Adaptive retry

Если соединение заблокировано или проверка отклонила геометрию, помощник делает до одной дополнительной попытки на чистой копии последней принятой платы. Для второй попытки запас рамки удваивается до 25 мм. Если мешают вырезы или лимит площади 9000 мм², проверяются меньшие рамки. Лимит `--seconds` применяется к каждому вызову движка. При отсутствии выигрыша по стоимости повтор не нужен.

Точку подключения можно перенести за несколько коротких отрезков до сохранённой меди. Рядом можно временно снять до трёх незакреплённых сегментов других цепей с подключёнными концами. Их цепи возвращаются в задачу трассировки. В `history[].passes[]` записаны фактические границы повторной трассировки в нм (`window`), идентификаторы снятых отрезков своей цепи (`extended`) и соседних цепей (`released`), когда эти этапы выполнялись. Значение `selected_pass` отсчитывается от нуля. Файлы повтора лежат в `try-NNN/expanded/`.

В локальном режиме при сравнении заливок вне окна учитывается округление KiCad. Сравниваются число контуров и отверстий, суммарная площадь симметрической разности до 1 мкм² и ширина каждой полоски до 2 нм. Это допуск сравнения геометрии. Правила DRC сохраняются. В `fill_delta_nm2` записывается площадь в нм², при выходе за допуск — null.

A blocked route or geometry failure can trigger one retry on a fresh copy of the last accepted board. The margin doubles up to 25 mm and may shrink to fit the outline or the 9000 mm² area cap. Each router call has its own timeout. The retry may shift terminals along short stubs and temporarily remove up to three unlocked nearby spans on other nets. Both ends of each span become routing terminals. KiCad DRC and connectivity checks still apply.

Inspect `history[].passes[]` for the retry window in nm, shortened stubs (`extended`) and neighboring spans (`released`). `selected_pass` is zero-based. Retry artifacts are in `try-NNN/expanded/`. Local fill comparison requires matching outline and hole counts. Only differences forming strips at most 2 nm wide with a combined area up to 1 µm² are tolerated. `fill_delta_nm2` records the difference in nm² or null for a failed comparison.
