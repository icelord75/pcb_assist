# PCB Assist Video Guide

[План / Roadmap №77–82](ROADMAP.md) · [Оглавление / Chapters](chapters.tsv) · [Вступление / Opening](opening.tsv)

## Русский

Отдельный подпроект для видеоруководства на YouTube. Цель — один монтаж с главами, озвучкой и субтитрами на русском, английском, немецком и упрощённом китайском. Порядок глав и время пока черновые. Готовы локальные русские черновики вступления и главы про мастер.

Из корня репозитория запустите `python3 -B video-guide/export.py`. Скрипт проверяет порядок глав, наличие переводов и пересечения реплик. В новой папке `~/tmp/pcb-assist-video/<время запуска>/` появятся четыре оглавления TXT и четыре файла SRT для первых 45 секунд. Приложение и KiCad запускать не нужно.

Правьте таблицы в UTF-8 с разделителем табуляции. Время задаётся в минутах и секундах. После записи сверяйте реплики с голосом и обновляйте начало каждой главы по монтажу. Перед публикацией проверьте произношение терминов и перевод на слух. Храните видеозаписи, звук и сборки за пределами Nextcloud.

## English

A separate workstream for a chaptered YouTube tutorial with Russian, English, German and Simplified Chinese captions and narration. Timings and translations are drafts. Local Russian previews cover the introduction and the wizard chapter.

Run `python3 -B video-guide/export.py` from the repository root. It checks chapter order, missing translations and cue overlap. Each run creates four TXT chapter lists and four opening SRT files in a new directory under `~/tmp/pcb-assist-video/`. Python alone is sufficient. Edit the UTF-8 tab-separated tables using MM:SS. Align cues to recorded speech and chapter starts to the final cut. Keep recordings and builds outside Nextcloud.

## Монтажный лист / Shot list

| Shot | Материал / Source |
|---|---|
| micro-result | Общий вид Micro 8088, затем крупный план шин / Micro 8088 overview, then zoom in on the buses |
| micro-drc | Показать 0 ошибок, 0 обрывов и 154 предупреждения. Схема не проверялась / Show zero errors, zero opens and 154 warnings. Schematic parity unavailable |
| placement | [iCESIO](../docs/screenshots/placement-icesio.gif) |
| heatmap | [Pro v0.6 RU](../docs/screenshots/channels-ru.png) · [EN](../docs/screenshots/channels-en.png) |
| live | [iCESIO](../docs/screenshots/live-icesio.gif) |
| race | [Pro v0.6](../docs/screenshots/seed-ranking-pro.png) |
| micro-metrics | [Micro 8088 · 142 прохода / passes · 399 vias · 12 064,30 mm](../docs/REGRESSION.md) |
| wizard | [Мастер](../docs/screenshots/wizard-ru.png) · [Wizard](../docs/screenshots/wizard-en.png) |

Подписывать каждую плату при смене кадра. Для Micro 8088 подготовить новую запись и проверить условия использования материалов перед публикацией. Для каждого языка проверить длину строк и переносы.

Label each board when switching shots. Capture Micro 8088 separately and check reuse terms before publishing. Review subtitle wrapping for each language.

## 32:00 · Помощник по пайке / Soldering assistant

Открыть [учебную плату](../soldering/solder.html) с диска, показать зум и переход к следующей детали, отметить пайку и перезагрузить страницу. Затем в PCB Assist экспортировать автономный HTML и открыть его без подключения к сети. Для записи использовать чистый профиль браузера.

Open the [sample board](../soldering/solder.html) locally, zoom in, advance to the next part, mark it fitted and reload. Export a standalone HTML file from PCB Assist and open it offline. Record with a fresh browser profile.

## №77–78 · Первая плата с мастером / First board with the wizard

Нужны зависимости настольного приложения из [руководства](../docs/GUI.md). Проверено на Linux с KiCad 10. Из корня репозитория выполните одну из команд.

