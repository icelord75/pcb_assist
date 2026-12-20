# PCB Assist Desktop · RU / EN

[English](#english) · [Конфигурация](REFERENCE.md) · [Первый проект](GETTING_STARTED.md)

## Установка, демо и запуск из KiCad

Из корня репозитория выполните `python3 -B tools/install.py`. Для установки в профиль Linux нужны KiCad 10 с Python-модулями pcbnew и wx, kicad-cli, NumPy, PyCairo (`import cairo`), PyQt6 с CreateNewSession и g++ с C++17. Установщик проверяет зависимости. Он работает без sudo и загрузки пакетов.

- Запустите **PCB Assist** из меню приложений или командой `~/.local/bin/pcb-assist`. Для обновления повторите установку из обновлённого репозитория с прежними параметрами.
- Выберите **Демо → Открыть копию**. Обычный делитель подходит для расстановки. На второй плате можно проверить дуги и вырез. Каждый выбор создаёт проект в `~/tmp/pcb-assist-demos`. Исходные примеры сохраняются. После загрузки нажмите **Мастер**.
- При наличии полного [локального набора](REGRESSION.md) выполните `python3 -B tools/install.py --local-demos`. В каталог добавятся шесть проектов по путям из локального манифеста. Приватные платы не входят в поставку. Если переместили исходники, повторите установку с этим параметром.
- В редакторе плат KiCad 10 сохраните плату, обновите список внешних плагинов или заново откройте редактор. В меню **Инструменты → Внешние плагины** выберите **PCB Assist** и подтвердите путь. Откроется отдельный процесс с последней сохранённой версией. Несохранённые изменения остаются в редакторе. Результаты не импортируются обратно автоматически.

Пакет хранится в `~/.local/share/pcb-assist/<идентификатор>`, ярлык в `~/.local/share/applications/pcb-assist.desktop`, плагин в `scripting/plugins/pcb_assist_action.py` каталога настроек KiCad. Установщик печатает пути. Для отката закройте программу и восстановите соседние копии `.bak-…-install-…` у изменённых файлов. Для новых файлов без предыдущей версии используйте корзину. Не удаляйте сборку, на которую ссылается восстановленный ярлык или команда запуска.

Каждый расчёт, включая соревнование и продолжение с паузы, работает в закрытой папке `~/tmp/pcb-assist-*`. После завершения, остановки или ошибки программа один раз переносит копии всех вариантов, отчёты и журналы в выбранную папку. При паузе сохраняется полное состояние с проверкой контрольных сумм. Дождитесь появления результата в истории перед перезагрузкой. Если копирование не удалось, в журнале останется путь к рабочей копии. После успешного сохранения рабочая копия перемещается в корзину через `gio trash`. Если домашняя папка доступна только для чтения, используется `/tmp`.

Запуск из корневой папки репозитория

```bash
python3 -B gui.py
python3 -B gui.py "/путь к проекту/board.kicad_pcb"
```

Проверено с Linux, PyQt6 6.10, KiCad 10, Python с pcbnew, kicad-cli и g++ с C++17. Нужна версия PyQt6 с QProcess.UnixProcessFlag.CreateNewSession. Выбор RU/EN вверху сохраняется в настройках Qt. Системные диалоги, исходные сообщения инструментов, имена цепей и существующие HTML-отчёты сохраняют собственный язык.

## Мастер разводки / Routing wizard

### Как попробовать

Запустите `python3 -B gui.py examples/contours/divider.kicad_pcb`. После загрузки нажмите **Мастер**. Для своего проекта сначала нажмите **Открыть плату**. Оставьте рядом с платой файлы проекта, схему и [правила](REFERENCE.md#wizard). Дождитесь исходного DRC. Число обрывов перед трассировкой обычно больше нуля.

Выберите сценарий. **Я новичок** показывает подсказки без изменения ответов. **Не знаю** восстанавливает рекомендуемую задачу и фиксацию, выбирает один запуск и правила проекта. Проверьте, что в списке фиксации остались нужные разъёмы.

1. **Задача.** Если компоненты вынесены за габариты, мастер предложит расстановку по профилю. Убедитесь, что для них есть правила. Компоненты внутри контура сохраняют положение. При переразводке копии движок снимает незакреплённые дорожки и переходные. Завершение частичной разводки с сохранением существующей меди доступно для поддерживаемой закреплённой меди Grid 4.
2. **Фиксация.** Введите обозначения через запятую. Проверьте карту с видом сверху. Золотистым выделены выбранные и защищённые детали, голубым — детали с контактными окнами. Наведите указатель на деталь, чтобы узнать обозначение и сторону. В «Механике» задайте зоны для кабелей. Защита KiCad, профиля и ранее установленные блокировки сохраняются.
3. **Производство.** Оставьте правила проекта или выберите технологию подходящей слойности для дополнительного DFM результата. Сверьте ширины и зазоры в «Настройках». Выбор завода сам по себе не меняет правила трассировки.
4. **Цель.** «Быстро» запускает обычный поиск с последовательными повторами при исчерпании проходов. «Баланс» и «Меньше переходных» сравнивают два seed на одной расстановке. Для выбора победителя нужна схема.

Нажмите **Запустить на копии**. Наблюдайте за трассировкой в главном окне. **Остановить** завершает весь запуск. В итоге сравните обрывы, DRC, схему, длину, переходные и изгибы. Выберите замечание и нажмите **К замечанию**. Если ни один вариант не прошёл, изучите **Варианты**. Проверьте инженерные ограничения даже при нуле обрывов. Производство и экспорт для пайки запускаются отдельно.

### Try the wizard

Run `python3 -B gui.py examples/contours/divider.kicad_pcb`. After loading, click **Wizard**. For your own project, use **Open board** first. Keep the project, schematic and [rule files](REFERENCE.md#wizard) alongside the PCB. Wait for baseline DRC. Unrouted inputs normally have opens.

Choose a preset. **Beginner mode** toggles hints without changing answers. **Not sure** restores the suggested task and locks, a single run and project rules. Review the connector list afterwards.

1. **Task.** Parts parked outside the board bounds need placement rules. Parts inside the outline stay in place. Rerouting removes unlocked tracks and vias from the copy. Finishing a partial layout while preserving existing copper requires supported locked Grid 4 copper.
2. **Fix in place.** Enter comma-separated references. Review both sides from above. Gold marks selected or protected parts, blue marks parts with contact windows. Hover for reference and side. Use Mechanics for cable clearances. KiCad, profile and existing manual locks are retained.
3. **Check DFM.** Use project settings or select a process matching the layer count for a final manufacturing check. Review widths and clearances in Settings. Selecting a process leaves the routing rules intact.
4. **Goal.** Fast uses the ordinary search with sequential retries on pass exhaustion. Balanced and Fewest vias compare two seeds on one placement. A schematic is required to select a winner.

Click **Run on copy**. Follow progress in the main window. **Stop** cancels the entire job. Compare opens, DRC, schematic parity, length, vias and bends. Select a finding and click **Locate**. If no candidate qualifies, inspect **Candidates**. Review engineering limitations even with zero opens. Fabrication and assembly export remain separate actions.

### Узлы и привязки / Blocks and placement links

1. Откройте **Мастер**, дождитесь сверки со схемой и нажмите **Узлы**. Найдите деталь по обозначению, роли или цепи. Жёлтым отмечена выбранная деталь, бирюзовым — её узел. Справа показаны выводы, цепи и основание для группировки.
2. Проверьте роль и узел. Имя узла можно ввести вручную. Низкая уверенность означает, что связь стоит проверить по схеме. Общая шина питания сама по себе не определяет владельца конденсатора.
3. Для расстановки выберите **Можно привязать**. В поле **Привязка** выберите конкретную пару выводов, например `1 → AC1.2` у C4. Исходно стоит **Без новой пары**. Проверьте общий радиус поиска (по умолчанию 4 мм) и нажмите **Применить**. Для снятия новой связи снова выберите **Без новой пары**. **Отмена** отбросит изменения в открытом диалоге.
4. Запустите расчёт. В папке запуска появится [blocks.json](REFERENCE.md#blocks). Исправления роли и названия узла меняют описание. На расстановку влияют только подтверждённые пары и существующие правила. Исходные файлы остаются прежними.

Без схемы просмотр узлов недоступен. Новые пары доступны при совпадении схемы с платой в режиме расстановки для свободных двухконтактных SMD за контуром. Если список пуст, проверьте фиксацию, существующие правила и наличие установленной детали с подходящим выводом.

1. Open **Wizard**, wait for the schematic check and select **Blocks**. Search by reference, role or net. Gold marks the selection and teal marks its block. Review the pins, nets and grouping evidence on the right.
2. Edit the role or enter a block name. Verify low-confidence hints against the schematic. Sharing a power rail alone cannot identify which device a capacitor belongs to.
3. For placement, filter by **Available links**. Choose a **Binding** such as `1 → AC1.2` for C4. The default is **No new link**. Check the shared radius (4 mm by default) and click **Apply**. Select **No new link** again to undo a new binding. **Cancel** discards edits made in this dialog.
4. Start the run and inspect [blocks.json](REFERENCE.md#blocks) in its folder. Role and block edits are descriptive. Only confirmed pairs and existing rules affect placement. Source files stay unchanged.

Blocks require a schematic. New links require placement mode, matching schematic and board, and a loose two-pad SMD outside the outline. If the list is empty, check locks, existing rules and whether a preplaced anchor has an eligible pin.

### Карта и автосетка / Map and auto grid

1. В **Мастере** нажмите **Карта…**. Красный показывает участки с расчётной нагрузкой от 100 %. Щёлкните по участку или выберите строку справа. Белая рамка выделит ячейку. Справа появятся координаты центра, цепи с наибольшим вкладом и соседние детали.
2. Переключитесь на **Плотность · верх** или **Плотность · низ**. Обе стороны показаны сверху. 100 % означает, что всю доступную площадь этой ячейки занимают габариты деталей. На карте каналов 100 % означает, что оценка потребности в трассировке достигла расчётной ёмкости участка. Дорожки ещё могут обойти его. Карта отражает текущую расстановку, детали за контуром перечислены отдельно.
3. **Автосетка** включена по умолчанию в мастере. После расстановки помощник проверит смещения сетки. Лучшее применится автоматически только при улучшении оценки и только для текущего запуска. Снимите флажок для точного повторения исходной сетки. При закреплённых точках подключения к переходным отверстиям сохраняется исходная сетка.
4. Сравните [оценки смещения](REFERENCE.md#grid-phase) в `forecast-1/tuning.json` и проверьте итоговые DRC, обрывы и число переходных. Улучшение локальной оценки не гарантирует более короткие дорожки или успешную трассировку.

1. In **Wizard**, open **Map…**. Red marks estimated demand of 100% or more. Click a cell or select a row. The white frame shows the selection. The panel lists cell centers, leading nets and nearby parts.
2. Switch to **Density · top** or **Density · bottom**. Both sides are viewed from above. On density maps, 100% means footprint boxes cover the available cell area. On the demand map it means estimated routing demand reaches local capacity. Detours may still work. The preview uses current positions and lists parked parts separately.
3. **Auto grid** defaults to on in Wizard. After placement, a better grid phase is applied automatically to this run only. Clear the checkbox to reproduce the original grid. Fixed via connection points preserve the original grid.
4. Compare [phase scores](REFERENCE.md#grid-phase) in `forecast-1/tuning.json` and check final DRC, opens and vias. A better local score does not guarantee shorter traces or successful routing.

### Кварцы и DC/DC / Crystals and DC/DC

1. Откройте плату с одноимённой схемой и нажмите **Кварцы и DC/DC…** слева. Для этой проверки нужны сохранённые координаты деталей. Завершите ручное редактирование перед запуском. Помощник анализирует временную копию.
2. Выберите строку. Справа появятся выводы и путь между ними. Оранжевый — верх, голубой — низ, зелёный — внутренний слой, жёлтые кольца — переходы. «Прямая» показывает расстояние между центрами площадок, «Медь» — оценку длины пути по дорожкам в мм. Знак вопроса означает, что путь по дорожкам определить не удалось. Например, возврат может идти через полигон. Обрывы проверьте в DRC.
3. Откройте **HTML-отчёт**. Щелчок по строке выделит ветвь узла, повторный щелчок вернёт общий вид. Рядом находится [circuits.json](REFERENCE.md#circuits). Отчёт сохраняется в отдельной папке `circuits-…` в каталоге результатов.
4. После успешного запуска **Мастера** с доступной схемой проверка выполняется автоматически на выходной плате во всех профилях. В окне результата нажмите **Кварцы и DC/DC**. Оба файла находятся в подкаталоге `circuits/`. При повторной трассировке сравнивайте отчёты с учётом различий меди.

Жёлтые строки — повод просмотреть геометрию. Программа считает помеченные ветви, участки соседства и недостающие данные отдельно от нарушений KiCad. Несколько конденсаторов между VIN и GND показаны как кандидаты. Проверьте по схеме, какие из них относятся к конкретному преобразователю.

1. Open a board with a same-stem schematic and choose **Crystals and DC/DC…** on the left. Finish pending placement edits first. The tool inspects a temporary copy of the saved board.
2. Select a row to see the terminals and route. Orange means front, blue back, green inner copper and yellow rings vias. **Direct** measures pad centers. **Copper** estimates routed length in mm. A question mark means the trace path could not be established. A pour may carry the return. Check DRC for opens.
3. Open **HTML report**. Click a row to isolate a branch, then click again to restore the view. The [circuits.json](REFERENCE.md#circuits) file sits next to the report in a separate `circuits-…` directory under the output folder.
4. After a successful **Wizard** run with a schematic, all presets automatically check the output board. Click **Crystals and DC/DC** in the result window. Both files are under `circuits/`. Rerouting can change the measured paths.

Yellow rows call for geometric review. Flagged paths, proximity hits and incomplete data are counted separately from KiCad violations. Multiple capacitors across VIN and GND are candidates. Confirm which ones belong to the converter.

### Отчёт о сбое / Crash report

После загрузки платы подсвечивается **Мастер**. Если во время открытия платы, расчёта или проверки мастера произошёл технический сбой, нажмите **Отчёт о сбое…**. Кнопка появится в правой панели или в окне мастера. Обычные замечания DRC и остановка по кнопке не считаются сбоями.

- **Открыть полный локальный отчёт** показывает причину, этап, настройки, последние сообщения и список доступных промежуточных файлов. Эти файлы могут быть незавершёнными. Путь к отчёту есть в журнале.
- **Копировать сводку** копирует только текст предпросмотра.
- **Открыть черновик GitHub Issue** передаёт показанный заголовок и текст в форму GitHub через адрес браузера. Проверьте и дополните описание перед публикацией. Программа ничего не публикует автоматически. Локальные файлы отчёта могут содержать имена цепей и пути проекта. Не прикладывайте их без проверки.

Для исходной версии iCESIO V2 с площадками MODE и PRGM помощник узнаёт файл по контрольной сумме в любой папке. Собственный файл `grid2.json` рядом с платой имеет приоритет. Когда KiCad показывает расхождения со схемой, мастер оставляет автообход выключенным и показывает результат трассировки с замечаниями.

**Wizard** is highlighted after a board loads. If board loading, processing or Wizard checks fail, choose **Crash report…** in the right panel or Wizard. Ordinary DRC findings and manual stops do not trigger crash reports.

- **Open full local report** shows the failure, phase, settings, recent log and available intermediate files. These may be incomplete. The log shows the report location.
- **Copy summary** copies only the preview.
- **Open GitHub issue draft** passes the displayed title and body to GitHub in the browser URL. Review and add context before submitting. There is no automatic publication. Inspect local reports before sharing them since they can contain project paths and net names.

PCB Assist recognizes the original iCESIO V2 with MODE and PRGM by file digest in any folder. A project-side `grid2.json` takes priority. If the schematic check finds differences, Wizard skips automatic detours and displays the routing result with findings.

## Оформление, обновления и постеры

В верхней панели нажмите **⚙**. Светлая тема включается сразу. Снимите флажок, чтобы вернуться к тёмной. Выбор сохраняется для следующих запусков.

**Проверять GitHub раз в сутки** включено по умолчанию. Снимите флажок для отключения. Пока приложение открыто, оно запрашивает публичную историю ветки main не чаще раза в сутки. **Проверить сейчас** работает и вручную. Файлы, пути, названия плат и локальная версия на GitHub не передаются. Программа сравнивает базовый коммит с последними 100 коммитами main на компьютере. Локальные правки в сравнении не участвуют. Если совпадения нет, версия остаётся неопределённой. При появлении обновления рядом с шестерёнкой видна стрелка ↑. Установка остаётся ручной.

Откройте плату или выберите **До** либо **После** у результата. Нажмите **Постер…**, задайте заголовок, слой, фон, размер изображения (1200–6000 пикселей по длинной стороне) и формат листа A4 или A3. Выберите один или несколько форматов и нажмите **Экспортировать**. В папке результатов (по умолчанию `~/tmp/pcb-assist-runs`) откроется новый каталог `artwork-…` с файлами `board.png`, `board.svg` и/или `poster.pdf`.

Экспортируется вся плата независимо от масштаба. Нижняя сторона зеркальная. Иллюстрации показывают дорожки, площадки, отверстия и вырезы без заливок зон, шелкографии и служебных отметок. Для заказа платы используйте **Производство**.

## 3D-просмотр сборки и разреза

1. Откройте плату и нажмите **3D** рядом с **Постер…**. После расчёта выберите **До** для исходного файла или **После** для сохранённого результата. До первого расчёта открывается исходник. Несохранённые правки и кадры живой трассировки в этот вид не входят.
2. Вращайте сборку левой кнопкой мыши, сдвигайте правой и меняйте масштаб колесом. Кнопка **Вращать** запускает и останавливает анимацию. **Верх**, **Низ** и **Сброс** возвращают стандартные ракурсы. Закрытие окна отменяет загрузку.
3. Модели KiCad и условные корпуса можно выключать отдельно. В списке **Показать все** выберите одну деталь, чтобы скрыть её. Например, на Pro модель J1 перекрывает U1. В списке справа указаны позиции без загруженной геометрии. Оранжевые объёмы показывают примерные габариты по посадочному месту. Самые крупные из них показаны рамкой. Наличие объёма не подтверждает высоту детали или её установку.
4. Переключитесь на **Разрез стека** и выберите переход по номеру, цепи и координатам в мм. Доступен и разрез без отверстия. Зелёный цвет обозначает маску, синий — диэлектрик, медный — проводящие слои, золотой — стенку и площадки перехода. Разрез можно вращать и увеличивать.

![Pro с временно скрытым J1](screenshots/3d-assembly-ru.png)

**Как читать размеры.** Толщина платы указана без масок. Если описание стека отсутствует или его не удалось прочитать, появится надпись **Шаблон стека**. Для него программа берёт общую толщину и число слоёв платы и оценивает толщины материалов. В разрезе показаны диаметр сверления, размер площадки верхнего слоя перехода и диапазон слоёв. Толщина стенки условно принята за 25 мкм. Медные слои показаны сплошными, соединения с заливками, антипады и закрытие отверстий маской не моделируются. Для проверки механики нужны реальные модели и размеры.

KiCad 10 экспортирует GLB на временной копии в `/tmp`. Используются локальные 3D-модели, площадки и шелкография. Для старых ссылок WRL в библиотеке KiCad программа ищет STEP с тем же путём и именем без расширения. Число подстановок видно в окне. Если экспорт не удался, программа отмечает упрощённый вид по габаритам платы. Наведите курсор на пояснение для диагностики. Для отрисовки нужен g++ с C++17. Открытие 3D не меняет файлы платы.

## Первый запуск

1. По умолчанию открывается учебный делитель с вырезом и скруглением. Для полного примера оставьте расстановку и повороты, включите проверку выходов и трассировку, нажмите «Запустить». Варианты учебной платы сохраняются в ~/tmp/pcb-assist-runs.
2. Для своего проекта нажмите «Открыть плату» (Ctrl+O) или перетащите сохранённый файл .kicad_pcb в окно. Сохраните изменения в KiCad до открытия. Перечитайте плату после внешних правок.
3. В «Файлы и папка…» проверьте автоматически найденные документы. Их можно указать вручную или очистить поле. Для каждого запуска создаётся новый подкаталог в `~/tmp/pcb-assist-runs` или в выбранной папке. Используйте доступную для записи папку вне библиотек .pretty.
4. Выберите этапы. Если снять расстановку и трассировку, помощник проверит копию платы. Контроль KiCad выполняется автоматически. Значение seed задаёт порядок поиска движка.
5. Колесо меняет масштаб, перетаскивание сдвигает плату. Двойной щелчок возвращает общий вид. Введите обозначение детали и нажмите Enter для центрирования. Подстрока имени цепи подсвечивает её медь. Нижняя сторона показана зеркально. Список замечаний позволяет перейти к координатам объектов. Наведите курсор на строку, чтобы увидеть описание.

<a id="outline"></a>
## Настройки проекта

Откройте плату и нажмите **Настройки**. Редактор работает с платами на два и четыре слоя. В окне **Файлы и папка…** можно выбрать существующий профиль и правила сетки. Если этих файлов нет, начните с пустого проекта.

1. **Расстановка.** Задайте шаг поиска и зазор в миллиметрах. Нажмите **Добавить**, выберите компонент, площадку и цель из той же цепи. Укажите максимальное расстояние, прямоугольник размещения и разрешённые углы. Сторона определяется платой. Для уже установленного компонента проверяются расстояние и угол. Неподвижные детали, кабельные зоны и другие существующие ограничения сохраняются.
2. **Трассировка.** Оставьте автоматическое начало сетки либо введите X и Y. На двух слоях доступны ширина, зазоры, сверление, размеры переходных, число проходов, смещения выхода площадок и защита контактных окон. Смещения задаются в миллиметрах. Чтобы убрать смещение, очистите оба поля. На четырёх слоях доступны лимит переходных, префиксы старта, монтажные и уже соединённые площадки. Пустой лимит означает автоматический выбор, ноль задаёт явный предел. Лимит служит для оценки результата и не гарантирует достижение цели. Шаг сетки трассировщика 0,05 мм.
3. **Классы цепей.** Выберите категорию над списком, найдите цепь фильтром и поставьте отметку. На четырёх слоях есть питание, цифровые, чувствительные, парные и частично разведённые цепи. Частично разведённые цепи должны совпадать с закреплённой медью вне снимка critical.json. На обеих платах доступны контроль цепей для отчёта и исключение цепей из оценки групп. У Grid 2 общие ширина и зазор.
4. **Проверка выходов.** Выберите «Отключено», «Как при трассировке» или «Отдельные правила». Проверка работает при расстановке на неразведённой плате. При собственных правилах отредактируйте параметры на этой вкладке. Для Grid 4 требуется один опорный полигон GND на In1.Cu. Проверка не поддерживает частично разведённые цепи и запреты no_vias.

**Применить** использует настройки для следующих запусков открытой платы. Точка на кнопке напоминает о настройках сеанса. **Сбросить изменения** возвращает значения на момент открытия диалога. **Сохранить как…** записывает профиль и сетку в новую папку. Чтобы использовать их сразу, нажмите также **Применить**. После открытия другой платы загрузите оба файла через **Файлы и папка…**. Редактор сохраняет остальные поля профиля и не создаёт снимки критической меди. Стадии запуска и seed выбираются в главном окне. Проверяйте результат в KiCad.

### Как протестировать редактор

1. Перезапустите приложение командой `python3 -B gui.py` из папки PCB Assist без аргументов. Дождитесь DEMO и выберите RU. Откроется делитель с закруглением и вырезом.
2. Нажмите **Настройки → Расстановка**. Дважды щёлкните C1. Убедитесь, что выбрана пара C1.1 → J1.1. Измените «До цели» с 4 на 5 мм и нажмите **Применить** в окне правила.
3. В **Трассировке** измените число проходов с 350 на 432. Для проверки защиты введите сверло 0,7 мм при диаметре переходного 0,6 мм. Нажмите **Применить**. Редактор должен остаться открытым и сообщить об ошибке. Верните сверло 0,3 мм.
4. Во вкладке **Классы цепей** выберите «Контроль в отчёте», введите VIN в фильтре. Должна остаться отмеченная цепь /VIN. Очистите фильтр и убедитесь, что /MID и /RET тоже отмечены.
5. В **Проверке выходов** выберите «Как при трассировке». Нажмите **Сохранить как…** и задайте имя новой папки. Затем **Применить**. Рядом с кнопкой «Настройки» появится точка.
6. Включите расстановку, повороты, проверку выходов и трассировку. Выключите оптимизацию. Задайте seed 7 и нажмите **Запустить**. Ожидаются 100% связности, ноль обрывов, ошибок, предупреждений DRC и расхождений со схемой при установленных библиотеках KiCad.
7. Откройте **Папка результата**. Для независимой проверки в grid2.json найдите passes = 432, в profile.json — place → C1 → max_mm = 5 и escape → passes = 432. Это предел числа проходов. Успешный поиск может закончиться раньше.
8. Откройте демонстрационную плату заново. В исходных настройках должны остаться 4 мм и 350 проходов. В **Файлы и папка…** укажите сохранённые profile.json и grid2.json. Убедитесь, что вернулись 5 мм и 432 прохода. Измените число проходов и нажмите **Сбросить изменения**. Оно должно вернуться к 432.
9. Для проверки Grid 4 откройте копию четырёхслойного проекта со схемой и правилами. Выберите «Классы цепей → Питание» и найдите GND. На уже разведённой плате оставьте проверку выходов выключенной. Отключите этапы обработки и запустите аудит. Сравните DRC с исходным отчётом.

Автотесты редактора и окна из корня проекта — `python3 -B -m pytest -q -p no:cacheprovider tests/test_settings.py tests/test_gui.py`.

## Ручная правка размещения

1. Откройте плату и нажмите **Правка**. Число в скобках показывает количество изменённых деталей. Редактор начинает с исходной платы и сохраняет черновик при переключении «До» и «После». Чтобы редактировать готовый результат, откройте его как отдельную плату.
2. Перетащите деталь левой кнопкой. Перетаскивание пустого места сдвигает вид. Если детали перекрываются, выберите верх или низ. На зеркальном виде снизу направление поворота соответствует экрану.
3. Щёлкните правой кнопкой по детали. Выберите **↶ 90°**, **↷ 90°** или **Зафиксировать**. Бирюзовая рамка отмечает ручную правку, жёлтая с замком — фиксацию. Команда **Снять фиксацию** снимает только ваш замок. **Сбросить правку** возвращает исходное положение и угол. В меню есть и сброс всех правок.
4. Нажмите **Запустить**. Чтобы получить только проверенную копию после ручной правки, отключите автоматическую расстановку, трассировку и оптимизацию. Проверьте DRC, список замечаний и итоговый проект в KiCad. Открытие другой платы очищает черновик.

На платах с дорожками или переходными доступна только фиксация. Детали с блокировкой KiCad, контуром Edge.Cuts или правилом fixed в профиле защищены. Деталь внутри контура можно переместить вручную при отсутствии других ограничений. Авторасстановка по-прежнему её пропускает.

Ручные позиции и углы фиксируются в profile.json каждого запуска, включая детали без явного замка. Только команда «Зафиксировать» добавляет замок KiCad в копии. В job.json сохраняются правки, в input/ — исходник, в edited/ — проект перед автоматическими этапами. При запуске проверяются границы, вырезы и пересечения габаритов на одной стороне. Для деталей с выступающим за край корпусом эта проверка может быть слишком строгой.

## Микрозазоры Edge.Cuts

При открытии сохранённой платы GUI проверяет геометрию на копии. Если зазор можно устранить однозначно, на плате появляются красные метки, а в разделе «Этапы» — включённый флажок **Замкнуть на копии**. Рядом указаны количество и размеры в микрометрах. Координаты каждого исправляемого стыка видны в журнале.

- Порог составляет 0,05 мм включительно (50 мкм). Погрешности округления до 2 нм пропускаются. Для исправления нужны два свободных конца, у которых нет других соседних вершин в пределах допуска. Меняется конец незаблокированного прямого отрезка длиной более 0,10 мм. Из двух подходящих отрезков выбирается более короткий. У дуги сохраняются все точки. В контуре внутри посадочного места блокировка позиции компонента сохраняется, учитывается блокировка самой линии.
- Замыкание выполняется только при запуске. Помощник проверяет весь контур с вырезами, сохраняет отдельный файл, перечитывает его через KiCad и сравнивает геометрию, позиции, площадки и медь. Если восстановить весь контур безопасно не удалось, размещение и трассировка не продолжаются. Проверьте проблемные места вручную. При отключении исправления для проблемного контура доступен аудит без расстановки и трассировки.
- В папке запуска остаются исходная копия `input/`, исправленная `corrected/` при выполненном замыкании и журнал `outline.json`. Поле `applied` показывает, применены ли изменения. В `fixes` указаны UUID линий, номер конца (0 — начало, 1 — конец), координаты в нм и расстояния в мм. Перед изготовлением проверьте стыки в KiCad. Предел 0,05 мм относится к разрыву линии, а не к допуску производителя.
- Для отдельно добавленной `icesio/original/icesio_V2.kicad_pcb` используется `examples/icesio-grid2.json`, если рядом отсутствует grid2.json. Это даёт смещения MODE и PRGM. При переносе платы в другую папку укажите настройки сетки вручную. Для повторения опыта откройте оригинал, оставьте «Замкнуть на копии», включите «Трассировка» и «Переразвести копию».

## Входы и ограничения

- Для расстановки нужен profile.json с правилами place и плата без дорожек. Запертые и уже стоящие на плате компоненты защищены. Выносите предназначенные для размещения детали за контур на копии. При отключении поворотов сохраняется исходный разрешённый угол, обмены групп отключаются.
- Проверка выходов выполняется при расстановке. Приоритет имеет поле escape в профиле. Если поля нет, используются выбранные настройки сетки. Для согласованной проверки задавайте одинаковые правила. Отклонённые позиции отмечаются в журнале. В итоговом списке они помечены ↷ и относятся к пробным координатам.
- На двух слоях работает grid2.py. Параметры берутся из grid2.json. Для платы с существующими дорожками нужно явно выбрать «Переразвести копию». С защищённой медью эта операция недоступна.
- На четырёх слоях работает grid.py. Нужна зона GND на In1.Cu. Проверьте grid.json и ограничения в справочнике. Для чистой платы partial должен быть пустым. Если есть незакреплённые дорожки или переходные, включите «Трассировка» и «Переразвести копию». Исходник сохраняется в input/. В stage/ остаётся закреплённая медь. Для полностью защищённых цепей нужен critical.json, для частично защищённых — partial в grid.json. Если зона из routing.json уже есть на указанном слое для той же цепи, GUI использует её без дублирования.
- Для проверенного файла Pro v0.6 при отсутствии локального grid.json автоматически выбирается examples/pro-v06-grid.json по SHA-256 платы. После изменения платы проверьте привязки U1 и выберите настройки вручную.
- Если файл сетки не выбран, для трассировки используются параметры из escape при наличии, иначе стандартные значения движка. На четырёх слоях без конфигурации классы цепей пусты. Правила движка могут отличаться от ограничений фабрики и KiCad. Не пропускайте аудит. Freerouting, генераторы проектов и ручное редактирование профилей остаются отдельными инструментами.

## Как читать результат

GUI показывает снимки после проходов. На быстрых платах промежуточные кадры могут проскочить между обновлениями. График показывает конфликтующие точки сетки, под ним указано число затронутых цепей. Число проходов делится на установленный предел. Это не оценка оставшегося времени. Статистика справа относится ко всей текущей плате, даже когда в центре выбран вид «До».

Во время поиска видна пробная медь. Процент после трассировки основан на числе обрывов до и после этапа. Если исходного отчёта нет, процент показывается только при нуле обрывов. Даже 100% могут сопровождаться ошибками DRC. Контуры площадок берутся из KiCad отдельно для каждого слоя. Продолговатые сверления показаны с учётом поворота. В режиме «Все слои» нижние площадки полупрозрачны. В окне показана полная форма площадки, включая выступ за кромку платы. Заливки зон не отображаются. Старые автономные HTML-отчёты сохраняют прежний рисунок. Чтобы обновить вид, откройте плату заново и запустите только проверку. Для проверки используйте KiCad.

«Остановить» прерывает группу процессов текущего задания. Копия и журнал остаются для диагностики. Файл live.paths предназначен для просмотра, он может содержать конфликты. Открывайте готовую плату через «Открыть в KiCad». HTML-отчёт сравнивает вход и выход соответствующего этапа, в самом окне «До» показывает исходную плату. Каталог запуска содержит job.json, input/, run.log и в зависимости от этапов placement/ и route/. При сбое загляните в route/passes.log.

<a id="english"></a>
## English

### Installation, demos and KiCad integration

Run `python3 -B tools/install.py` from the repository root. The installer checks for Linux, KiCad 10 with pcbnew and wx, kicad-cli, NumPy, PyCairo (`import cairo`), PyQt6 with CreateNewSession and a C++17 g++ compiler. It installs for the current user without sudo or package downloads.

- Launch **PCB Assist** from the application menu or run `~/.local/bin/pcb-assist`. Repeat the command from an updated checkout with the same options to upgrade.
- Select **Demos → Open copy**. Try placement on the simple divider or inspect the arcs and cutout on the second board. Each selection creates a separate project under `~/tmp/pcb-assist-demos`. Click **Wizard** after loading.
- With the full [local regression pack](REGRESSION.md), run `python3 -B tools/install.py --local-demos` to link six more boards by path. The package excludes private boards. Repeat that command if the sources move.
- In KiCad 10 PCB Editor save the board and refresh external plugins or reopen the editor. Choose **Tools → External Plugins → PCB Assist** and confirm the file. The last saved board opens in a separate process. Unsaved edits stay in KiCad. Results are never imported automatically.

The installer prints paths for the app under `~/.local/share/pcb-assist/<id>`, command, desktop shortcut and action plugin in the KiCad settings directory. To roll back, close the application and restore adjacent `.bak-…-install-…` copies. Move new entries with no predecessor to Trash. Keep the package referenced by the restored launcher.

Each desktop run, seed race and continuation works in a private `~/tmp/pcb-assist-*` directory. On completion, stop or error the application copies all variants, reports and logs to the chosen destination once. Pauses retain a complete checkpoint with verified hashes. Wait for the result in History before rebooting. If copying fails, the log shows the recoverable working directory. After a successful save, the working copy goes to Trash via `gio trash`. A read-only home triggers a fallback to `/tmp`.

When you open a board, the GUI checks Edge.Cuts and marks repairable gaps in red. **Close gaps on copy** is enabled by default when the entire outline can be repaired. The limit is 0.05 mm (50 µm) inclusive. Only unambiguous endpoint pairs with a movable straight segment longer than 0.10 mm qualify. Arcs and footprint positions stay fixed. Locked lines do not move. The worker reopens the corrected board in KiCad, verifies geometry and copper, and records the changes in `outline.json`. The original snapshot remains in `input/`. The verified copy is in `corrected/`. If the outline cannot be repaired or you disable the checkbox, run an audit only or fix the outline manually. Review the adjusted edges before fabrication.

Run `python3 -B gui.py` from the repository root. Use the RU/EN selector in the top right. The UI remembers your choice. Tool diagnostics, generated reports and native dialogs retain their own language.

1. Try the demo first. Enable Placement, Rotations, Pad escape check and Routing, then press Run. The demo writes to ~/tmp/pcb-assist-runs.
2. Open a saved .kicad_pcb with Ctrl+O or drop it onto the window. Use Files and folder to select the profile, grid configuration and output directory. Each run creates a new folder under `~/tmp/pcb-assist-runs` unless you select another destination. Turn off both Placement and Routing for a KiCad audit only.
3. Placement needs a profile with place rules. Locked and on-board parts stay fixed. Move parts intended for placement outside the outline on an unrouted copy. The escape check uses the profile's escape field first, then the grid file. Rejected candidates appear as ↷ entries.
4. Two-layer boards use grid2.json. Reroute copy requires unlocked copper. For four layers, enable Routing and Reroute copy to replace unlocked tracks and vias. The input/ snapshot stays intact. The stage/ copy retains locked tracks and vias. Use a GND plane on In1.Cu, critical.json for fully frozen nets and grid.json partial for partially locked nets. Existing zones matching the routing.json net and layer are reused. The verified Pro v0.6 file selects examples/pro-v06-grid.json by SHA-256 when no local grid.json exists. Recheck U1 connections after editing the board. Verify grid rules against KiCad and your fabricator.
5. Zoom with the wheel, drag to pan, double-click to fit. Search a reference and press Enter to centre it. Select a finding to locate it. Bottom view is mirrored. The conflict graph counts grid collisions per pass. Live copper is provisional. Stop terminates this run and keeps the logs.
6. Compare Before and After, open the audited copy in KiCad, or open the HTML report. Zero open connections does not imply a clean DRC. Pad outlines follow their actual copper layers. Slots retain their dimensions and rotation. Re-run an audit to refresh older HTML reports. Inspect filled zones in KiCad.

### Appearance, updates and artwork

Click **⚙** in the toolbar to switch to the light theme. Uncheck it to restore the dark theme. The choice takes effect immediately and persists across sessions.

**Check GitHub daily** is enabled by default. Uncheck it to disable automatic requests. While running, the app queries the public main branch history at most once every 24 hours. **Check now** also works manually. The app sends no board names, paths, files or local revision. It compares the base commit locally against the latest 100 commits on main. Local edits are ignored. A missing match leaves the version unknown. An ↑ next to the gear indicates an available update. Installation is manual.

Open a board or choose **Before** or **After** on a result. Click **Artwork…**, set the title, layer, background, long edge (1200–6000 pixels) and A4 or A3 page size. Select one or more formats and click **Export**. A new `artwork-…` folder opens under the results directory (default `~/tmp/pcb-assist-runs`) with the selected files `board.png`, `board.svg` and/or `poster.pdf`.

The illustration covers the full board at any zoom. The bottom view is mirrored. Traces, pads, holes and cutouts appear without zone fills, silkscreen or review markers. Use the fabrication dialog for manufacturing files.

### 3D assembly and stack section

1. Click **3D** next to **Artwork…**. Select **Before** for the source or **After** for the saved result. Until a result exists both use the source. Unsaved edits and live routing frames are excluded.
2. Left-drag to rotate, right-drag to pan and scroll to zoom. **Rotate** starts or pauses automatic rotation. **Top**, **Bottom** and **Reset** restore standard views. Closing the dialog cancels loading.
3. Toggle KiCad models and approximate bodies separately. Use the **Show all** selector to hide one part, for example J1 over U1 on Pro. The list identifies footprints without loaded geometry. Orange bodies approximate footprint bounds. Large placeholders appear as frames. They cannot confirm component height or population.
4. Choose **Stack section**. Pick a via by index, net and coordinates in mm, or select **No via**. Green represents solder mask, blue dielectric, orange copper layers and gold the barrel and pads. Rotation and zoom work here too.

![Via section on iCESIO](screenshots/3d-section-en.png)

The board thickness excludes masks. **Estimated stack** means the layer definitions were absent or unreadable. Estimates use nominal thickness and layer count. The section uses the via drill, top pad diameter and layer span. Plating is assumed to be 25 µm. Continuous copper sheets are illustrative. Plane connections, antipads and tenting are omitted. Mechanical checks require actual models and dimensions.

KiCad 10 exports GLB from a temporary copy under `/tmp` using local models, pads and silkscreen. Legacy KiCad library WRL references are matched to local STEP files with the same relative path and basename. The dialog reports the number of substitutions. A failed export produces a labeled bounding box preview. Hover over the note for details. The CPU renderer requires g++ with C++17. Opening a 3D view leaves the board unchanged.

### Project settings

Open a two- or four-layer board and click **Settings**. Start from scratch or select an existing profile and grid in **Files and folder…**.

1. **Placement.** Set search step and gap in mm. Click **Add** and select a part, a pad and a target on the same net. Set a distance limit, bounding rectangle and allowed angles. The side comes from the board. Already placed parts stay in place and their angles and distances are checked. Fixed parts and cable clearances are preserved.
2. **Routing.** Choose automatic grid origin or enter X and Y. Grid 2 exposes track width, clearances, via and drill diameters, passes, pad anchor offsets and contact window protection. Clear both offset fields to remove an override. Grid 4 exposes the via budget, start prefixes, mount pads and already connected pads. A blank budget selects automatic mode. Zero is an explicit limit. The limit evaluates the result without guaranteeing a particular count. Both engines use a 0.05 mm grid.
3. **Net classes.** Choose a category, filter the list and check nets. Grid 4 supports power, digital, sensitive, pair and partial nets. Partial nets must match locked copper outside critical.json. Both modes support report watch lists and exclusions from placement group scoring. Grid 2 uses a single track width and clearance.
4. **Pad escape.** Choose Off, Use routing rules or Custom rules. Escape checks run during placement on an unrouted board. Edit independent settings on this tab. Grid 4 needs a single GND plane on In1.Cu. Partial routes and no_vias keepouts are unsupported.

**Apply** uses the settings for subsequent runs on this board. A dot on the button indicates session settings. **Reset changes** restores values from when the dialog opened. **Save as…** writes a profile and grid to a new folder. Click **Apply** as well to use them now. Reload both files with **Files and folder…** after reopening a board. Other profile fields are preserved. The editor does not generate critical copper snapshots. Select workflow stages and seed in the main window. Review results in KiCad.

### Testing the editor

1. Start `python3 -B gui.py` without arguments and select EN. On the DEMO divider open **Settings → Placement**, double-click C1, check C1.1 → J1.1, change the distance from 4 to 5 mm and apply the rule.
2. In **Routing**, change passes from 350 to 432. Set the drill to 0.7 mm with a 0.6 mm via. Apply should reject it. Restore 0.3 mm.
3. In **Net classes → Watch in report**, filter by VIN. Check that /VIN is selected. Clear the filter to see /MID and /RET still checked.
4. In **Pad escape**, select **Use routing rules**. Save to a new folder with **Save as…**, then click **Apply**. Look for a dot on the Settings button.
5. Enable placement, rotations, pad escape and routing. Disable optimization, select seed 7 and run. With the standard KiCad libraries installed, expect full connectivity and zero DRC errors, warnings, opens and schematic discrepancies.
6. In **Output folder**, check grid2.json for passes = 432 and profile.json for place → C1 → max_mm = 5 and escape → passes = 432. Routing may finish before this pass limit.
7. Reopen the demo. Confirm its original 4 mm and 350 passes. Select the saved profile and grid under **Files and folder…**. Verify 5 mm and 432 passes. Change passes and click **Reset changes** to restore 432.
8. On a four-layer project copy, filter **Net classes → Power** by GND. For routed boards disable escape and run an audit with processing stages off. Compare with the baseline DRC report.

Automated checks from the repository root — `python3 -B -m pytest -q -p no:cacheprovider tests/test_settings.py tests/test_gui.py`.

### Manual placement edits

1. Open a board and click **Edit**. The counter shows the number of edited parts. Editing starts from the source board. Before and After preserve the draft. To edit a completed run, open its output board separately.
2. Drag a part with the left mouse button. Drag empty space to pan. If parts overlap, select the top or bottom layer. Rotation arrows follow the screen on the mirrored bottom view.
3. Right-click a part to rotate it by 90° in either direction or **Lock** it. A turquoise outline marks a change. A yellow outline with a padlock marks a lock. **Unlock** removes your own lock. **Reset edit** restores the original pose. The menu also offers **Reset all edits**.
4. Click **Run**. For an audited copy with only manual changes, disable placement, routing and optimization. Review DRC, findings and the final board in KiCad. Opening a board clears the draft.

Boards with tracks or vias allow locking only. KiCad locks, footprints containing Edge.Cuts and profile fixed rules are protected. Parts inside the outline are skipped by automatic placement but can be moved manually if otherwise eligible.

Manual positions and angles are fixed in each run's profile.json even without an explicit lock. Only **Lock** adds a KiCad lock to the copy. The run stores changes in job.json, the source in input/ and the project before automatic steps in edited/. Run checks include the outline, cutouts and same-side bounding box overlaps. This may reject parts designed to overhang an edge.

## Оптимизация меди на четырёх слоях

1. Откройте плату с проложенными дорожками. Проверьте выбор profile.json и critical.json, если проект их использует. Для платы из папки route/ ранее сохранённого запуска выберите профиль из корня запуска и critical.json из stage/ вручную, если они не подставились.
2. Включите «Оптимизация меди». Оставьте «Трассировка» выключенной для работы с готовой разводкой. Чтобы сначала получить новую разводку, включите «Трассировка», при необходимости «Переразвести копию», затем укажите seed. Для сравнения с опытом Pro v0.6 используйте 42.
3. Откройте optimized/report/index.html. «До» в этом отчёте показывает вход оптимизатора после трассировки, «После» — результат. В главном окне «До» всегда показывает исходник. Итоговая плата и drc.json лежат в optimized/report/. Остальные рабочие каталоги могут содержать отвергнутые варианты.
4. В optimized/summary.json смотрите число отрезков, переходов, длину и power_mm — суммарную длину незакреплённых дорожек класса Power по ширинам в мм. short считает незакреплённые отрезки длиной до 0,15 мм включительно. accepted указывает принятый вариант.

Помощник пробует прямые линии и обходы с поворотом 45°, проверяет возможность убрать одиночные и парные смены слоя на сигнальных цепях, затем повторяет выпрямление. Для класса Power ширина берётся из track_width соседнего .kicad_pro. После первого выпрямления помощник сдвигает повороты в пределах участка без увеличения длины. Короткое окончание можно сместить внутри площадки или незакреплённого перехода с сохранением контакта. Площадки и отверстия не двигаются. Шаг подбора ширины — 0,05 мм. В узких местах сохраняется проходящая ширина, исходные дорожки не сужаются. Зафиксированная медь остаётся на месте. Для CLI можно повторять --power-class с названиями нужных классов вместо Power.

Для длинных отрезков помощник отдельно проверяет участки от 0,25 мм по большей оси. Смежные участки одинаковой ширины объединяются, в точках ответвлений могут сохраняться стыки. Поэтому увеличение числа прямолинейных сегментов не обязательно означает дополнительные повороты. В summary.json этап bends отвечает за повороты, terminals — за окончания, width — за непрерывные отрезки, necks — за локальные расширения, precise — за итоговую проверку увеличения ширины в KiCad. Поле accepted указывает последний принятый этап.

В optimized/power.csv перечислены незакреплённые участки ниже целевой ширины, их координаты и препятствия, обнаруженные при пробном расширении. Координаты и размеры указаны в мм, разделитель — точка с запятой. Пробные расширения идут пакетами до восьми шагов, поэтому в список могут попасть соседние дорожки, которые расширялись одновременно. Пустое поле не гарантирует свободный проход. Зафиксированная медь исключена из этой статистики. Эта проверка не рассчитывает падение напряжения и нагрев.

После каждого этапа проверяются заливки, связность, DRC, расстановка и фиксация. Если есть схема, проверяется соответствие ей. Цепи с новыми нарушениями исключаются из попытки. После пяти неудачных попыток сохраняется последний прошедший проверку вариант. Проверяйте узкие места питания, возвратные пути и согласование отдельно. Оптимизатор рассчитан на прямолинейные отрезки сеточного движка и сквозные переходы.

В grid.json параметр via_limit задаёт желаемый максимум всех переходных отверстий, включая закреплённые. Для основной Pro v0.6 это 328. При отсутствии параметра повторная трассировка берёт число переходов исходной платы, если оно ненулевое. Превышение отмечается в GUI и HTML, результат сохраняется для проверки. Это отдельный критерий качества. Оптимизатор не добавляет переходных отверстий.

Пример для готового запуска из каталога pcb_assist

```bash
python3 -B src/optimize.py "$RUN/route/p13live-pro.kicad_pcb" "$RUN/optimized-cli" \
  --profile "$RUN/profile.json" --frozen "$RUN/stage/critical.json"
```

## Four-layer copper optimization

Enable **Optimize copper** alone on a routed board, or together with **Routing** to refine a new route. Check profile.json and critical.json in the file selector. For a previous route/ output, select the run profile and stage/critical.json if needed. Review optimized/report/index.html for the immediate before/after comparison and optimized/report/ for the final board and DRC. Other folders may contain rejected trials.

The optimizer shortens straight and 45° paths, removes eligible signal layer changes, and widens unlocked Power tracks towards the KiCad class width in 0.05 mm steps where clearances permit. Inspect remaining necks in optimized/summary.json. Each stage refills zones and checks DRC, connectivity, locked copper, footprints and schematic parity when available. The optional grid.json via_limit counts locked vias too. Exceeding it flags the result for review. The optimizer never increases the via count.


The bends and terminals stages adjust corners and shorten exits inside pads or unlocked vias without moving them. Longer power tracks can use different widths along a straight line. The precise stage probes extra 0.05 mm increments in KiCad, up to eight passes. Read the final accepted stage in summary.json. The semicolon-separated power.csv lists unlocked below-target segments, coordinates in mm and obstacles seen in batch trials. These include possible interactions between simultaneous expansions. Check current capacity separately.

## Соревнование seed и параллельная трассировка

1. Откройте плату со схемой и дождитесь предпросмотра. Нажмите **Соревнование…** под полем seed. Для первого опыта на демонстрационном делителе задайте `7, 42, 61`, два процесса и «Баланс». Повторяющиеся номера учитываются один раз. Принимаются от 2 до 64 разных целых чисел в диапазоне 0…2147483647.
2. Подтвердите режим кнопкой **Соревнование**. Проверьте этапы и нажмите **Запустить**. Для уже разведённой платы выберите «Переразвести копию» при необходимости. Для делителя оставьте расстановку и повороты. Если включить оптимизацию меди, каждый пригодный для неё вариант оптимизируется отдельно до сравнения.
3. Откройте **Таблица seed**. Здесь видны очередь, проходы, конфликты и проверки. На плате отображается пробная медь одного из активных seed. Закрытие таблицы не прерывает расчёт. Двойной щелчок открывает папку начавшейся попытки. **Остановить** прерывает всю группу процессов.
4. Дождитесь окончания всех попыток. Звезда отмечает победителя. Его плату и HTML-отчёт можно открыть кнопками справа. При отсутствии подходящих вариантов откройте таблицу и проверьте причины. Чтобы вернуться к обычному запуску, нажмите **Соревнование → Один seed**.

Расстановка и подготовка меди выполняются один раз. Каждый seed получает свою копию и запускается ровно один раз, без подстановки других чисел. В режиме «Авто» одновременно работают до четырёх процессов. Явный выбор одного процесса позволяет провести последовательное сравнение. Число параллельных попыток ограничено доступными процессорами, оценкой свободной памяти и числом вариантов. Оценка учитывает поле платы и запас под поиск. Она не гарантирует, что память не займут другие программы. Предусмотрите место для всех копий и промежуточных плат.

**Допуск.** Нужны завершённая проверка KiCad, схема, ноль расхождений, обрывов, ошибок DRC и нарушений профиля, сохранность компонентов, закреплённой меди и соблюдение заданного лимита переходных. Даже исходные ошибки DRC исключают вариант из конкурса. Предупреждения выводятся отдельно. Для платы без схемы можно сравнить числа и открыть отчёты, но победитель не назначается.

**Баланс.** Для прошедших отбор вариантов считаются средние длина, число переходных и число изгибов. Каждое значение делится на среднее своей метрики. Если все значения нулевые, её вклад равен нулю. Выигрывает минимальное среднее трёх отношений. В других режимах сначала сравнивается выбранная метрика, затем баланс, число предупреждений и исходный порядок seed. Изгибом считается стык двух неколлинеарных сегментов одной цепи на одном слое. Ответвления с тремя и более концами сегментов не учитываются.

В папке запуска лежат `race.json` со сводкой, `trials/<seed>/run.log` и отчёты каждого варианта в `route/report/` или `optimized/report/` внутри соответствующей попытки. При победе появляется `route-seed.json`. При остановке смотрите `stopped.json`. Не принимайте незавершённую попытку за итоговую плату.

## Повторный поиск и ход оптимизации

На двух и четырёх слоях помощник начинает с seed, выбранного в окне. После последнего прохода с конфликтами он автоматически пробует ещё до двух разных значений. На четырёх слоях берутся первые два отличающихся от начального из 42, 7, 62. На двух — из 7, 42, 61. При остановке, ошибках сборки, геометрии, недоступном выводе и замечаниях аудита повторов нет. График сбрасывается при смене seed. Папки failed-N-seed-S сохраняют журналы и последний пробный кадр. Итог остаётся в route/, использованный seed — в route-seed.json. Этот файл фиксирует завершение трассировки даже при замечаниях аудита.

При успешном завершении без ошибок, обрывов, нарушений профиля, расхождений со схемой и превышения via_limit GUI запоминает seed в локальных настройках по полному пути платы. Предупреждение о библиотечном посадочном месте этому не мешает. При следующем открытии можно вручную изменить значение. Перенесённая копия получает собственную настройку.

Для оптимизации показываются номер и название текущего этапа из 11. Полоса отражает завершённые этапы. Время этапов различается. На плате отображается последняя принятая геометрия. На этапе smooth помощник ищет пары противоположных поворотов на расстоянии до 0,8 мм, включая дорожки без коротких отрезков. В summary.json поле teeth считает такие пары на незакреплённых участках между ответвлениями, переходами и изменениями ширины. Сравнивайте terminals и smooth до расширения питания. Это геометрическая оценка, в неё могут попадать необходимые обходы.

## Parallel seed race

1. Open a board with its schematic. Click **Seed race…** below the seed field. On the demo divider try `7, 42, 61`, two workers and **Balanced**. Enter 2–64 distinct integers from 0 to 2147483647. Duplicates are removed.
2. Choose **Enable race**, check workflow stages and click **Run**. Select **Reroute copy** for existing copper when needed. On the demo enable placement and rotations. If copper optimization is enabled, each eligible trial is optimized before ranking.
3. Click **Seed results** to watch the queue, passes, conflicts and audits. The canvas shows one active seed at a time. Closing the table leaves the race running. Double-click a started trial to open its folder. **Stop** terminates the process group.
4. A star marks the winner once all attempts finish. Open its board and report from the main window. If no trial qualifies, inspect the reasons in the table. **Seed race → Single seed** restores normal routing.

Preparation and placement run once. Each seed gets an independent copy and exactly one attempt without fallback seeds. Auto starts up to four concurrent workers. Choose one for serial comparison. Worker count is capped by CPU availability, estimated available memory and the number of trials. Leave disk space for all intermediate boards. Other programs may consume memory after the estimate.

**Eligibility.** A completed KiCad audit, schematic, zero parity errors, opens, DRC errors and profile findings are required. Component positions, locked copper and any via budget must be preserved. Pre-existing DRC errors also disqualify a trial. Warnings are reported separately. Missing schematics allow inspection but prevent a winner.

**Balanced** divides each eligible result’s length, via count and bend count by the corresponding mean across eligible trials. An all-zero metric contributes zero. Lowest mean of the three ratios wins. Other goals minimize the selected metric first, then balanced score, warning count and original seed order. A bend joins two non-collinear segments of one net on one layer. Junctions with three or more segment ends are excluded.

The run folder contains `race.json`, per-seed logs in `trials/<seed>/run.log` and individual reports under each trial’s `route/report/` or `optimized/report/`. A winner creates `route-seed.json`. After cancellation see `stopped.json`. Partial outputs are diagnostic only.

## Automatic seed retries and progress

Both routers try up to three distinct seeds only after reaching the pass limit with unresolved conflicts. The first seed comes from the window. Fallback pools are 42, 7, 62 for four layers and 7, 42, 61 for two. Prior attempts stay in failed-N-seed-S folders. route-seed.json records the completed routing attempt. The GUI remembers the last successful seed for each absolute board path after final checks, including the via budget. You can override it before starting. Failed or cancelled runs do not replace the saved value.

During optimization the window displays the current stage out of 11 and the last accepted copper. The progress bar counts completed stages. Compare terminals and smooth in summary.json. The teeth metric counts consecutive opposite turns up to 0.8 mm apart within unlocked chains. Some turns are required to avoid obstacles.

## Оптимизация меди на двух слоях

- Чтобы сгладить готовую разводку, откройте файл из route/ и включите только «Оптимизация меди». Для новой трассировки включите также «Трассировка». На уже разведённой плате для замены дорожек нужна галочка «Переразвести копию».
- Семь этапов включают входной DRC, выпрямление, сокращение числа переходных отверстий, перенос поворотов, упрощение выходов с площадок, устранение зубцов и итоговый DRC. Ширины дорожек и позиции оставшихся переходов сохраняются. Параметры зазоров берутся из grid2.json и правил платы. Отчёт с переключателем «До / После» находится в optimized/report/index.html.
- При обрывах или нарушениях профиля оптимизация не запускается. Исходные замечания DRC и расхождения со схемой видны в отчёте. Новые нарушения отклоняются. Для полигонов маски посадочных мест с solder_mask_bridge KiCad может менять пары объектов между проверками. Помощник защищает медь в прямоугольнике полигона с запасом 0,35 мм, сверяет геометрию заливки внутри прямоугольника и общее число таких замечаний. У остальных замечаний сверяются конкретные объекты и позиции.
- 100% показывает связность. Статус «Есть замечания» требует проверки до производства. На iCESIO отдельно проверьте F.Mask у U$1 и соответствие схемы. Для запуска через командную строку передайте src/optimize.py параметр --grid2 с путём к grid2.json, а также --profile и --frozen. Промежуточные варианты могут содержать нарушения. Используйте только проверенный результат из optimized/report/.

## Two-layer copper optimization

Select **Optimize copper** alone to smooth an already routed board, or combine it with **Routing** and optionally **Reroute copy**. Seven stages include via reduction. Track widths and remaining via positions are preserved. Review optimized/report/index.html and the DRC results. Open connections and profile violations block optimization. Existing findings remain visible. New violations cause rollback. For footprint mask polygons with unstable DRC pair selection, the optimizer protects nearby copper and checks local fill geometry and the grouped violation count. A 100% connectivity score does not certify a clean DRC.

<a id="contact-windows"></a>
## Контактные окна и автообход · Grid 2

1. Откройте двухслойную плату. В **Настройки → Трассировка → Контактные окна** выберите обозначение компонента (на iCESIO — `U$1`). Примените настройки и проверьте розовый пунктир на нужной стороне. На iCESIO должно быть два окна на F.Cu, 35 и 9 площадок. Поддерживаются [прямоугольные вырезы маски внутри посадочного места](DETOUR.md). Обычные площадки без общего окна выбирать не нужно.
2. Для проверки существующей платы выключите расстановку, трассировку и оптимизацию. Нажмите **Запустить**. Проверьте в `contacts.json` посторонние дорожки, переходные и площадь заливки. Выходы контактов вдоль своих линий разрешены. При нарушении проверка останавливается, подробности остаются в JSON. Защита выбранных окон при трассировке работает независимо от автообхода.
3. Для переразводки положите рядом одноимённую схему, включите **Трассировка → Переразвести копию → Автообход**. Оптимизация включится автоматически. Для проверенной копии iCESIO используйте её собственный grid2.json, seed 7 и лимит 98. Для сравнения добавьте 42 в **Соревнование**. Лимит «Авто» берётся из профиля, затем из числа переходных исходной разводки при переразводке. Если оба недоступны или исходных переходных нет, разрешён один дополнительный переход после оптимизации.
4. После сглаживания помощник ищет локальный обход новых нарушений зазора сначала на том же слое, затем с добавлением максимум одного перехода в пределах лимита. Смотрите `detour/attempts.json` и `detour/report/`. Выбор `before/` означает, что новых нарушений не обнаружено, `try-…` — принят обход. Исходные ошибки DRC остаются видимыми и исключают победу. В соревновании файлы каждого запуска находятся в `trials/<seed>/`.

## Contact windows and auto detour · Grid 2

1. Open a two-layer PCB. Under **Settings → Routing → Contact windows** select a footprint reference (`U$1` on iCESIO). Apply and check the dashed pink outlines on the correct side. Expect two F.Cu windows with 35 and 9 pads on iCESIO. Select only [shared rectangular mask openings inside footprints](DETOUR.md).
2. To audit existing copper, turn placement, routing and optimization off and click **Run**. Check `contacts.json` for foreign tracks, vias and fill area. Each contact may exit on its own lane. Violations stop verification and remain in the JSON file. Routing protects selected windows even with auto detour off.
3. With a matching schematic alongside the PCB, enable **Routing → Reroute copy → Auto detour**. This enables optimization. For the tested iCESIO copy use its grid2.json, seed 7 and a via limit of 98. Add seed 42 under **Seed race** for comparison. Auto uses the profile limit, then the original positive via count for rerouting, otherwise the optimized count plus one.
4. After smoothing, new clearance violations trigger a local same-layer search, then a search with at most one extra via within budget. Inspect `detour/attempts.json` and `detour/report/`. A selected `before/` means no new violations, `try-…` identifies an accepted repair. Existing DRC errors remain visible and disqualify a race winner. Each race trial lives under `trials/<seed>/`.

<a id="adaptive-placement"></a>
## Пробная трассировка и корректировка расстановки · Grid 2 и Grid 4

1. Откройте демонстрационную плату `examples/contours/divider.kicad_pcb`. Выберите **Расстановка**, **Повороты** и **Пробная трассировка**. Установите seed 7. Режим изначально выключен.
2. Для проверки одной расстановки оставьте **Трассировка** выключенной. Нажмите **Запустить**. После обычной расстановки помощник одновременно пробует провести цепи с учётом их взаимных помех. Проверка выходов с площадок оценивает каждую цепь отдельно и может работать вместе с пробой на плате без дорожек.
3. На делителе проверьте поворот C1 и неподвижность J1. В журнале видны номер пробы, цепь, слой, координаты конфликта и принятые положения в формате X, Y, угол. Конфликт рядом с деталью даёт повод проверить её сдвиг. Причиной могут быть и другие дорожки.
4. Включите **Трассировка** для полной проверки. В **Соревновании** задайте `7,42`. Пробу выполняет первый seed списка. Все участники каждого раунда получают одинаковую копию. При геометрической неудаче всех участников помощник ищет улучшение и при успехе повторяет весь список. Единичный запуск сначала использует штатные запасные seed. Ошибка аудита или превышение бюджета переходных сами по себе не запускают перемещение.

**Что можно двигать.** Подготовьте профиль с разделом `place`. Оставьте нужные SMD за контуром до запуска. Сохраняются углы из профиля, сторона платы, границы области, зазоры, предельное расстояние до целевой площадки и зоны кабелей. Компоненты внутри контура, блокировки KiCad, ручные позиции и `fixed` защищены. Разъёмы и контактные окна заранее поставьте на плату и закрепите. Для Grid 4 допускается подготовленная плата только с закреплённой медью, согласованными `critical.json` и `grid.json`. На такой копии при расстановке проба обязательна, отдельная проверка выходов отключена. Нельзя включать расстановку на готовой плате с незакреплёнными дорожками.

**Как выбирается положение.** На одной и той же сетке с одинаковым seed выполняется до трёх проходов движка для каждой пробы. Проверяются до двух ближайших подходящих деталей и до шести вариантов каждой. Шаг задаёт профиль. Приоритеты — доступность маршрута, число конфликтующих цепей, число точек конфликта. Новый вариант должен строго улучшить оценку и пройти сравнение DRC без дополнительных ошибок и предупреждений. Всего допускается до трёх принятых изменений. При полной трассировке одно изменение разрешено до старта, остальные зарезервированы для повторов. Проба добавляет время и не гарантирует сокращения длины, числа переходных или полной связности.

**Файлы.** В `placement/adaptive.json` записаны пробы, история и оценки. Тройка `score` содержит признак недоступности, число конфликтующих цепей и число точек. При недоступном пути два последних значения служебные. Пробная медь не записывается в плату. В `placement-2/` и далее сохраняются повторные расстановки, в `round-1/` и далее — предыдущие неудачные попытки. При исчерпании поиска проверяйте `passes.log` и строки `@fault`. Готовность оценивайте по итоговой плате и аудиту KiCad. Для возврата к прежнему поведению отключите пробу на неразведённой плате.

## Trial routing and placement retries · Grid 2 and Grid 4

1. Open `examples/contours/divider.kicad_pcb`. Enable **Placement**, **Rotations** and **Trial routing**. Use seed 7. Trials are off by default.
2. Leave **Routing** off for a placement-only check. Click **Run**. The trial negotiates competing paths together after normal placement. The optional pad escape check tests each net independently on an unrouted board.
3. On the divider inspect C1 rotation and verify J1 stayed fixed. The log shows trial numbers, nets, layers, conflict coordinates and accepted X, Y, angle changes. Proximity indicates a candidate to test. Other traces may also cause the conflict.
4. Enable **Routing** for a full run. Try `7,42` in **Seed race**. The first seed drives the initial probe. All workers receive the same layout per round. If all trials fail geometrically, an improved layout triggers a fresh race with the entire list. Single runs use their existing fallback seeds first. Audit failures and excessive via counts alone do not trigger moves.

**Eligibility.** List loose SMD parts in `place` and leave them outside the board. Angles, side, area, gaps, pair distance limits and cable clearances still apply. Preplaced parts, KiCad locks, manual positions and `fixed` are protected. Preplace and lock connectors and contact footprints. Grid 4 also accepts staged boards with only locked copper and matching `critical.json` and `grid.json`. Placement on a locked stage requires trials and disables independent escape checks. Placement is unavailable on boards with unlocked copper.

**Selection.** Each probe uses up to three passes with the same grid and seed. The search checks up to two nearby or electrically related parts and six alternatives per part using the profile step. Strict improvements are ranked by reachability, conflicting net count and conflict points. Candidates adding DRC errors or warnings are rejected. The limit is three accepted changes. Full runs reserve two changes for retries. Trial routing costs time and cannot guarantee fewer vias, shorter routes or connectivity.

**Files.** See `placement/adaptive.json` for tests, moves and scores. The score contains a failure flag, conflicting net count and conflict points. The last two fields are placeholders on hard failures. Trial paths stay off the board. Further placements appear under `placement-2/` and later folders. Previous failed rounds appear under `round-1/` and later folders. For exhausted searches inspect `@fault` records in `passes.log`. Review the final board and KiCad audit. Disable trials on an unrouted board to restore the original workflow.

<a id="area-routing"></a>
## Переразводка в рамке / Reroute a selection

### Русский

1. Откройте разведённую плату с замкнутым контуром, одноимённой схемой и исходными настройками сетки. Сначала сохраните заливки в KiCad. Нужны полная связность и соответствие схеме.
2. Включите **В рамке**. Зажмите левую кнопку и протяните прямоугольник. Правая кнопка или **Сброс** очищает выделение. На виде снизу рамка учитывает зеркальное отображение. Выбор слоя меняет только вид. Поиск охватывает все сигнальные слои.
3. Бирюзовым показаны внутренние кандидаты, оранжевым — закреплённые объекты и медь у границы. Наведите курсор на размеры рамки для списка цепей. Это предварительный отбор. Движок дополнительно проверяет профиль, ширину, сетку, ответвления, контактные окна и критические цепи.
4. Выберите seed и нажмите **Запустить**. Это отдельный режим без расстановки, ручных правок, соревнования и общей оптимизации. Для сравнения откройте HTML-отчёт. В `area/area.json` записаны координаты в миллиметрах и решение по каждому участку.

Сегмент, касающийся рамки или пересекающий её, сохраняется целиком. Подключение возможно к его внутреннему концу. Новая медь должна помещаться внутри с учётом ширины и диаметра переходных. При сравнении сначала учитывается число переходных, затем длина и число элементов. Алгоритм пропускает варианты, меняющие заливку снаружи. После сохранения он заново проверяет сохранённые объекты, заливки, связность, схему и новые нарушения DRC. Прежние замечания остаются в отчёте. Если улучшений нет, итоговая плата не выдаётся. Попробуйте расширить рамку до соседних поворотов или проверьте начало сетки.

### English

1. Open a routed board with a closed outline, its matching schematic and the original grid settings. Refill and save zones in KiCad first. The board must be fully connected and match the schematic.
2. Enable **In selection** and drag a rectangle with the left mouse button. Right-click or choose **Clear** to reset. The selection follows the mirrored bottom view. The layer filter controls the display only. Routing considers all signal layers.
3. Turquoise marks interior candidates. Orange marks locked or boundary copper. Hover over the dimensions for the net list. The engine also checks the profile, widths, grid, branches, contact windows and critical nets.
4. Choose a seed and click **Run**. This mode runs independently of placement, manual edits, seed races and global optimization. Compare results in the HTML report. See `area/area.json` for the rectangle in millimetres and each routing decision.

Segments touching or crossing the boundary stay whole. Their interior endpoints can serve as connections. Track widths and via diameters must fit strictly inside. The engine prioritizes via count, then length and item count. It skips changes that affect exterior fills. After saving, it checks retained objects, fills, connectivity, schematic parity and new DRC violations. Existing issues remain visible. If no safe improvement is found, no final board is offered. Try including nearby bends or checking the grid origin.

<a id="solder-export"></a>
## Помощник по пайке / Soldering assistant

### Русский

1. Откройте плату. Справа нажмите **Помощник по пайке**. После успешного расчёта по умолчанию выбран **Результат**. Можно выбрать **Исходная плата**. Экспорт берёт сохранённый файл с диска, без несохранённых перемещений в GUI. Перед сборкой проверьте замечания DRC и схему.
2. Проверьте поле **Инструкция по сборке**. PCB Assist ищет `<плата>.solder.json` рядом с выбранной платой, затем рядом с исходником. Можно выбрать другой JSON или очистить поле для автоматического порядка по номиналам. Проверьте соответствие обозначений и DNP выбранной ревизии.
3. Нажмите **Использовать встроенный помощник** или оставьте выбранную ранее доверенную папку. [Страница и экспортёр](../soldering/README.md) входят в поставку. Выбирайте внешние папки только из доверенных источников, поскольку экспортёр выполняет Python-код.
4. Нажмите **Экспортировать**. Сверьте перечисленные позиции с документацией деталей и схемой. Нажмите **Открыть в браузере** или **Папка**.

По умолчанию в папке вывода создаётся новая папка `solder-<дата-время>`. В ней лежат копия платы, инструкция, конфиг `.solder.js` и автономная страница `.solder.html`. Для телефона достаточно страницы. Общий список остаётся прежним. В одном браузере с доступным локальным хранилищем повторный экспорт того же файла с теми же настройками использует прежние отметки. Смена пути, содержимого платы или инструкции создаёт отдельный идентификатор.

**Добавить копию в общий каталог** создаёт отдельную сборку с новым прогрессом в `solder-exports/` рядом с `solder.html`. Рядом с существующим `solder-projects.js` сохраняется резервная копия. Кнопка открытия ведёт к новой записи в общем помощнике. Для встроенного помощника каталог находится в `solder-catalog/` в папке вывода. Внешний помощник использует свою папку. Общий сброс отметок в каталоге не затрагивает автономные экспорты PCB Assist. Для отката последнего добавления можно восстановить резервную копию списка, если после него список не менялся.

### English

1. Open a board and click **Soldering assistant** on the right. A successful run preselects **Result**. Choose **Source board** to export the original instead. Export uses the saved file on disk and excludes pending desktop edits. Review DRC findings and the schematic before assembly.
2. Check **Assembly instructions**. PCB Assist looks for `<board>.solder.json` next to the selected board, then next to the source. Choose a different JSON or clear the field for automatic ordering by value. Verify references and DNP settings for this revision.
3. Choose **Use bundled assistant** or keep a previously selected trusted folder. The [page and exporter](../soldering/README.md) are included. Only choose external folders you trust because the exporter runs Python code.
4. Click **Export**. Verify any flagged parts against their datasheets and the schematic. Choose **Open in browser** or **Folder**. The assembly page uses the installed helper's language.

Each local export creates a fresh `solder-<timestamp>` directory under the output folder with a board copy, instructions, a `.solder.js` configuration and a standalone `.solder.html` page. Only the HTML file is needed on a phone. The common list stays unchanged. In the same browser with local storage available, repeating an export reuses progress for the same board path, contents and instructions. Changing any of these produces a different ID.

**Add a copy to the shared catalog** creates a fresh assembly with its own progress in `solder-exports/` beside `solder.html`. PCB Assist backs up an existing `solder-projects.js` before replacing it. The browser button opens the catalog entry. The bundled assistant keeps its catalog in `solder-catalog/` under the output folder. External helpers use their own directory. Resetting catalog progress leaves standalone PCB Assist exports intact. To undo the last addition, restore the list backup if the list has not changed since then.

<a id="mechanics"></a>
## Механика / Mechanics

### Русский

1. Откройте плату и нажмите **Механика…**. Выберите верх, зеркальный низ или обе стороны. Протяните оранжевый прямоугольник левой кнопкой. Колесо меняет масштаб, средняя кнопка сдвигает вид. Двойной щелчок по строке приближает зону. Для удаления выберите строку и нажмите **Снять выбранное ограничение**. Фиолетовые ограничения исходного профиля остаются в силе.
2. Выберите разъём правой кнопкой или по обозначению. **Выход сейчас** задаётся в виде сверху, даже если низ показан зеркально. Для горизонтальных JST SH SM на верхней стороне предлагается направление по имени корпуса. Сверьте его с чертежом.
3. Задайте ширину ответной части с запасом, расстояние наружу и заход внутрь габарита детали в мм. Коридор центрирован по ограничивающему прямоугольнику посадочного места. Красный цвет предупреждает о недоступном крае или вырезе. Бирюзовый показывает направление к краю. Полная проверка пересечений выполняется при запуске. Нажмите **Запомнить разъём** перед выбором следующего.
4. Для свободного SMD за контуром включите **Подобрать край и поворот**, нажмите **ОК**, затем включите **Расстановка** и **Повороты**. Без поворотов поиск сохраняет угол. На разведённой плате или для установленной, закреплённой либо сквозной детали доступна проверка текущего положения. Для проверки снимите флажки расстановки, трассировки и оптимизации и запустите расчёт.
5. Откройте замечания и HTML-отчёт. Проверьте DRC, в том числе шелкографию, и физическую посадку по чертежу. Скопированный профиль запуска сохраняет ограничения в разделе `access`. Для повторения выберите этот профиль через «Файлы и папка…».

Зоны запрещают размещение компонентов. Ограничения меди задаются отдельно. Анализ плоский, высота, защёлки, радиус изгиба и корпус прибора автоматически не учитываются. Для смещённого штекера задайте дополнительную зону. Входной проект остаётся прежним.

### English

1. Open **Mechanics…**, select top, mirrored bottom or both sides, and drag an orange placement keepout. Scroll to zoom and middle-drag to pan. Double-click a list entry to zoom to a zone. Select a row and click **Remove selected constraint** to remove it. Purple source profile constraints remain active.
2. Right-click a connector or pick its reference. Specify **Current exit** in top view even on a mirrored display. Check the suggested direction for top-side horizontal JST SH SM footprints against the drawing.
3. Enter the plug width including clearance, outward depth and inward overlap in millimetres. The corridor is centered on the footprint bounding box. Red flags an inaccessible edge or cutout. Teal indicates the exit direction. Run the job for full collision checks. Click **Set connector** before choosing the next one.
4. For a loose SMD outside the outline, enable **Find edge and rotation**, click **OK** and enable placement and rotations. Disabling rotations keeps the current angle. Routed boards, installed parts, locks and drilled connectors support position checks only. For an audit, turn off placement, routing and optimization, then run.
5. Inspect findings, the HTML report, DRC including silkscreen, and the physical fit against the drawing. The run profile stores these constraints under `access`. Select that profile under **Files and folder…** to reuse them.

Keepouts here constrain component placement. Copper rules are separate. The 2D check omits height, latches, cable bend radius and the enclosure. Add a separate zone for an offset plug. The input project stays intact.

<a id="decoupling"></a>
## Развязка питания / Power decoupling

### Русский

1. Откройте плату с одноимённой схемой KiCad. Нажмите **Развязка…**. Окно анализирует сохранённый исходник. Чтение схемы через `kicad-cli` и расчёт путей выполняются на временной копии. Для отчёта по новой разводке откройте HTML после запуска.
2. Проверьте пары в таблице. **Профиль** сохраняет заданные в `place` пары. **Ближайший** и **Единственный** — предложения. Уберите лишние галочки. Если равнозначны несколько выводов, конденсатор далеко, номинал требует проверки или есть претенденты на один вывод, выберите цель вручную. У выводов с разными номиналами развязки возможны несколько конденсаторов. Изменение выбора отмечает строку.
3. Для свободного SMD за контуром задайте область поиска вокруг вывода, нажмите **ОК**, включите **Расстановка** и при необходимости **Повороты**. Приоритет имеют ограничения ранее заданных правил размещения. Детали внутри контура и защищённые детали остаются на месте. Снятие галочки в этом окне исключает пару из анализа развязки, отдельное правило `place` продолжает действовать.
4. Для проверки готовой платы отключите расстановку, трассировку и оптимизацию. Предел длины дорожек можно оставить выключенным. Нажмите **Запустить**. В HTML откройте таблицу «Развязка · питание» и щёлкните по паре. Розовая линия показывает найденный путь на выбранной стороне, жёлтые точки — смену слоя. Координаты, слои и длины сохранены в `decoupling.json`.

**Как читать длины.** «Прямая» — расстояние между центрами площадок. «Медь» — оценка пути питания по соединённым дорожкам с привязкой к центрам площадок. Звёздочка указывает на зону той же цепи. В расчёт не входят заливки, высота переходных отверстий и обратный путь по земле. Заливка может дать более короткий путь. «?» означает, что маршрут по дорожкам не найден. Состояние связности смотрите в DRC. Назначение и допустимую длину выбирайте по документации микросхемы.

### English

1. Open a board with a matching KiCad schematic and click **Decouple…**. The dialog analyzes the saved source. It runs `kicad-cli` and evaluates paths on a temporary copy. Open the HTML report after a run to inspect the new layout.
2. Review the matches. **Profile** preserves existing `place` pairs. **Nearest** and **Unique** are suggestions. Uncheck unwanted rows. Select the target manually for ties, distant parts, values requiring review or competing capacitors. Multiple values can share one supply pin. Changing a target selects its row.
3. For loose SMD capacitors outside the outline, set the search radius around the pin. Click **OK** and enable placement and optionally rotations. Existing placement constraints take precedence. Installed and protected parts stay put. Unchecking a row excludes it from decoupling analysis while leaving independent placement rules active.
4. To audit a routed board, turn off placement, routing and optimization. The track length limit is optional. Click **Run**. In the HTML report, select a row under “Развязка · питание”. Pink marks the path on the selected side and yellow dots mark layer changes. See `decoupling.json` for coordinates, layers and distances.

**Reading the measurements.** Direct distance is pad center to pad center. Track length estimates the connected supply route including offsets to pad centers. An asterisk flags a net with a zone. The estimate excludes pours, via barrel height and the ground return. Pours may shorten the actual path. A question mark means no explicit track path was found. Check DRC for connectivity. Review assignments and choose limits using the component documentation.

<a id="power-widths"></a>
## Силовые дорожки / Power tracks

### Русский

1. Откройте разведённую плату и нажмите **Питание…**. Обе команды работают отдельно от маршрутизации и соревнования. Используется открытый исходник. Чтобы обработать результат трассировки, откройте полученный файл платы и укажите его профиль и сетку. При несохранённых ручных правках кнопка недоступна.
2. Отметьте цепи, проверьте ширину в мм в колонке **Цель**. Фильтр сохраняет отметки скрытых строк. Для класса Power предлагается ширина класса, в остальных случаях 0,25 мм. Это начальные значения для проверки геометрии. Токи, толщину меди и допустимый нагрев задаёт разработчик при выборе цели.
3. **Проверить** сохраняет отчёт без расширения. **Расширить на копии** сначала пробует целые отрезки, затем свободные части. Помощник проверяет заливки, DRC, обрывы и при наличии схемы соответствие ей. Исходные замечания смотрите отдельно от узких мест.
4. Нажмите строку со знаком ↔ или замком в замечаниях для перехода к участку. В HTML выберите цепь в таблице **Питание**. Красным отмечены отрезки уже цели, щелчок по строке участка приближает его. Колонка 🔒 показывает длину закреплённых узких отрезков. Длина ниже цели суммируется по всем слоям и ответвлениям.

### English

1. Open a routed source and choose **Power…**. These actions run independently of routing and seed races. To process a routed result, open its board file and select the matching profile and grid. Pending manual edits disable the button.
2. Check nets and edit **Target** in mm. Filtering preserves hidden selections. The initial suggestion uses the Power class width or 0.25 mm otherwise. Select engineering targets based on current, copper thickness and allowable temperature rise.
3. **Audit** saves a report without widening. **Widen on copy** tries whole tracks first, then available portions. Checks cover refilled zones, DRC, connectivity and schematic parity when a schematic is available. Review existing violations separately.
4. Click a ↔ or lock entry to locate the segment. In HTML, select a net under **Power**. Red segments fall below target. Click a segment row to zoom in. The 🔒 column sums locked length below target. Length includes all layers and branches.

## Сокращение числа переходов / Via reduction

1. Откройте разведённую плату, проверьте профиль, сетку и файл защищённой меди. Включите **Оптимизация меди** и отключите **Трассировка**. Нажмите **Запустить**. Этап «Переходы» выполняется также после новой трассировки и у каждого участника соревнования с оптимизацией.
2. В `optimized/report/index.html` выберите цепь в таблице «Переходы» и переключайте «До» и «После». Таблица появляется при снижении общего числа переходов. В `optimized/summary.json` поле `vias.removed` содержит количество убранных переходов по цепям.
3. Сверьте обрывы, DRC, схему и путь возвратного тока на изменённых слоях. Полный цикл также сглаживает дорожки, а на четырёх слоях может менять ширину питания. Для отдельной проверки переходов используйте [CLI](REFERENCE.md#vias-only).

1. Open a routed board and check its profile, grid and frozen copper file. Enable **Optimize copper**, leave **Routing** off, and click **Run**. Via reduction also runs after routing and for each optimized seed in a race.
2. In `optimized/report/index.html`, select a changed net in **Vias** and switch between the two views. The table appears when the total drops. See `vias.removed` in `optimized/summary.json` for counts per net.
3. Review opens, DRC, schematic parity and return paths on changed layers. Full optimization also smooths tracks and can widen four-layer power tracks. Use the [CLI](REFERENCE.md#vias-only) to isolate via reduction.

<a id="signals"></a>
## Сигналы / Signals

1. Откройте разведённую плату. Нажмите **Сигналы…**. Проверка читает открытый исходник на отдельной копии без расстановки, трассировки и оптимизации. Для проверки результата прошлого запуска откройте его файл платы.
2. Проверьте предложенные роли цепей. Помощник использует классы Analog, Digital и Bus, списки sensitive, digital и pair сетки, а также имена распространённых интерфейсов и цепей АЦП. Для земли проверьте GND, AGND и DGND. Выберите только нужные заливки. Отдельные земли одного слоя рассматриваются вместе.
3. **Зазор меньше** задаёт порог между краями дорожек на одном слое. **Просвет от** фильтрует связные участки оси без заливки земли на соседнем слое. Начальные 0,5 мм для обоих полей служат для отбора мест на просмотр. При отсутствии одной группы сигналов доступна проверка земли. Без выбранной земли доступна проверка соседства.
4. Нажмите **Проверить**. Строка в «Замечаниях» приближает участок. В HTML выберите пару цепей для подсветки чувствительного участка розовым и цифровой цепи голубым. В строке просвета зелёным показана фактическая заливка, жёлтым — дорожка, розовым — участок без заливки. Пометка via означает касание центра переходного отверстия.
5. Отдельно просмотрите слои без соседней заливки земли. Проверьте слои питания, связь полигонов, антипады и возвратный путь вручную. Эти наблюдения не входят в число ошибок DRC. Настройки сохраняются в profile.json папки запуска.

1. Open a routed board and select **Signals…**. The separate audit works on a copy of the opened source without placement, routing or optimization. To inspect a previous result, open its board file.
2. Review suggested roles from Analog, Digital and Bus classes, sensitive, digital and pair grid lists, common interface and ADC names. Check GND, AGND and DGND. Select only relevant ground fills. Multiple selected grounds on one layer are treated as a union.
3. **Clearance below** filters same-layer edge gaps. **Min. opening** filters connected track centreline sections outside adjacent ground fills. Both default to 0.5 mm for screening. A single signal group can be checked against ground alone. Leave ground empty to check proximity only.
4. Click **Audit** and select a finding to zoom. In HTML, select a pair to see the sensitive section in pink and the digital net in cyan. Select an opening to see actual ground fill in green, the track in yellow and its uncovered section in pink. A via label indicates contact with a via centre.
5. Review layers without adjacent ground fill separately. Check power planes, polygon connections, antipads and return paths manually. Findings are advisory and do not change DRC counts. The run folder saves settings in profile.json.

<a id="layout-comparison"></a>
## Выбор цепи и сравнение разводок / Net selection and layout comparison

### Русский

1. В обычном режиме просмотра щёлкните левой кнопкой по дорожке, площадке или переходному отверстию. Жёлтым выделится цепь с точным именем. При наложении разных цепей выберите нужную в меню. Учитываются видимый слой и зеркальный вид снизу.
2. Щелчок в пустом месте снимает выделение. В основном окне можно также очистить поле поиска. Ручной ввод по-прежнему ищет по части имени. При перетаскивании сдвигается вид. В режимах правки и выделения области кнопки мыши сохраняют свои функции.
3. Откройте плату и нажмите **Сравнить…**. Слева появится открытый исходник A без черновых правок. Справа автоматически откроется сохранённый результат B текущего запуска, если он есть. Кнопки A и B позволяют независимо выбрать любые два файла .kicad_pcb. Полные пути показаны во всплывающих подсказках.
4. Слой, выбор цепи, масштаб колесом, перетаскивание и **Вписать** общие для обеих панелей. В начале списка стоят изменённые цепи с отметкой Δ. Для сравнения при разных началах координат включите **Совместить контуры**. Совмещаются верхние левые углы габаритов без поворота и растяжения. Если габариты изменились, проверьте совмещение по общим деталям.
5. В режиме **Отличия** коралловым отмечено присутствующее только в A, бирюзовым — только в B. Общие дорожки серые, выбранная цепь жёлтая. Снимите флажок для обычных цветов слоёв. В заголовках указана длина дорожек и число переходов по всем слоям для всей платы либо выбранной цепи. «Только A/B» показывает длину несовпадающих участков и число несовпадающих переходов на соответствующей стороне.

Сравниваются имя цепи, слой, ширина и осевая геометрия дорожек, а также цепь, положение, диаметр, сверление и слои переходов. Координаты округляются до нанометра. Разбивка прямой на сегменты и направление обхода не влияют на результат. Дуги в предпросмотре разбиваются на хорды с отклонением до 0,001 мм. Изменение ширины учитывается с обеих сторон. Заливки, площадки и детали не входят в счётчики различий. Сравнение не запускает DRC и не сохраняет платы.

### English

1. In the normal viewer, left-click a track, pad or via to highlight its exact net in yellow. Choose from a menu when nets overlap. Hit testing respects the visible layer and mirrored bottom view.
2. Click empty space to clear the selection. You can also clear the main search field. Typing still searches by substring. Drag to pan. Editing and area selection keep their original mouse controls.
3. Open a board and choose **Compare…**. A shows the opened source without draft edits. B loads the saved result of the current run when available. Use the A and B buttons to load any two .kicad_pcb files independently. Hover over a button for the full path.
4. Layer, selected net, wheel zoom, panning and **Fit** are synchronized. Changed nets appear first with a Δ. Use **Align bounds** for different coordinate origins. It matches the top left of each bounding box without rotation or scaling. Check alignment against shared footprints if the dimensions changed.
5. With **Differences** on, coral indicates A only and mint indicates B only. Common tracks are grey and the selected net is yellow. Turn differences off for layer colours. Headers show track length and via count across all layers for the board or selected net. Only A/B measures unmatched length and via count on each side.

The comparison uses track net, layer, width and centreline geometry, plus via net, position, diameter, drill and layer span. Coordinates are rounded to nanometres. Splitting straight tracks and reversing endpoints have no effect. Preview arcs use chords with up to 0.001 mm deviation. Width changes count on both sides. Fills, pads and components are excluded from the difference totals. Comparison does not run DRC or save boards.

<a id="straighten"></a>
## Сглаживание готовой разводки / Straightening a routed board

1. Откройте разведённую плату на 2 или 4 слоя с замкнутым контуром. Если нужен результат предыдущего запуска, откройте его файл платы. Сохраните заполненные зоны в KiCad.
2. Для локальной правки включите **В рамке** и протяните прямоугольник левой кнопкой мыши. Для всей платы выключите **В рамке**.
3. Нажмите **Сгладить…**. Уточните цепь в списке или оставьте **Все подходящие цепи**. Щелчок по дорожке заранее выбирает её цепь. Рамка действует на всех слоях. Обычная кнопка запуска в режиме рамки выполняет переразводку.
4. Сравните **До** и **После**. В журнале видны число улучшенных участков, зубцы и короткие сегменты. В папке запуска откройте `smoothed/report/index.html` или плату рядом с ним. Если безопасного улучшения нет, результат сохраняет исходную геометрию.

1. Open a connected two- or four-layer board with a closed outline. To refine a previous result, open its PCB file. Save filled zones in KiCad first.
2. For a local change, enable **In selection** and drag a rectangle with the left mouse button. Clear the checkbox to use the entire board.
3. Click **Straighten…**. Choose a single net or **All eligible nets**. Clicking a track beforehand preselects its net. The rectangle covers all layers. The regular start button in selection mode reroutes the area.
4. Compare **Before** and **After**. The log shows improved paths, teeth and short segments. Open `smoothed/report/index.html` or the PCB alongside it. When no safe improvement is found, the result retains the original geometry.

<a id="priority"></a>
## Очерёдность и перекрёстные помехи / Routing order and crosstalk

1. Откройте **Настройки → Классы цепей → Первыми**. Найдите нужные цепи по имени и отметьте их. В категории **Последними** отметьте менее важные цепи. Все остальные попадут в среднюю очередь. У каждой цепи может быть только одна очередь.
2. Нажмите **Применить** для текущей платы или **Сохранить как…** для повторного использования настроек. Для готовой платы включите переразводку копии. Приоритет меняет порядок поиска. Закреплённая медь и правила зазоров остаются прежними.
3. Сравните результаты с тем же seed без приоритетов. Проверьте связность, DRC и переходные. Ранняя очередь может ухудшить результат для других цепей.
4. Откройте нужный файл платы и нажмите **Сигналы…**. Укажите чувствительные и цифровые цепи. Задайте верхнюю границу зазора и минимальную длину в поле **Параллельно от, мм**. Для коротких участков на iCESIO попробуйте 0,1 мм при зазоре меньше 0,5 мм.
5. Выберите строку **∥** в замечаниях. Помощник покажет слой, приблизит участок и выделит обе дорожки. Розовая линия обозначает чувствительную цепь, голубая — цифровую. В HTML откройте таблицу **Наводки**. Сначала смотрите строки с большим L/g. Проверьте роли цепей и просмотрите соседние слои. Даже при пустой таблице электрические наводки возможны.

1. Open **Settings → Net classes → Route first**. Filter and check your critical nets. Use **Route last** for lower priority nets. All remaining nets are in the middle tier. Each net can belong to just one tier.
2. Click **Apply** for this board or **Save as…** to reuse the settings. For existing copper enable rerouting on a copy. Priority changes the search order. Locked copper and clearances stay fixed.
3. Compare with a run using the same seed and no priorities. Check connectivity, DRC and via count. Early routes may make other nets harder to route.
4. Open the PCB file you want to inspect and click **Signals…**. Assign sensitive and digital roles. Set the maximum gap and **Min. parallel, mm**. For short runs on iCESIO try 0.1 mm with a gap below 0.5 mm.
5. Click a **∥** finding to zoom to its layer and see both traces. Pink marks the sensitive trace and cyan the digital one. In HTML use the **Crosstalk** table. Review high L/g rows first. Check net roles and adjacent layers. An empty table cannot rule out electrical coupling.

<a id="ground"></a>
## Возвратный ток и сшивка земли / Return paths and ground stitching

1. Откройте разведённую плату и нажмите **Сигналы…**. Проверьте роли цепей. Для проверки переходов земли достаточно выбрать землю. Для проверки возврата при смене слоя отметьте также чувствительные и цифровые цепи.
2. Укажите допустимое расстояние до земляного перехода в поле **Возврат до, мм**. Нажмите **Проверить** для анализа без добавления меди. Щелчок по строке **↩** покажет сигнальный переход и подходящий переход земли, если он найден.
3. При общей опоре обе ветви видят один участок заливки. При разных опорах помощник ищет переход, соединяющий нужные участки. «Опора не определена» требует ручной проверки. Просмотрите соседние слои и таблицу просветов. Земляной переход поблизости сам по себе не доказывает наличие пути возврата.
4. В строках **●** указаны координаты и подключённые слои земляных переходов. **⚠** означает подключение менее чем к двум слоям. Ближайший сосед и его расстояние относятся к той же цепи земли.
5. Чтобы добавить переходы, выберите ровно одну землю. Проверьте диаметр, сверло, минимальный шаг между центрами и лимит добавлений. Нажмите **Сшить землю на копии**. Поиск идёт по всей плате. Учитывается общий лимит переходов из профиля и правил.
6. Новые переходы отмечены **＋**. Сравните **До** и **После** в HTML. В папке запуска лежат `stitch/summary.json`, `stitch/report/index.html` и файл KiCad. Если есть только один слой с заливкой выбранной земли, сшивка оставит плату без изменений. Пример — Pro v0.6 с GND на In1.Cu.

1. Open a routed board and click **Signals…**. Check the net roles. Ground alone enables via inspection. Assign sensitive and digital nets to screen their layer changes too.
2. Set **Return radius, mm** and choose **Audit** to inspect the board without adding copper. Click a **↩** row to locate the signal via and the matching ground bridge if found.
3. A shared reference means the branches see the same filled island. Otherwise the tool looks for a via joining the relevant islands. Review unknown references manually, including adjacent layers and the openings table. A nearby ground via alone cannot establish the return path.
4. **●** rows list ground via coordinates and connected layers. **⚠** indicates fewer than two connected layers. Spacing is measured to the nearest via on the same ground net.
5. To add vias, select exactly one ground net. Check diameter, drill, minimum center spacing and maximum additions. Click **Stitch ground on copy**. This is a board-wide operation. Profile and routing via caps still apply.
6. **＋** marks added vias. Compare **Before** and **After** in HTML. The run contains `stitch/summary.json`, `stitch/report/index.html` and a KiCad board. With just one ground pour layer, as on Pro v0.6 with GND on In1.Cu, the board stays unchanged.

<a id="diff-pair"></a>
## Дифференциальная пара / Differential pair

1. Откройте плату на два или четыре слоя. Для каждой линии нужен один разрыв и ровно два свободных конца на одном выбранном слое. Это могут быть площадки, свободные концы дорожек и существующие переходы. Отключите **В рамке** и завершите ручные правки. Цепи из critical.json защищены от изменений.
2. Нажмите **Пара…**, выберите цепи + и − и слой. Для распространённых суффиксов помощник предлагает второе имя. Проверьте полярность и размеры по стеку проекта.
3. Задайте ширину каждой линии, зазор между краями меди, максимально допустимую разницу новых длин и минимальный процент параллельного пути. Нажмите **Проложить пару**. Разница измеряется между свободными концами. Учитывайте отдельно уже существующие подводы.
4. Откройте **HTML-отчёт** и сопоставьте **До** и **После**. Выберите строку каждой линии для подсветки. В папке запуска находятся `pair/summary.json` и `pair/report/`. Обе новые линии закрепляются. Если поиск или проверка не удались, частичная пара не выдаётся в качестве результата.
5. Проверьте в KiCad оставшиеся соединения других цепей и опорную заливку. В разделе **Сигналы…** можно проверить просветы. Совместный поиск работает отдельно от обычного запуска Grid. Для следующего этапа откройте плату из отчёта.

1. Open a two- or four-layer PCB. Each net needs one missing connection and exactly two free ends on the chosen layer. Pads, track ends and existing vias can serve as endpoints. Disable **In selection** and finish pending edits. Nets in critical.json are protected.
2. Click **Pair…** and select +, − and the layer. Common suffixes suggest the other net. Check polarity and dimensions against the project stackup.
3. Enter trace width, copper edge gap, maximum new length difference and minimum coupled percentage. Click **Route pair**. Lengths cover only the spans between free ends. Account for existing leads separately.
4. Compare **Before** and **After** in the HTML report. Click a net row to highlight the trace. The run contains `pair/summary.json` and `pair/report/`. Both new routes are locked. An unsuccessful search or verification produces no accepted partial pair.
5. Review remaining connections on other nets and the reference plane in KiCad. Use **Signals…** to screen for openings. Pair routing runs separately from Grid. Open the PCB in the report folder for the next stage.

## Производство / Fabrication

**Производство… → исходник или результат → завод и технология → Проверить и собрать ZIP**. Работает с сохранённой платой и одноимённым проектом. Ошибки блокируют экспорт. Проверьте предупреждения и слои перед заказом. [Профили, ограничения и проверка комплекта](FAB_PROFILES.md#русский).

**Fabrication… → source or result → vendor and process → Check and build ZIP**. Requires the saved board and matching project. Errors block export. Review warnings and layers before ordering. [Profiles, limitations and package checks](FAB_PROFILES.md#english).

## Стек и импеданс / Stackup & impedance

### Русский

1. Справа нажмите **Стек и импеданс…**. Выберите сохранённую плату или результат. Окно поддерживает 2 и 4 слоя KiCad 10. Без блока stackup появится пример, рассчитанный на исходную толщину платы. Проверьте значения или нажмите **Импорт стека…** и выберите другую плату с тем же порядком слоёв. Импорт включает весь блок стека донора, в том числе сведения о финишном покрытии.
2. Задайте толщины в мкм и Dk. Укажите готовую толщину меди после металлизации. Звёздочка показывает допущение или шаблон. Разрез схематический. Сумма меди и диэлектриков без маски определяет новую толщину платы.
3. Выберите F.Cu или B.Cu. Соседняя медь показана как предполагаемая опора. Проверьте её непрерывность вручную. Задайте ширину одной дорожки, зазор между краями и цель в омах. Выберите расчёт, подбор ширины или зазора. Нажмите **Рассчитать**. Выводятся оценка, отклонение от цели и размеры в порядке ширина / зазор. **Стоп** прерывает подбор после текущей точки.
4. **Взять размеры в расчёт** переносит найденные числа в поля окна. Маршрут остаётся прежним. Для новой трассировки введите размеры в диалоге **Пара…** в миллиметрах. Например, 150 и 160 мкм соответствуют 0,150 и 0,160 мм. Проверьте технологические ограничения и допустимое отклонение.
5. **Сохранить копию и проверить DRC** создаёт отдельную папку запуска. В ней находятся проект, резервная копия платы, before.json, after.json и stackup.json с параметрами и сводкой. При сохранении изменяется стек и номинальная толщина. Платы с составными диэлектриками и неподдерживаемым порядком слоёв требуют правки в KiCad.

### English

1. Select **Stackup & impedance…** on the right and choose the saved source or result. Supports 2- and 4-layer KiCad 10 boards. A missing stack opens an illustrative template based on nominal thickness. Check all values or **Import stackup…** from a board with matching layers. The whole donor stack is imported, including finish metadata.
2. Enter thicknesses in µm and Dk. Use finished copper thickness. An asterisk flags assumptions or template values. The section is schematic. Nominal board thickness is the sum of copper and dielectrics excluding mask.
3. Choose F.Cu or B.Cu and verify that the adjacent copper forms a continuous reference plane. Enter trace width, edge gap and target in ohms. Select calculation, width search or gap search and click **Calculate**. The result shows estimated impedance, signed error and width / gap. **Stop** ends a search after the current sample.
4. **Use suggested values** copies the dimensions into the calculator. Routing stays unchanged. For new routing enter the values in **Pair…** in mm. For example, 150 and 160 µm correspond to 0.150 and 0.160 mm. Verify manufacturing limits and tolerances.
5. **Save copy and run DRC** creates a run folder containing the project, a board backup, before.json, after.json and stackup.json with settings and counts. Only the stackup and nominal thickness are updated. Use KiCad for compound dielectrics and unsupported layer sequences.

[Модель и ограничения / Model and limitations](REFERENCE.md#stack-model)

## Проверка технологичности / DFM

**Производство → выберите плату и профиль → Только DFM**. Появится отчёт без архива. Отфильтруйте группу замечаний или введите обозначение, например MODE. Двойной щелчок по строке с координатами закрывает окно и показывает место на исходнике или результате. Нажмите **HTML-отчёт** для просмотра всех записей в браузере. **Проверить и собрать ZIP** запускает те же проверки. Ошибки блокируют архив. Предупреждения и отсутствующие нормы требуют отдельного просмотра. [Профили и границы проверки](FAB_PROFILES.md#dfm).

**Fabrication → select board and profile → DFM only** generates a report without a ZIP. Select a group or search by name, for example MODE. Double-click a row with coordinates to close the dialog and focus the source or result board. **HTML report** opens the searchable log. **Check and build ZIP** runs the same checks and blocks packaging on errors. Review warnings and missing process limits. [Rules and limitations](FAB_PROFILES.md#dfm).

## Автокоррекция шелкографии / Fix silkscreen

### Русский

1. Сохраните плату в KiCad. В окне **Производство** выберите исходник или результат трассировки и профиль завода. Проверьте высоту текста и толщину штриха в строке норм. Кнопка недоступна, если обе нормы отсутствуют.
2. Нажмите **Исправить шелкографию**. В новой папке появится отдельный проект. Помощник сначала проверит исходное состояние, затем увеличит слишком мелкие надписи и утолщит подходящие линии и дуги. При нехватке места надпись компонента может сместиться на расстояние до 1,5 мм. Сам компонент останется на месте.
3. Откройте **HTML-отчёт**. Сравните ошибки и предупреждения до и после. Проверьте списки смещённых надписей, пропусков и отличий от библиотек. Причины пропуска включают защиту объекта, нехватку места и конфликт DRC.
4. Через **Копия в KiCad** проверьте читаемость, привязку обозначений к деталям, полярность и логотипы на обеих сторонах. Координаты из отчёта относятся к копии. Дополнительно проверьте полученные слои в Gerber Viewer.
5. При успешной проверке ZIP лежит в папке `export/`. Предупреждения могут остаться. Согласуйте спорные места с заводом. Для отката откройте исходный проект. Новую попытку запускайте с исходной платы, чтобы смещения не накапливались.

### English

1. Save the board in KiCad. In **Fabrication**, select the source or routed result and the process profile. Check text height and stroke in the limits row. The action is disabled when both limits are missing.
2. Click **Fix silkscreen**. PCB Assist checks a snapshot, enlarges undersized labels and widens eligible lines and arcs in a new project. Footprint text may move by up to 1.5 mm to find room. Components stay in place.
3. Open **HTML report**. Compare errors and warnings. Review moved labels, skipped items and library differences. Skips include protected objects, insufficient room and DRC conflicts.
4. Use **Copy in KiCad** to inspect readability, label ownership, polarity and logos on both sides. Coordinates refer to the corrected copy. Inspect the plotted layers in Gerber Viewer as well.
5. Successful checks produce a ZIP under `export/`. Warnings may remain. Confirm questionable items with the vendor. Reopen the original to roll back. Start new attempts from the original to avoid cumulative label movement.

<a id="dc"></a>
## Падение напряжения и карта тока / Voltage drop and current map

1. Откройте разведённую плату и выберите **Питание → DC**. Анализируется открытый исходник. Чтобы проверить результат трассировки, сначала откройте его как плату.
2. Выберите цепь и источник, проверьте напряжение и задайте токи нагрузок в **мА**. Ноль исключает нагрузку. Выводы с повторяющимися номерами на этой цепи недоступны. При смене цепи токи сбрасываются.
3. Проверьте параметры стека. В отсутствие явного стека показан шаблон. Уточните толщины меди и стенки в мкм, температуру и шаг сетки. Нажмите **Рассчитать**.
4. Выберите слой. Колесо меняет масштаб, перетаскивание сдвигает карту, строка таблицы показывает начало участка. Цвет обозначает плотность тока в А/мм² по логарифмической шкале каждого слоя. Таблица содержит дорожки вне слоёв с заливками и металлизированные отверстия. Для заливок смотрите поле на карте. Все нагрузки есть в HTML и JSON.
5. Для обратного пути укажите опорный вывод GND, 0 В и включите **Возврат к источнику**. Выберите выводы земли нагрузок и задайте положительные токи. Вычтите полученное повышение потенциала земли из напряжения на выводе питания нагрузки.

1. Open the routed board and choose **Power → DC**. To analyze a routing result, open that result as the source board first.
2. Select the net and source pin, check voltage and enter load currents in **mA**. Zero disables a load. Duplicate pin numbers on that net are unavailable. Changing nets resets the loads.
3. Verify the stack or assumed template. Set copper and hole plating in µm, temperature and mesh pitch. Click **Calculate**.
4. Select a layer, scroll to zoom, drag to pan or select a table row to locate its start. Each layer has its own logarithmic current density scale in A/mm². Rows cover tracks outside sheet layers and plated holes. Use the map for sheet currents. HTML and JSON include all loads.
5. For ground, select the reference pin at 0 V and enable **Return to reference**. Enter positive return currents at the load ground pins. Subtract local ground rise from the calculated supply pin voltage.

[Модель и ограничения / Model and limits](REFERENCE.md#dc)

## Наглядные инструменты / Visual tools

1. **Сравнить → Шторка A/B**. Откройте два варианта. Слева видна A, справа B. Тяните белую ручку на границе или нижний ползунок. Колесо и перетаскивание платы меняют оба вида одновременно. Отключите «Отличия» для обычных цветов слоёв. Снимите «Шторка A/B» для двух панелей.
2. **Мастер → Функциональные узлы**. Дождитесь проверки схемы. Цвета показывают предполагаемое назначение по роли детали, её цепям и привязке к узлу. Стороны совмещены в виде сверху. Серый включает неопределённые детали. Наведите мышь для обозначения и группы. Проверьте назначение через «Узлы», особенно для многофункциональных микросхем. Расстановка и фиксация не меняются.
3. **Питание → DC → Рассчитать → Ток ▶**. Выберите слой с током. Снимите флажок для остановки. Скорость и число точек условны. На заливках показана выборка направленных участков сетки, на остальных слоях — прямые участки с ненулевым током. Межслойные переходы и дуги не анимируются. Точки GND идут к опоре при включённом возврате. Статичный HTML сохраняет карту, в JSON поле `flow` содержит точки путей в мм по слоям.

1. **Compare → A/B slider**. Load two boards. Drag the grip or the lower slider to reveal A on the left and B on the right. Pan and zoom stay synchronized. Disable Differences for normal layer colors. Uncheck A/B slider to restore side-by-side views.
2. **Wizard → Functional blocks**. Wait for schematic analysis. The estimate uses component roles, nets and block assignments. Both sides are viewed from above. Gray includes unknown parts. Hover for reference and group. Review assignments in Blocks, especially for multifunction ICs. Coloring leaves placement and locks unchanged.
3. **Power → DC → Calculate → Flow ▶**. Select a conducting layer. Uncheck Flow to stop. Marker speed and count are illustrative. Markers follow sampled directed mesh paths on pour layers and conducting straight segments elsewhere. Vias and arcs are omitted from the animation. In return mode GND markers move toward the reference. HTML retains static maps. JSON `flow` stores paths per layer in mm.

<a id="live-routing"></a>
## Живая трассировка / Live routing

1. Оставьте **Живая трассировка** включённой. Для анимации на плате с профилем расстановки включите **Расстановка** и **Повороты**, затем запустите расчёт. В окне **После** пунктир ведёт к принятой позиции. Угол меняется по кратчайшей дуге. Промежуточное движение условное. Сохранённый результат имеет приоритет над анимацией.
2. Для трассировки включите **Трассировка**. Для готовой платы выберите **Переразвести копию**. Бирюзовый цвет отмечает последнюю рассчитанную цепь. **Карта конфликтов** показывает все попадания последнего завершённого прохода в ячейках 1 × 1 мм. Красный соответствует максимуму в текущем виде. Счётчик показывает количество на выбранном слое с переходами и общее число. До первого прохода карты нет. При нуле конфликтов ячейки гаснут. Снимите флажок карты для показа первых 3000 точек.
3. В **Соревновании** задайте несколько seed. После запуска откройте **Таблица seed**. Щелчок по активной строке выбирает крупный просмотр, бирюзовая рамка указывает текущую попытку. Двойной щелчок открывает папку. При завершении выбранной попытки окно переходит к доступной активной. Знак ≈ обозначает предварительные значения. Во время поиска меньше конфликтов даёт более высокую позицию среди активных вариантов. Сравнивайте также номер прохода. Звезду получает только победитель по выбранной цели после итоговых проверок. Победителя может не быть.
4. Снимите **Живая трассировка**, чтобы приостановить показ движения, карты и миниатюр. Расчёт продолжается. Включите снова для просмотра актуального состояния. Конфликты трассировщика и ошибки DRC KiCad считаются отдельно.

![Замедленный повтор расстановки iCESIO / Slowed iCESIO placement replay](screenshots/placement-icesio.gif)

1. Leave **Live routing** enabled. On a board with a placement profile, select **Placement** and **Rotations**, then start the run. In **After**, the dashed guide leads to each accepted position. Angles follow the shortest arc. Motion between poses is illustrative. Saved results supersede animation.
2. Enable **Routing** or **Reroute copy** for an existing layout. Cyan marks the latest routed net. **Conflict map** groups all hits from the last completed pass into 1 × 1 mm cells. Red is the peak in the current view. The counter shows selected-layer hits including vias and the overall count. No map appears before the first complete pass. Zero conflicts clears the cells. Disable the map to display up to 3,000 individual points.
3. Start a **Seed race**, then open **Seed results**. Click a running row to follow it in the main view. A turquoise frame marks the selected preview. Double-click to open its folder. Monitoring falls back to another active seed when the selected run finishes. Approximate metrics carry ≈. Fewer conflicts rank higher among running seeds. Compare pass numbers too. Only the final eligible winner receives a star based on the selected goal. No winner is possible.
4. Uncheck **Live routing** to pause motion, map and thumbnail previews. Computation continues. Check it again to catch up. Router conflicts and KiCad DRC findings are separate measures.

![Итоги Pro v0.6 / Pro v0.6 results](screenshots/seed-ranking-pro.png)

![Кадры расчёта iCESIO / Sampled frames from an iCESIO run](screenshots/live-icesio.gif)

Grid 2 и Grid 4 публикуют снимок после завершения очередной цепи, если с предыдущего снимка прошло 140 мс или больше, и после каждого прохода. Длинная цепь может задержать обновление. Окно опрашивает снимки каждые 180 мс и может пропускать кадры. Запись выше ускорена. Файл `live.paths` содержит служебные строки `!live frame` и `!live hit`. Для импорта используется только итоговый `route/paths`.

Grid 2 and Grid 4 publish a snapshot after a net completes if at least 140 ms have elapsed since publication, and after every pass. A long net can delay updates. The desktop polls every 180 ms and may skip frames. The recording above is accelerated. The preview file `live.paths` includes `!live frame` and `!live hit` records. Only the final `route/paths` file is intended for import.

## Размеры дорожек и выпрямление / Track dimensions and straightening

В обоих движках сверяйте фактическую ширину, зазор, переходы и отступ от края в `route/routing-rules.json`. Минимумы загруженного проекта KiCad могут увеличить заданные размеры. В Grid 2 «Оптимизация меди» включает выпрямление перед обычной оптимизацией, в том числе в соревновании. Во время поиска видны пробные пути. После поиска программа сохраняет выводы, ответвления и переходы на месте и проверяет более прямые варианты. Если DRC выявит новые нарушения, следующий этап получит исходную трассировку. Решение записывается в `route/smoothing.json`.

In both routers check `route/routing-rules.json` for actual widths, clearances, via dimensions and edge spacing. Loaded KiCad minimums may raise the requested values. On two layers, Copper optimization enables straightening before normal optimization, including seed races. The live view shows provisional paths. After convergence the router tries straighter runs while preserving pads, branches and vias. New DRC findings restore the original routes for the next stage. See `route/smoothing.json`.

## Автодоводка / Auto-finish

**RU.** Откройте разведённую плату на 2 или 4 слоя и нажмите **Автодоводка…** справа. После трассировки эта кнопка есть и в результате мастера. Выберите сохранённый исходник или результат запуска. Несохранённые перемещения в окне не учитываются. Снимите флажки ненужных операций и запустите расчёт.

1. Помощник снимает исходный DRC с перезаливкой на копии. Для GND пробует местную настройку термобарьеров. На двух слоях может добавить до восьми переходных между заливками в пределах заданного лимита.
2. При необходимости появится отдельный предпросмотр каждого выреза. Красный квадрат задаёт область удаления **только заливки**. Площадки показаны условно. Проверьте слой, координаты и обратный путь тока. Отметьте нужные варианты и нажмите **Применить отмеченные на копии**. По умолчанию все сняты. Закрытие окна пропускает вырезы. Даже подтверждённая группа может быть отклонена после DRC.
3. Правка шелкографии сохраняет исходные линии на Fab. Проверьте полярность и читаемость обозначений визуально. Выпрямление пропускает защищённые цепи. Для недоступных посадочных мест можно сохранить снимки из платы. Они не подтверждают соответствие оригинальной библиотеке.
4. Откройте отчёт и папку результата. Сравните ошибки, предупреждения, обрывы, расхождения и зигзаги. Прочерк у схемы означает отсутствие проверки. Используйте папку `finish/result/` целиком. В соседних пробных папках могут остаться отклонённые варианты. Завершение обработки не гарантирует готовность к производству.

**EN.** Open a routed two- or four-layer board and select **Auto-finish…** on the right or in the Wizard results. Select the saved input or a run result. Pending placement edits are excluded. Uncheck unwanted steps and start.

1. The tool refills a copy and runs baseline DRC. It tries local GND thermal relief adjustments and, on two layers, up to eight stitching vias within the configured budget.
2. Review each proposed cutout. The red square removes **zone fill only**. Pad shapes are schematic. Check the layer, coordinates and return path. Select individual proposals and click **Apply checked to copy**. All start unchecked. Closing the preview skips all cuts. DRC can still reject the selected batch.
3. Silk trimming retains original lines on Fab. Inspect polarity marks and legibility visually. Straightening skips protected nets. Optional local footprint snapshots come from the board and do not validate upstream footprints.
4. Open the report and result folder. Compare errors, warnings, opens, schematic differences and zigzags. A dash indicates missing schematic checks. Keep the complete `finish/result/` directory. Sibling trial folders can contain rejected edits. Completion does not certify fabrication readiness.

## История, пауза и очистка / History, pause and cleanup

### Русский

1. Откройте плату. Запустите обычную трассировку Grid 2 или Grid 4 либо соревнование seed. Нажмите **Пауза** во время трассировки. Дождитесь статуса **Пауза** перед выходом из программы. Большой проход может занять несколько минут. **Остановить** прерывает работу без сохранения новой точки.
2. В соревновании помощник перестаёт брать следующие seed из очереди. Активные движки сохраняются в конце прохода. Уже начатая проверка или оптимизация завершается. Если расчёт успел закончиться, откроется обычный итог.
3. После перезапуска откройте **История… → Запуски**. Выберите строку со статусом **Пауза** и нажмите **Продолжить**. Рабочая копия и настройки берутся из сохранённого запуска. Для продолжения создаётся соседняя папка. Предыдущая точка остаётся доступной. Готовые варианты соревнования переносятся без повторной трассировки.
4. В **Истории** можно открыть исходник, результат, отчёт или папку запуска. На вкладке **Проекты** показаны последние 50 открытых плат. История регистрирует новые запуски основного окна и мастера в локальных настройках пользователя. Старые папки автоматически не индексируются.
5. Для завершённого запуска выберите **Очистить…**. Просмотрите размер и перечень файлов в подробностях. Подтвердите перенос в системную корзину или отмените. Очистка доступна только для известных временных файлов. Активные, приостановленные, прерванные и аварийные запуски защищены.

Пауза действует для полной трассировки. Расстановка, трассировка в рамке, оптимизация и DRC не сохраняются в середине операции. Смена движка или входных данных может сделать продолжение невозможным. В этом случае сохраните папку запуска и используйте исходную версию программы. Проекты с символическими ссылками внутри снимка могут не пройти проверку целостности.

### English

1. Start a full Grid 2 or Grid 4 route or a seed race. Click **Pause** during routing. Wait for **Paused** before quitting. A large pass may take several minutes. **Stop** interrupts the process without creating a new checkpoint.
2. In a race the queue stops dispatching seeds. Active routers save at pass boundaries. Audits and optimizations already in progress finish first. If routing finishes before the pause takes effect, the usual result is shown.
3. After restarting, open **History… → Runs**. Select a paused row and click **Resume**. The saved input and settings are used in a new sibling folder. The previous checkpoint remains available. Completed race entries are copied without routing them again.
4. Use **History** to open the source, result, report or run folder. **Projects** lists the last 50 boards. Local desktop settings track new main-window and Wizard runs. Older folders are not indexed automatically.
5. Select a completed run and click **Clean up…**. Review the size and file list under details. Confirm moving the files to the desktop trash or cancel. Only known temporary files are eligible. Active, paused, stopped and failed runs are protected.

Pause applies to full routing. Placement, area routing, optimization and DRC cannot be suspended mid-operation. Changing the engine or input may prevent resumption. Keep the run folder and use the original application version in that case. Snapshots containing symbolic links may fail integrity checks.

## Именованные профили / Named profiles

**RU.** Откройте плату и нажмите **Настройки…**. Над четырьмя вкладками выберите режим сохранения и нажмите **Сохранить профиль…**. Введите имя файла. По умолчанию помощник предлагает папку `~/PCB-Assist/profiles/`. Если имя занято, выберите новое.

- **Профиль этой платы** сохраняет действующие настройки расстановки, трассировки, классов цепей и проверки выходов. Подходит для побайтно идентичной копии платы, даже с другим именем. После пересохранения в KiCad файл может измениться. Перед редактированием платы сохраните также шаблон, если хотите перенести параметры в следующую ревизию.
- **Шаблон для плат с тем же числом слоёв** переносит шаг и зазор расстановки, проверку сверловки под SMD, размеры дорожек, переходных и зазоров. Grid 2 также переносит число проходов. Grid 4 переносит зазоры для силовых и цифровых цепей. Лимит переходных, привязки, цепи, приоритеты, начало сетки, смещения площадок, контактные окна и режим проверки выходов остаются от принимающей платы.

Нажмите **Загрузить профиль…** и выберите файл. Режим определяется по содержимому. Проверьте старые и новые значения, затем нажмите **Загрузить**. Изменения попадают в редактор. **Применить** активирует их для текущего сеанса. **Сбросить изменения** возвращает состояние при открытии редактора. **Отмена** закрывает редактор без применения. Настройки соревнования, seed, ручные перемещения и отдельные файлы защищённой меди не входят в профиль. Для экспорта раздельных файлов под CLI по-прежнему доступно **Сохранить как…**.

**EN.** Open a board and click **Settings…**. Select the save mode above the four tabs and click **Save profile…**. Enter a file name. The default directory is `~/PCB-Assist/profiles/`. Choose a new name if the file exists.

- **This board only** saves active placement, routing, net class and pad escape settings. It accepts a byte-identical board copy even if renamed. Re-saving in KiCad may change the file. Save a template before editing the board if you intend to reuse settings on the next revision.
- **Template for the same layer count** transfers placement pitch and gap, SMD drill overlap checks, track and via dimensions and clearances. Grid 2 includes pass count. Grid 4 includes power and digital clearances. The receiving board retains its via limit, component associations, nets, priorities, grid origin, pad offsets, contact windows and pad escape mode.

Click **Load profile…**, choose a file, review the changes and click **Load**. The file determines the mode. **Apply** activates the settings for this session. **Reset changes** restores the editor's opening state. **Cancel** exits without applying. Race options, search seed, manual moves and external frozen copper files are outside these four tabs. **Save as…** still exports separate CLI files.

## Итоги и карта / Dashboard

**RU.** Откройте плату и нажмите **Итоги и карта…** справа. Для открытого файла KiCad проверяет временную копию. Несохранённые перемещения на экране сюда не входят. После расчёта переключатель **До** открывает анализ исходника, **После** показывает сравнение с результатом. Панель также доступна в итогах мастера и через **История… → Запуски → Итоги…**. Просмотр из истории сохраняет текущую плату в главном окне.

- Сверху показаны длина дорожек, переходные, изгибы, обрывы, ошибки и предупреждения DRC, расхождения со схемой. Вторая строка показывает исходное значение и изменение. «Начало запуска» означает сохранённый исходник, «Вход этапа» — исходные данные конкретного этапа из старого отчёта. Если сравнить не с чем, отображается только результат. Прочерк означает, что показатель недоступен.
- Выберите категорию справа или нажмите кнопку под картой. Фильтр ищет цепи и типы DRC. Нажмите строку или точку для увеличения участка. Колесо меняет масштаб, перетаскивание сдвигает карту, **Вписать** возвращает общий вид. В режиме одного слоя видны геометрические отметки этого слоя. Для диагностик KiCad без указания слоя выберите **Все слои**.
- Под списком два графика показывают конфликтные точки и затронутые цепи. Наведите курсор для чтения конкретного прохода. При соревновании используется журнал выбранного результата. Графики относятся к трассировке до последующей оптимизации.
- Оранжевые отметки показывают узкие дорожки, фиолетовые — возможные обходы через пару переходных, бирюзовые — плотные области. Это поводы для проверки. Карта не меняет медь и не рассчитывает допустимый ток. Красные отметки соответствуют ошибкам KiCad. В списке и на карте доступны только замечания с координатами.

**EN.** Click **Dashboard…** on the right. KiCad checks a temporary copy of the saved PCB. Pending placement edits are excluded. After a run, select **Before** for the input board or **After** for the comparison. The dashboard is also available from the Wizard result and **History… → Runs → Dashboard…**. Viewing history keeps the current board open.

- The top row includes length, vias, bends, opens, DRC errors and warnings, and schematic differences. The second line shows the previous value and delta. **Run input** identifies a saved original. **Stage input** identifies the baseline of a specific step in an older report. Missing baselines leave a result-only view. A dash indicates an unavailable metric.
- Select a category or a button below the map. Filter by net or DRC type. Click a marker or list item to zoom. Scroll to zoom, drag to pan, and use **Fit** to return. A single-layer filter shows matching geometry. Select **All layers** for KiCad diagnostics without layer information.
- Hover over the two charts to inspect conflict points and affected nets for a routing pass. A race uses the selected result's own log. The charts describe routing before any subsequent optimization.
- Orange marks narrow traces, purple marks potential via pair detours and teal marks congested areas. These are geometry estimates for review. The map never edits copper or calculates current limits. Red markers represent KiCad errors. Only diagnostics with coordinates appear on the map and in its list.

## Сборка · № 50, 52 и 55

1. Откройте плату и нажмите **Сборка…** справа. После трассировки сначала выбран результат. Можно переключиться на исходную плату. Экспорт читает сохранённый файл с диска, без несохранённых правок размещения.
2. Оставьте все галочки для полного комплекта или выберите нужные файлы. ZIP включает ровно выбранные документы. Задайте диаметр жала от 0,1 до 3 мм. По умолчанию он равен 0,6 мм.
3. Нажмите **Создать комплект**. В каталоге результатов появляется отдельная папка с датой. Кнопки **Папка**, **PDF** и **Доступ** открывают готовые файлы. При ошибке не используйте частичный комплект.
4. В отчёте **Доступ** проверьте пропущенные позиции, внутренние площадки и тесные места. Свободные направления указаны из восьми возможных. Уменьшение диаметра меняет оценку. Порядок установки и высота корпусов могут изменить реальный доступ.
5. Сверьте PDF и перечень деталей с платой. Нижняя сторона показана со стороны монтажа. Звёздочка относится к пайке выводов детали с другой стороны. Оранжевая метка показывает площадку с номером 1, A1, K или +. Она сама по себе не указывает полярность. Указатель в конце даёт зону поиска.
6. Перед передачей в производство проверьте DRC, артикулы, начало координат и углы на предварительном просмотре сборщика. Подробности в [справочнике](REFERENCE.md#assembly-export). Файлы остаются локальными.

## Assembly · #50, #52 and #55

1. Open **Assembly…** on the right. The saved result is selected when available. Switch to the source board if required. Unsaved placement edits are excluded.
2. Leave all boxes checked or select individual files. The ZIP contains only the selected documents. Set the tip diameter between 0.1 and 3 mm, default 0.6 mm.
3. Click **Export package**. Open **Folder**, **PDF** or **Access** in the dialog. Each export uses a new dated directory under the output folder. Discard incomplete exports after errors.
4. Review omitted footprints, interior pads and constrained approaches in **Access**. Counts indicate clear directions out of eight. Actual reach depends on tip geometry, package height and assembly order.
5. Compare the PDF and parts list with the board. Bottom is viewed from below. An asterisk denotes leads soldered from the opposite face. Orange marks pads labelled 1, A1, K or +. Confirm polarity independently. Use the grid index to find references.
6. Verify DRC, part numbers, origin and rotations in the assembler preview before ordering. See the [reference](REFERENCE.md#assembly-export). All exports stay local.

## Выравнивание длин · № 27

1. Откройте сохранённую разведённую плату или завершите трассировку. Слева нажмите **Выравнивание длин…**. Выберите исходник или результат. Завершите ручные правки перед запуском и выключите режим рамки.
2. Найдите сигналы по имени и отметьте нужные строки. Фильтр сохраняет выбор скрытых строк. Очистите его для сверки всей группы. Заблокированные и защищённые цепи, а также цепи без простого пути недоступны.
3. Для двух и более цепей оставьте **По самой длинной**. Для собственной цели снимите галочку и задайте длину в мм. Допускается одна цепь. Укорочение не предусмотрено.
4. Задайте допуск относительно цели (по умолчанию ±0,05 мм) и минимальный зазор между краями колен меандра (0,20 мм). Помощник учитывает более строгий предел из правил платы. Нажмите **Выровнять на копии**.
5. Сравните столбцы «До» и «После». В **Отчёте** пунктиром показаны заменённые прямые, зелёным — новые участки. Сравните DRC, обрывы и проверку схемы. Прочерк означает отсутствие проверки. **Папка результата** открывает проверенную копию. Если места не хватило хотя бы для одной цепи, результат всей группы отклоняется.

Пример для тестовой разводки Micro 8088 — выделить /QS0 и /QS1, снять автоматический выбор, ввести 22 мм. Это пример проверки геометрии. Электрическую цель задаёт разработчик. Одинаковая длина дорожек на разных слоях с разным числом переходов не гарантирует одинаковой задержки.

## Match lengths · #27

1. Open a saved routed board or finish routing. Click **Match lengths…** on the left. Select the source or result. Finish manual edits and disable regional routing first.
2. Filter by name and check the required signals. Filtering preserves hidden selections. Clear the filter to review the group. Locked, protected or non-simple paths are unavailable.
3. Leave **Match longest** checked for at least two nets. Alternatively enter a manual target in mm for one or more nets. The tool only extends tracks.
4. Set tolerance around the target (default ±0.05 mm) and minimum edge gap between meander legs (0.20 mm). Stricter board limits take precedence. Click **Match on copy**.
5. Compare **Before** and **After**. **Report** shows original straight segments as dashed lines and replacements in green. Review DRC, opens and schematic parity. A dash indicates an unavailable check. **Result folder** opens the verified copy. Failure on any selected net rejects the whole group.

Example on the Micro 8088 test route — select /QS0 and /QS1, uncheck the automatic target and enter 22 mm. This is a geometric test. Choose electrical targets independently. Different layers and via counts can produce unequal delays even with matched track lengths.