Use the [desktop dependencies](../docs/GUI.md#english). Tested on Linux with KiCad 10. Run from the repository root.

```bash
python3 -B video-guide/demo.py
python3 -B video-guide/demo.py --record --out "$HOME/tmp/pcb-assist-video/my-take"
python3 -B video-guide/demo.py --replay "$HOME/tmp/pcb-assist-video/my-take/actions.json" --lang EN
python3 -B video-guide/demo.py --headless --capture --delay 0
```

**Демо.** Каждый запуск открывает новую копию «Делитель · дуги и вырез». В этом примере C1 находится за контуром. В обычном делителе C1 уже стоит внутри платы, поэтому защищён от перемещения. Сценарий [wizard.json](wizard.json) ждёт окончания анализа, запускает расстановку и трассировку, ждёт переноса результата и проверки мастера, показывает «До» и «После» и открывает HTML-отчёт. Дождитесь браузера и закройте окно демо. Не меняйте параметры во время автоматического прохода.

**Запись.** Укажите новую папку. Нажмите «Мастер», оставьте DIY и расстановку по профилю, включите «Функциональные узлы», выберите один вариант и нажмите «Запустить на копии». После проверки нажмите «К плате», «До», «После» и «HTML-отчёт». Это последнее действие сохраняет запись. Преждевременный выход завершает сеанс без готовой записи.

Записываются кнопки этого маршрута, режим новичка, профиль, задача, цель, функциональные узлы и автосетка. Ввод текста, отдельные редакторы, выбор завода и действия в браузере не записываются. Повтор использует идентификаторы виджетов и выбранные значения. Пауза `--delay` задаёт время показа уже готового окна. На ожидание каждого шага отведено до `--timeout` секунд (по умолчанию 180).

**Результат.** Путь выводится в терминал. В папке находятся `source-copy/`, `runs/`, `actions.json` и `summary.json` с хешами, проверками и путём к отчёту. `--capture` сохраняет ключевые кадры автоматического повтора и координаты подсветки. `--headless` проверяет файл отчёта без открытия браузера. Завершение сценария не означает, что все замечания устранены. Проверьте `drc` и отчёт.

**Demo.** Each run opens a fresh copy of “Divider · arcs and cutout”. C1 starts outside the outline so placement can move it. The [script](wizard.json) waits for analysis, placement, routing, publication and wizard review. It compares Before and After, then opens the current HTML report. Let playback finish before closing the window.

**Recording.** Choose a new output directory. Open Wizard, keep DIY and placement by profile, enable Functional blocks, select a single run and click Run on copy. Wait for the audit. Click Back to board, Before, After and finally HTML report to save the recording. Closing early leaves the session incomplete.

The recorder handles these buttons, beginner mode, preset, task, goal, functional blocks and auto grid. Free text, vendor selection, other dialogs and browser actions are outside its scope. Replay uses widget IDs and values. The presentation delay starts after readiness. Each automatic step has a timeout of 180 seconds by default.

**Output.** The console prints the run directory. See `source-copy/`, `runs/`, `actions.json` and `summary.json` for hashes, results and the report path. Use `--capture` for automatic playback stills and widget bounds. Headless runs check the HTML file without launching a browser. Inspect the actual DRC results separately.

### Русская озвучка / Russian narration

[Вступление](opening-ru.tsv) и [глава о мастере](wizard-ru.tsv) содержат отдельные поля для обычных субтитров и произношения. В тексте диктора ставьте U+0301 после ударной гласной, сохраняйте «ё», числа произносите словами. Утверждённый русский голос канала используется только в локальной сборке. Голосовые профили, адреса, аудио и результаты прогонов в Git не включаются. Перед публикацией просмотрите кадры на наличие локальных путей.

The Russian cue sheets separate captions from stress-marked speech. Timings are relative to each clip. Keep voice profiles, server settings, audio and session files outside Git. Check screenshots for local paths before publishing.
