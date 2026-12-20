# PCB Assist Video Guide

**[YouTube · Плейлист / Playlist](https://www.youtube.com/playlist?list=PLPI3tn-B4AdE)** · [Русский](https://youtu.be/7cOzL9xGvRI) · [English](https://youtu.be/qaHU3awlMLg) · [Deutsch](https://youtu.be/5PxOMhJqsL0) · [简体中文](https://youtu.be/lwwNzAFbDik)

[План / Roadmap №77–82](ROADMAP.md) · [Оглавление / Chapters](chapters.tsv) · [Вступление / Opening](opening.tsv)

## Русский

В каждой из четырёх версий 18 глав общей длительностью 41 минута. Интерфейс, озвучка и субтитры соответствуют выбранному языку. [Сборка и проверка ↓](#build)

Из корня репозитория запустите `python3 -B video-guide/export.py`. Скрипт проверяет порядок глав, наличие переводов и пересечения реплик. В новой папке `~/tmp/pcb-assist-video/<время запуска>/` появятся четыре оглавления TXT и четыре файла SRT для первых 45 секунд. Приложение и KiCad запускать не нужно.

Правьте таблицы в UTF-8 с разделителем табуляции. Время задаётся в минутах и секундах. После записи сверяйте реплики с голосом и обновляйте начало каждой главы по монтажу. Перед публикацией проверьте произношение терминов и перевод на слух. Храните видеозаписи, звук и сборки за пределами Nextcloud.

## English

Each of the four versions runs for 41 minutes and includes 18 chapters. Choose a language above for matching interface text, narration and subtitles. [Build and verify ↓](#build)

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

## 35:00 · Помощник по пайке / Soldering assistant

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

<a id="build"></a>
## №79–80 · Сборка и проверка / Build and verify

[Монтаж](cut.tsv) задаёт порядок клипов и названия глав. Для каждой строки нужен файл `<chapter>-ru.tsv` с таймкодами от начала клипа и уникальными идентификаторами `shot`. В [переводах](translations.tsv) по одной строке на идентификатор. Время начала глав считает сборщик по кадрам. Время из плана полного выпуска сюда не переносится.

[The cut list](cut.tsv) defines clip order and chapter titles. Each entry needs a `<chapter>-ru.tsv` sheet with chapter-relative timestamps and unique shot IDs. Supply one [translation row](translations.tsv) per shot. Chapter starts come from actual frame counts. The full guide's estimated timestamps are independent.

**Входные файлы / Inputs** · Python 3.10+, FFmpeg (libx264, AAC, FLAC), ffprobe. Видео без вшитых титров, 16∶9, 24 кадра/с. Подготовьте проверенные WAV с одним дублем на файл. / Use caption-free 16∶9 video at 24 fps and one reviewed WAV per take.

```text
source/intro-visual.mp4
source/pictures.mp4
audio/ru/micro-result.wav
audio/en/micro-result.wav
audio/de/micro-result.wav
audio/zh-Hans/micro-result.wav
… <language>/<shot>.wav
```

```bash
python3 -B video-guide/test_assemble.py
work="$HOME/tmp/pcb-assist-video"
python3 -B video-guide/assemble.py "$work/source" "$work/audio" "$work/full"
python3 -B video-guide/assemble.py "$work/source" "$work/audio" "$work/wizard" --chapter wizard
```

Указывайте новую выходную папку. В `PCB-Assist.mkv` четыре звуковые дорожки и четыре отключаемых дорожки субтитров. Переключайте звук и субтитры отдельно. В MP4 каждого языка своё оглавление и один комплект звука и субтитров. Запись экрана общая. Файлы SRT и TXT можно использовать отдельно. Сборщик проверяет метаданные глав, извлекает субтитры для сравнения и сверяет звук MKV с миксом побайтно. При нехватке времени речь ускоряется максимум на 15 %. Более длинный дубль нужно перезаписать. Успешную сборку завершает запись `timeline.json` с интервалами речи, титров и коэффициентами темпа.

Choose a fresh destination. In `PCB-Assist.mkv`, select audio and subtitles independently. Each MP4 has localized chapters, audio and selectable captions over the same screen recording. SRT and TXT are also exported. The builder checks chapters, extracts and compares captions, and verifies lossless MKV audio against the mix. Speech can speed up by at most 15%. Re-record longer takes. The last file written on success is `timeline.json`, with speech and caption intervals and tempo factors.

### Обратная проверка / Local transcription

Для проверки установите в отдельном окружении `sherpa-onnx`, `numpy` и `pypinyin`. Поместите `model.int8.onnx` и `tokens.txt` из [SenseVoice](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17) в папку моделей. Для остальных языков нужны `small-encoder.int8.onnx`, `small-decoder.int8.onnx` и `small-tokens.txt` из [Whisper Small](https://huggingface.co/csukuangfj/sherpa-onnx-whisper-small).

Install `sherpa-onnx`, `numpy` and `pypinyin` in an isolated environment. Put the SenseVoice files listed above in the model directory. Add the three Whisper Small files for the optional RU, EN and DE checks.

```bash
python3 -B video-guide/transcribe.py "$work/full" "$work/models"
python3 -B video-guide/review_zh.py "$work/full"
# Optional
for lang in ru en de; do
  python3 -B video-guide/transcribe.py "$work/full" "$work/models" --lang "$lang"
done
```

Откройте `review-zh.html` рядом с `zh-Hans.mp4`. Можно прослушать отдельные реплики и сверить текст с результатом распознавания из MKV. Различия в иероглифах с одинаковым произношением отмечены отдельно. Перед публикацией проверьте произношение с носителем языка.

Keep `review-zh.html` next to `zh-Hans.mp4`. Play individual lines and compare the script with transcription from the MKV. The report flags homophones separately. Have a native speaker review pronunciation before publication.

### Локализованный видеоряд / Localized picture tracks

Для монтажа с реальным интерфейсом запишите делитель на четырёх языках. Съёмка использует копии и отдельные настройки. В обычном окне боковые панели прокручиваются, а при захвате раскрываются полностью. Нужны Pillow, DejaVu Sans и Noto Sans CJK. В каталоге `source` должны лежать утверждённые `intro-visual.mp4` (1280 × 720, 24 кадра/с) и `report.png` (1600 × 950 с выделенной цепью делителя). Храните исходники вне Git.

Capture the real divider workflow with isolated settings and copies in each language. Capture mode expands both side panels. Install Pillow, DejaVu Sans and Noto Sans CJK. Supply the approved 1280 × 720 opening at 24 fps and the 1600 × 950 divider report screenshot with a net selected. Keep media outside Git.

```bash
for lang in RU EN DE ZH; do
  python3 -B video-guide/demo.py --headless --capture --delay 0 --lang "$lang" --out "$work/takes/$lang"
done
python3 -B video-guide/catalog_capture.py "$work/takes"
python3 -B video-guide/local_cut.py "$work/takes" "$work/source/intro-visual.mp4" "$work/source/report.png" "$work/full" "$work/localized"
```

[Подписи кадров](screens.tsv) привязаны к этому выпуску. Для пересборки одного языка добавьте `--lang zh-Hans`, `--lang de`, `--lang ru` или `--lang en` и задайте новый выходной каталог. Проверьте кадрирование при смене темы, размеров окна или исходного монтажа. Скрипт проверяет длительность, главы и контрольные суммы звука и субтитров относительно первой сборки.

[Screen labels](screens.tsv) and crops are cut-specific. Add `--lang zh-Hans`, `--lang de`, `--lang ru` or `--lang en` to render one version into a fresh directory. Review crops after changing the theme, window size or source material. The renderer checks duration, chapters and audio and subtitle stream hashes against the original build.

### Проверка озвучки · Voice-over review

Страница `review-zh.html`, созданная скриптом `review_zh.py`, поддерживает RU, EN, DE и упрощённый китайский. Положите рядом `zh-Hans.mp4` и нажмите метку времени для прослушивания. Переключатель меняет подписи и подсказки. Исходная реплика, её русский смысл и результат распознавания остаются без перевода.

The `review-zh.html` page generated by `review_zh.py` supports RU, EN, DE and Simplified Chinese. Keep `zh-Hans.mp4` beside it and click a timestamp to play the line. Switching languages changes the controls and instructions while preserving the original script, Russian scene summaries and ASR output.

### №82 · [Трейлер / Trailer](trailer.tsv)

Отдельный монтаж на 90 секунд. Времена в таблице относятся к видеоряду. Для публикации используйте соответствующий SRT с точными интервалами речи. Звуковая дорожка содержит оригинальную инструментальную музыку и голос канала. Первые 59 секунд собраны из интервалов 00:00–00:31, 00:37–00:45 и 02:25–02:45 локализованного выпуска. Далее идут вращение Pro v0.6, профиль производства, пайка и ссылка на проект. Оранжевые корпуса в 3D условные.

Standalone 90-second cut. The cue sheet uses picture timings. Use the matching SRT for speech timing. Each mix combines an original instrumental score and channel narration. The first 59 seconds use 00:00–00:31, 00:37–00:45 and 02:25–02:45 of the localized guide. The final sequence shows Pro v0.6 rotating, a fabrication profile, soldering and the project URL. Orange 3D bodies are placeholders.

### 00:45–01:30 · Micro 8088 и проверка в KiCad / Micro 8088 and KiCad checks

[Монтажный лист / Cue sheet](micro8088.tsv) · [Sergey Kiselev · Micro 8088](https://github.com/skiselev/micro_8088/tree/adba7716086756a982420d3925c818f4771ae8de/KiCad) · [Прогон / Run](../docs/REGRESSION.md)

Время в монтажном листе отсчитывается от начала отдельной главы. На экране показана повторная трассировка копии в Grid 2, seed 7. Метрики взяты из прогона с фиксированным расположением деталей. Видеоряд использует слои SVG, выгруженные из KiCad, и данные отчёта DRC. На 00:30 видны стык RR2 и RR3 и край нижней шелкографии. Проверка проведена на копиях в KiCad CLI 10.0.9. Имена файлов в командах относительные.

Cue times start at zero for this standalone chapter. The board is a rerouted copy using Grid 2, seed 7, fixed placement. The picture combines actual KiCad SVG layers with DRC data. At 00:30 the view zooms in on RR2 and RR3 and the back silkscreen at the board edge. Run these commands in each snapshot folder with KiCad CLI 10.0.9.

```bash
kicad-cli pcb drc --format json -o stored.json 8088-FE2010A-SBC.kicad_pcb
kicad-cli pcb drc --refill-zones --format json -o drc.json 8088-FE2010A-SBC.kicad_pcb
```

| Копия / Snapshot | Ошибки с сохранёнными заливками / Stored | После перезаливки / Refilled | Обрывы / Opens |
|---|---:|---:|---:|
| Исходная / Input | 502 | 8 | 0 |
| Результат / Routed | 0 | 0 | 0 |

KiCad предупреждает о преобразовании устаревших заливок на исходной плате. Из 502 сообщений об ошибках 499 относятся к зазорам. Сравнивайте проверки с одинаковым режимом заливки. В результате 154 предупреждения — 70 для библиотеки `my_components`, 1 для `OSHW-logo`, 70 по зазорам шелкографии и 13 по границе платы. Библиотеки зависят от настроек KiCad. Сверка со схемой старого формата `.sch` не проводилась.

KiCad warns that it converts legacy fills on the input board. Of the 502 reported errors, 499 concern clearances. Compare snapshots with the same zone settings. The routed board has 154 warnings here. Missing libraries account for 70 references to `my_components` and one to `OSHW-logo`. The remaining 70 silkscreen spacing and 13 board-edge warnings concern artwork. Library warnings depend on the local setup. The legacy `.sch` schematic was not cross-checked.

### 01:30–02:30 · Что умеет PCB Assist / What PCB Assist does

[Монтажный лист / Cue sheet](overview.tsv) · 01:00 · 1920 × 1080 · 24 fps

Таймкоды относятся к отдельному ролику. Мастер, просмотр цепей и пайка показаны на учебном делителе. Для более плотной компоновки использована Pro v0.6. Перед пересъёмкой не меняйте исходную плату. Экспортируйте отчёт и геометрию на копии.

Times are relative to the standalone clip. The wizard, net viewer and soldering guide use the demo divider. Pro v0.6 illustrates denser layouts. Export reports and geometry from a copy when recording new footage.

| Время / Time | Кадр | Shot |
|---|---|---|
| 00:00 | Выбор задачи и запуск на копии | Select a wizard task and run on a copy |
| 00:07 | [Питание, USB, аналоговые и цифровые цепи](../docs/screenshots/blocks-en.png) | Highlight power, USB, analog and digital blocks |
| 00:15 | [Оценка загруженности](../docs/screenshots/channels-en.png), пик 147 % | Estimated channel demand peaks at 147% |
| 00:22 | [Сравнение двух запусков](../docs/screenshots/seed-ranking-pro.png). У seed 42 на 11 переходов меньше, у seed 7 дорожки короче на 17 мм | Two runs. Seed 42 saves 11 vias, seed 7 saves 17 mm of track |
| 00:30 | [Плотность тока](../docs/screenshots/current-en.png) и [направление тока](../docs/screenshots/flow.gif) при нагрузке 100 мА | Current density and illustrative flow direction for a 100 mA load |
| 00:37 | Вращение платы и разрез переходного отверстия GND. Оранжевые корпуса условные, стек расчётный | Rotate the board and section a ground via. Orange bodies are placeholders. The stack is estimated |
| 00:45 | В HTML-отчёте последовательно выбрать /VIN и /MID | Select /VIN and /MID in the offline report |
| 00:53 | Профиль производства и подсветка R1, R2, C1 | Fabrication profile and soldering R1, R2, C1 |

Загруженность оценивается до разводки. Карта тока относится к заданной нагрузке и не показывает температуру. Числа в сравнении относятся к двум конкретным запускам. Для других плат победитель может отличаться.

Congestion is estimated before routing. The current map uses the specified load and does not predict temperature. The comparison applies to these two runs. A different board can favour a different seed.

## 02:30–03:30 · Установка и запуск / Installation and first launch

[Монтажный лист / Cue sheet](install.tsv) · 01:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

[Пакеты v0.1.0 / Release files](https://github.com/icelord75/pcb_assist/releases/tag/v0.1.0) · [Windows](../docs/WINDOWS.md) · [Linux](../docs/GUI.md)

| Время / Time | Кадр | Shot |
|---|---|---|
| 00:00 | Установить KiCad 10, выбрать пакет своей ОС | Install KiCad 10 and choose the package for your OS |
| 00:08 | Windows x64, выбрать KiCad 10 - PCB Editor plugin | Select the optional KiCad plugin in the Windows x64 installer |
| 00:17 | Для переносимой версии распаковать весь ZIP и запустить `PCB Assist.exe` | For portable use, extract the entire ZIP and run `PCB Assist.exe` |
| 00:25 | Linux, в распакованной папке выполнить `python3 -B tools/install.py` | Run `python3 -B tools/install.py` from the extracted Linux folder |
| 00:34 | Проверить зависимости и запустить `~/.local/bin/pcb-assist` без sudo | Check dependencies and run `~/.local/bin/pcb-assist` without sudo |
| 00:43 | Перезапустить редактор плат, сохранить плату, вызвать плагин | Restart PCB Editor, save the board and choose Tools → External Plugins → PCB Assist |
| 00:52 | Открыть файл `.kicad_pcb` и запустить мастер | Open a `.kicad_pcb` file and launch the wizard |

Оба пакета Windows не подписаны. Выбор пакета и установка показаны схематично. Кадры меню KiCad взяты из проверки на Windows 11. В Linux запущен пакет v0.1.0 в отдельном профиле. В релизе доступны RU и EN. Последняя сцена показывает мастер из `main` на четырёх языках.

Both Windows packages are unsigned. Package selection and installation are illustrated. The KiCad menu comes from the Windows 11 test. The Linux capture uses v0.1.0 in an isolated profile. The release supports RU and EN. The final scene shows the four-language wizard from `main`.

## 06:00–09:00 · Расстановка и повороты / Placement and rotation

[Монтажный лист / Cue sheet](placement.tsv) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

[Учебная плата / Training board](../examples/contours/divider.kicad_pcb) · [Профиль / Placement profile](../examples/contours/profile.json) · [Инструкция / GUI guide](../docs/GUI.md)

| Время / Time | Действие | Action |
|---|---|---|
| 00:00 | Открыть исходный делитель без дорожек и переходных | Open the original divider without tracks or vias |
| 00:15 | Включить «Правку», найти R1 | Enable Edit and locate R1 |
| 00:30 | Перетащить R1 из (110, 54) в (112, 58) мм | Drag R1 from (110, 54) to (112, 58) mm |
| 00:45 | Правой кнопкой выбрать ↷ 90° | Right-click and choose ↷ 90° |
| 01:00 | Сверить угол 270° и счётчик изменённых деталей | Check the 270° orientation and edited part count |
| 01:15 | Зафиксировать R1 и найти жёлтый замок | Lock R1 and locate the yellow padlock |
| 01:30 | Снять свой замок на R1 и проверить защиту J1 | Unlock R1 and inspect the profile lock on J1 |
| 01:45 | Сбросить правку R1 перед автоматическим запуском | Reset R1 before automatic placement |
| 02:00 | Найти C1 вне контура и пару C1.1 → J1.1 | Locate C1 outside the outline and the C1.1 → J1.1 pair |
| 02:15 | Сравнить расположение площадки 1 при четырёх углах | Compare pad 1 at the four allowed angles |
| 02:30 | Включить расстановку, повороты и проверку выходов. Отключить трассировку | Enable placement, rotations and pad escape checks. Disable routing |
| 02:45 | Сверить положение C1, расстояние между площадками и результат KiCad | Inspect C1, pad distance and the KiCad result |

В четырёх запусках на копиях платы J1 остался в (102, 54) мм. C1 переместился из (124, 60) в (104,9, 53,2) мм с поворотом на 90°. Между центрами C1.1 и J1.1 получилось 2,90 мм. KiCad показал 5 открытых соединений, 0 нарушений и 0 расхождений со схемой. Для изготовления ещё нужна трассировка. Линия между площадками и рисунок четырёх углов добавлены при монтаже.

In all four runs on copies, J1 stayed at (102, 54) mm. C1 moved from (124, 60) to (104.9, 53.2) mm at 90°. The C1.1 to J1.1 centre distance was 2.90 mm. KiCad reported 5 open connections, 0 violations and 0 schematic discrepancies. Routing is still required before fabrication. The pad link and the four orientations are illustrations added during editing.

## 09:00–11:00 · Тепловая карта загруженности / Routing congestion heatmap

[Монтажный лист / Cue sheet](heatmap.tsv) · 02:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

[Карта в мастере / Wizard map](../docs/GUI.md#карта-и-автосетка--map-and-auto-grid) · [Расчёт / Calculation](../src/congestion.py)

| Время / Time | Действие | Action |
|---|---|---|
| 00:00 | Открыть «Мастер → Карта…» на копии Pro v0.6 | Open Wizard → Map… on a copy of Pro v0.6 |
| 00:15 | Прочитать шкалу загрузки каналов | Read the channel demand scale |
| 00:30 | Выбрать первую строку списка и найти белую рамку возле J3 | Select the top row and locate the white frame near J3 |
| 00:45 | Сравнить расчётную потребность и доступное место | Compare projected demand with available space |
| 01:00 | Перейти в соседнюю ячейку и сравнить вклад цепей | Select the adjacent cell and compare the leading nets |
| 01:15 | Переключиться с загрузки каналов на плотность сверху | Switch from channel demand to top density |
| 01:30 | Сравнить одну точку сверху и снизу в одинаковой ориентации | Compare the two faces at the same point, both viewed from above |
| 01:45 | Сопоставить прогноз с проверкой уже разведённой платы | Compare the forecast with KiCad checks on the existing layout |

В примере 987 ячеек с шагом 1,4 мм. В пяти из них расчётная потребность достигла или превысила доступную ёмкость. В двух соседних ячейках у J3 получилось 147 % и 119 %. В отдельной точке X = −5,54 мм, Y = −7,82 мм габариты компонентов занимают 100 % площади сверху и 78 % снизу. Прогноз помогает выбрать места для осмотра. Фактическую связность и соблюдение правил проверяет KiCad.

The example has 987 cells on a 1.4 mm grid. Five reach or exceed estimated capacity. Two adjacent cells near J3 show 147% and 119% demand. At a different point, X = −5.54 mm and Y = −7.82 mm, component bounding boxes cover 100% of the top and 78% of the bottom. Use the forecast to select areas to inspect. Check actual connectivity and design rules in KiCad.

Копию Pro v0.6 проверили с перезаливкой зон и сверкой схемы без повторной трассировки. Ошибок, обрывов и расхождений нет. Одно предупреждение касается отличия посадочного места J1 от библиотечного DIP-28_W15.24mm.

The Pro v0.6 copy was checked with zone refill and schematic parity, without rerouting. KiCad reported zero errors, opens or schematic discrepancies. One warning flags a difference between J1 and the library footprint DIP-28_W15.24mm.

## 11:00–14:00 · Два и четыре слоя / Two and four layers

[Монтажный лист / Cue sheet](layers.tsv) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

[Grid 2](../src/grid2.py) · [Grid 4](../src/grid.py) · [Интерфейс / Interface](../docs/GUI.md)

| Время / Time | Действие | Action |
|---|---|---|
| 00:00 | Открыть сохранённую плату и проверить выбранный режим | Open a saved board and check the detected mode |
| 00:15 | Найти Grid 2 на iCESIO и выбрать верхний слой | Find Grid 2 on iCESIO and select the top layer |
| 00:30 | Посмотреть на плату снизу и вернуться к виду «Все слои» | Inspect the mirrored bottom view and return to All layers |
| 00:45 | Проследить переход MCLR между F.Cu и B.Cu | Follow MCLR through a via from F.Cu to B.Cu |
| 01:00 | Сверить ширину дорожки и зазор | Check trace width and clearance |
| 01:15 | Сравнить внешний диаметр перехода со сверлом | Compare the via outside diameter with the drill size |
| 01:30 | Открыть Pro v0.6 и найти два внутренних слоя | Open Pro v0.6 and identify the two inner layers |
| 01:45 | Проверить заливку GND на In1.Cu в KiCad | Check the GND fill on In1.Cu in KiCad |
| 02:00 | Сравнить дорожки на F.Cu, In2.Cu и B.Cu | Compare traces on F.Cu, In2.Cu and B.Cu |
| 02:15 | Найти «Трассировка» и «Переразвести копию» | Locate Route and Reroute a copy |
| 02:30 | Сравнить закреплённую медь, включая пару USB | Compare locked copper, including the USB pair |
| 02:45 | Отдельно проверить обрывы, DRC и соответствие схеме | Check opens, DRC and schematic parity separately |

В файле `routing-rules.json` для iCESIO в разделе `effective` указаны ширина дорожки 0,10 мм, зазор 0,20 мм, диаметр перехода 0,50 мм и сверло 0,20 мм. Подбирайте эти значения по правилам своего проекта. В показанном режиме Grid 4 слой In1.Cu отведён под землю. Кадр с заливкой получен из KiCad. Для сравнения закреплённой меди показан фрагмент по координатам из файлов платы. Все 222 закреплённых элемента сохранили геометрию.

The iCESIO run records a 0.10 mm trace width, 0.20 mm clearance, 0.50 mm via diameter and 0.20 mm drill under `effective` in `routing-rules.json`. Use your own project's rules when setting these values. The Grid 4 configuration shown reserves In1.Cu for ground. The fill view comes from KiCad. The locked copper detail uses coordinates from the board files. All 222 locked items retained their geometry.

| Сохранённый прогон / Saved run | Обрывы / Opens | Ошибки DRC / Errors | Предупреждения / Warnings | Расхождения со схемой / Schematic discrepancies |
|---|---:|---:|---:|---:|
| iCESIO · seed 7 | 0 | 224 | 53 | 236 |
| Pro v0.6 · seed 42 | 0 | 0 | 1 | 0 |

Для съёмки использованы копии готовых результатов. Повторили проверку в KiCad с перезаливкой зон и сверкой схемы без новой трассировки. У iCESIO 199 ошибок относятся к паяльной маске, 22 к зазорам, две к расстоянию от меди до края и одна к пересечению зон. У Pro предупреждение касается отличия J1 от библиотечного посадочного места. По двум разным проектам нельзя судить о преимуществе одного числа слоёв над другим.

The chapter uses copies of saved results. We reran KiCad checks with zone refill and schematic parity without rerouting. iCESIO has 199 solder mask bridge errors, 22 clearance errors, two copper-to-edge violations and one zone intersection. The Pro warning concerns a J1 library footprint mismatch. These are different designs, so the counts cannot establish which layer count performs better.

## 14:00–17:00 · 3D, разрез платы и 6/8 слоёв / 3D, board cross-section and 6/8 layers

[Монтажный лист / Cue sheet](depth.tsv) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

[Просмотрщик / Viewer](../src/viewer3d.py) · [Разрез / Section](../src/board3d.py) · [Карта слоёв / Layer map](../src/multilayer.py)

| Время / Time | Действие | Action |
|---|---|---|
| 00:00 | Открыть 3D на Pro v0.6, повернуть плату и приблизить J2 | Open Pro v0.6 in 3D, rotate the board and zoom in on J2 |
| 00:15 | Скрыть и вернуть оранжевые корпуса, сверить список справа | Toggle orange placeholders and check the list on the right |
| 00:30 | Открыть «Корпус» и задать учебную стойку | Open Enclosure and define an example post |
| 00:45 | В режиме «Столкновения» выбрать строку J2 и стойки № 1 | In Collisions select the entry for J2 and post 1 |
| 01:00 | Открыть разрез без перехода и найти четыре слоя меди | Open the section without a via and locate four copper layers |
| 01:15 | Выбрать первый переход GND и сверить диаметры | Select the first GND via and check both diameters |
| 01:30 | Приблизить стенку отверстия и разобрать условную металлизацию | Zoom in on the barrel and identify the assumed plating |
| 01:45 | Найти пометку о шаблоне стека | Identify the estimated stack label |
| 02:00 | Найти слои земли на OpenFC Lite Mini | Locate the ground planes on OpenFC Lite Mini |
| 02:15 | Сравнить GND и зоны на In6.Cu у Zest | Compare GND planes with the zones on In6.Cu on Zest |
| 02:30 | Сопоставить четыре доступных слоя на каждой плате | Compare the four available routing layers on each board |
| 02:45 | Сверить обрывы, ошибки и предупреждения KiCad | Review opens, errors and warnings in KiCad |

### Условия съёмки / Capture setup

**Pro v0.6.** Загрузились 137 моделей. Для J4, J6, JP1, JP2, TP1 и U1 показаны условные корпуса. Учебная стойка на стороне F занимает прямоугольник от (6, −46) до (9, −43) мм при Z = 0. Её добавили только в окне просмотра для демонстрации пересечения с J2. Другие строки списка, включая пересечения модели J1, требуют отдельной сверки с реальной сборкой.

**Pro v0.6.** The viewer loaded 137 models and used placeholders for J4, J6, JP1, JP2, TP1 and U1. The demonstration post on side F spans (6, −46) to (9, −43) mm at Z = 0. It was added in the viewer only to show a collision with J2. Other entries, including model crossings involving J1, need separate checks against the physical assembly.

**Разрез.** В файле нет явного стека. Шаблон даёт 1,60 мм без маски, включая четыре слоя меди по 35 мкм. Сквозной переход GND в точке (−14,60, −33,00) мм имеет площадку Ø0,45 мм и сверление Ø0,20 мм. Стенка 25 мкм условна. Толщины, материалы и металлизацию уточняют у производителя.

**Section.** The file has no explicit stack. The estimate is 1.60 mm excluding mask, including four 35 µm copper layers. The GND through via at (−14.60, −33.00) mm has a 0.45 mm pad and a 0.20 mm drill. The drawing assumes 25 µm plating. Confirm thicknesses, materials and plating with the fabricator.

### Проверка копий / Checks on copies

| Проект / Project | Слои трассировки / Routing layers | GND | Другие зоны / Other zones | Обрывы / Opens | Ошибки / Errors | Предупреждения / Warnings |
|---|---|---|---|---:|---:|---:|
| [OpenFC Lite Mini](https://github.com/OpenDrone-hw/OpenFC-Lite-Mini/tree/ac645d25b5395089878845c6c40ed2e4f47457b4) | F.Cu, In2.Cu, In3.Cu, B.Cu | In1.Cu, In4.Cu | — | 0 | 2 | 57 |
| [Zest](https://github.com/BerkeleyLab/Zest/tree/abbbb3610970ca570d49cd2b61e20887058db8e5) | F.Cu, In2.Cu, In4.Cu, B.Cu | In1.Cu, In3.Cu, In5.Cu | In6.Cu · 9 цепей / nets | 0 | 2 | 325 |

Карты в ролике построены по результатам `multilayer.inspect`, виды меди экспортированы из KiCad. Проверены копии исходных разводок из регрессионного набора в KiCad 10.0.9 с перезаливкой зон без перетрассировки и сверки со схемой. У OpenFC обнаружены нарушения `hole_clearance` и `clearance`, у Zest два случая `courtyards_overlap`.

The video maps use `multilayer.inspect` results and copper views exported from KiCad. KiCad 10.0.9 checked copies of the original regression layouts with zone refill, without rerouting or schematic parity checks. OpenFC reported one `hole_clearance` and one `clearance` violation. Zest reported two `courtyards_overlap` violations.

## 17:00–20:00 · Соревнование seed на нескольких ядрах / Parallel seed race

[Монтажный лист / Cue sheet](race.tsv) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

[Делитель с вырезом / Divider with cutout](../examples/contours/) · [Настройка / Setup](../docs/GUI.md#соревнование-seed-и-параллельная-трассировка) · [Отбор / Scoring](../src/seed_race.py)

| Время / Time | Действие | Action |
|---|---|---|
| 00:00 | Сравнить три разводки одной платы | Compare three routes on the same layout |
| 00:15 | Открыть «Делитель · дуги и вырез» со схемой и нажать «Соревнование» | Open Divider · arcs and cutout with its schematic and click Seed race |
| 00:30 | Ввести 7, 42, 61 | Enter 7, 42, 61 |
| 00:45 | Установить два параллельных процесса | Set two parallel workers |
| 01:00 | Сравнить цели и выбрать «Баланс» | Compare goals and select Balanced |
| 01:15 | Включить расстановку, повороты, проверку выходов и трассировку. Запустить расчёт | Enable placement, rotations, pad escape checks and routing. Click Start |
| 01:30 | В таблице проследить, как освобождается место для seed 61 | Watch a worker become available for seed 61 |
| 01:45 | Проверить обрывы, DRC и соответствие схеме | Check opens, DRC and schematic parity |
| 02:00 | Сравнить длину и изгибы у 61 и 7 | Compare length and bends for 61 and 7 |
| 02:15 | Разобрать расчёт итоговой оценки | Work through the scoring calculation |
| 02:30 | Сопоставить баланс и минимум переходов на Pro v0.6 | Compare Balanced with Fewest vias on Pro v0.6 |
| 02:45 | Открыть папку попытки двойным щелчком и найти отчёт | Double-click a row to locate the trial report |

### Делитель / Divider

Во всех четырёх запусках с разными языками интерфейса расстановка выполнялась один раз на группу. Оптимизация меди отключена. У делителя с вырезом C1 переместился на расстояние 2,90 мм от J1 по центрам первых площадок. В другом примере `examples/divider` C1 остался на месте в 14,522 мм при лимите 4 мм, и проверка остановила запуск до соревнования.

In each of the four localized runs the program placed components once for the group. Copper optimization was off. On the cutout board C1 moved to a pad-to-pad distance of 2.90 mm from J1, measured between pad 1 centers. In the separate `examples/divider` demo C1 stayed 14.522 mm away against a 4 mm limit, so the placement check stopped that run before the race.

| Seed | Длина / Length (mm) | Переходы / Vias | Изгибы / Bends | Баланс / Balanced |
|---:|---:|---:|---:|---:|
| 7 | 31.06 | 1 | 18 | 0.953112 |
| 61 | 30.18 | 1 | 20 | 0.974771 |
| 42 | 30.51 | 1 | 26 | 1.072117 |

Все три варианта прошли проверку KiCad без обрывов, ошибок, предупреждений и расхождений со схемой. Для каждой метрики программа делит значение на среднее среди допущенных вариантов. Итоговая оценка равна среднему трёх отношений. Нулевая метрика у всех даёт нулевой вклад. Меньше — лучше. Seed 61 выигрывает по длине, seed 7 по балансу. В кадре числа округлены после расчёта.

All three variants passed KiCad checks with no opens, errors, warnings or schematic discrepancies. Each metric is divided by its mean across eligible variants. The score is the average of the three ratios. A metric that is zero for all contributes zero. Lower is better. Seed 61 wins on length and seed 7 on balance. Displayed numbers are rounded after calculation.

### Pro v0.6

Для второго примера взяли сохранённое соревнование с оптимизацией меди и лимитом 328 переходов. Заново Pro не трассировали. У каждого варианта в отчёте одно предупреждение, ноль ошибок, обрывов и расхождений со схемой. При цели «Меньше переходных» на тех же данных победил бы seed 42. Для иллюстраций использованы фрагменты геометрии из отчётов. Этапы очереди показаны в сокращении.

The second example uses a saved race with copper optimization and a 328-via limit. Pro was not rerouted for this recording. Both reports contain one warning and zero errors, opens or schematic discrepancies. Choosing Fewest vias on the same data would select seed 42. The illustrations show details drawn from the report geometry. Queue transitions are condensed.

| Seed | Длина / Length (mm) | Переходы / Vias | Изгибы / Bends | Баланс / Balanced |
|---:|---:|---:|---:|---:|
| 7 | 2830.47 | 316 | 1376 | 0.999258 |
| 42 | 2851.05 | 306 | 1417 | 1.000742 |

В папке запуска `race.json` хранит сводку, а `route-seed.json` — номер победителя, если он есть. Для учебной платы откройте `trials/7/route/report/index.html`. В показанном прогоне Pro итоговый отчёт находится в `trials/7/optimized/report/index.html`.

In the run directory, `race.json` holds the summary and `route-seed.json` identifies the winner when one exists. Open `trials/7/route/report/index.html` for the demo. The saved Pro run uses `trials/7/optimized/report/index.html`.

## 20:00–23:00 · Дорожки и переходные / Tracks and vias

[Монтажный лист / Cue sheet](copper.tsv) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

| В главе / Offset | Действие | Action |
|---|---|---|
| 00:00 | Найдите два соседних перехода на `/FUEL_ADC`. | Spot the two nearby vias on `/FUEL_ADC`. |
| 00:15 | Откройте плату из `trials/7/route/report/`, проверьте профиль и файл защищённых цепей. | Open the board in `trials/7/route/report/` and check the board profile and protected-net file. |
| 00:30 | Отключите трассировку, включите оптимизацию меди и запустите расчёт на копии. | Turn routing off, enable copper optimization and run on a copy. |
| 00:45 | Сравните один участок в `trials/7/optimized/report/index.html`. Здесь «До» показывает вход оптимизатора. | Compare the same area in `trials/7/optimized/report/index.html`. Before here means the optimizer input. |
| 01:00 | Щёлкните по дорожке и приблизьте `/ECU_TX`. На экране фрагмент, счётчик учитывает всю цепь. | Click a track and zoom into `/ECU_TX`. The view shows a detail. Counts cover the whole net. |
| 01:30 | Проследите путь через два перехода. После оптимизации весь фрагмент остаётся на B.Cu. | Follow the path through both vias. The optimized section stays on B.Cu. |
| 02:00 | На отдельной исходной копии выделите рамку левой кнопкой мыши и выберите «Сгладить…» для `/ECU_TX`. | On a separate copy of the routed input, drag a box with the left mouse button and smooth `/ECU_TX`. |
| 02:30 | Сверьте итоги оптимизации всей платы и предупреждение KiCad. | Review the whole-board results and the KiCad warning. |

**Pro v0.6 · seed 7**

| Показатель / Metric | Вход / Input | Вся плата / Whole board | Только рамка / Box only |
|---|---:|---:|---:|
| Длина / Length (mm) | 2877.04 | 2830.47 | 2876.79 |
| Сегменты / Segments | 2860 | 2180 | 2839 |
| Незакреплённые сегменты / Unlocked segments ≤ 0.15 mm | 513 | 115 | 500 |
| Изгибы / Bends | 2310 | 1376 | 2289 |
| Переходы / Vias | 318 | 316 | 318 |

Для сравнения взяли сохранённый прогон из прошлой главы. Повторной трассировки не было. На `/ECU_TX` число изгибов уменьшилось с 61 до 18, на `/FUEL_ADC` осталось 5 переходов из 7. Увеличенные схемы построены по геометрии дорожек из отчёта. Изгибы считаются в точках, где два сегмента одной цепи на одном слое соединяются под углом.

Сглаживание в рамке проверили отдельно на входной плате (X от −5 до 1 мм, Y от −1,5 до 1,5 мм). Изменились только сегменты `/ECU_TX` внутри рамки. Во всех трёх копиях совпали расстановка и 222 закреплённых элемента меди. KiCad не нашёл ошибок DRC, обрывов или расхождений со схемой. Осталось одно предупреждение о несовпадении посадочного места J1 с библиотекой.

The comparison uses the saved race from the previous chapter without rerouting. Optimization reduced bends on `/ECU_TX` from 61 to 18 and vias on `/FUEL_ADC` from 7 to 5. The close-ups use trace geometry from the reports. A bend is a junction of exactly two non-collinear segments on the same layer and net.

We tested box smoothing separately on the input board (X −5 to 1 mm, Y −1.5 to 1.5 mm). Only `/ECU_TX` segments inside the box changed. Placement and all 222 locked copper items matched across the three copies. KiCad reported no DRC errors, opens or schematic discrepancies. One warning remained about the difference between J1 and its library footprint.

## 23:00–26:00 · Дифференциальные пары и выравнивание длин / Differential pairs and length matching

[Монтажный лист / Cue sheet](pairs.tsv) · [Учебная плата / Practice board](boards/pairs/Demo.kicad_pcb) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

Откройте копию `Demo.kicad_pcb` в PCB Assist. У платы два слоя. Два разрыва вверху оставлены специально. Снизу уже проложены A0 и A1. Схема для этого упражнения не нужна. В отчёте прочерк в строке проверки схемы означает, что её не выполняли.

Open a copy of `Demo.kicad_pcb` in PCB Assist. This two-layer board has two intentional opens at the top and two routed nets, A0 and A1, below. The exercise uses a standalone board. A dash for schematic parity means that the comparison did not run.

| В главе / Offset | Действие | Action |
|---|---|---|
| 00:00 | Сравните длину каждой линии с длиной параллельного участка. | Compare the length of each trace with the length of the coupled section. |
| 00:15 | Найдите два свободных конца каждой цепи на F.Cu. Отключите «В рамке». | Locate the two free ends of each net on F.Cu. Disable selection mode. |
| 00:30 | Нажмите «Пара…». Выберите `DATA_P` для плюса, проверьте `DATA_N` для минуса и выберите F.Cu. | Click Pair. Select `DATA_P` as positive, verify `DATA_N` as negative and select F.Cu. |
| 00:45 | Задайте ширину каждой дорожки 0,20 мм и зазор между краями 0,25 мм. | Set each track width to 0.20 mm and the edge gap to 0.25 mm. |
| 01:00 | Разрешите разницу до 0,50 мм и задайте минимум 75% параллельного пути. Нажмите «Проложить пару». | Allow up to 0.50 mm of skew and require at least 75% coupled length. Click Route pair. |
| 01:15 | В `pair/report/index.html` сравните новые участки между свободными концами. | Inspect the new spans between free ends in `pair/report/index.html`. |
| 01:30 | Откройте `pair/report/Demo.kicad_pcb`. Обе линии закреплены. | Open `pair/report/Demo.kicad_pcb`. Both members of the pair are locked. |
| 01:45 | В окне выравнивания длин отметьте A0 и A1. | Open length matching and check A0 and A1. |
| 02:00 | Оставьте «По самой длинной». Цель 20 мм. Для ручного ввода снимите флажок. Укорачивать дорожки инструмент не умеет. | Leave Match longest enabled for a 20 mm target. Uncheck it to enter a target manually. Tracks can only be extended. |
| 02:15 | Оставьте допуск ±0,05 мм и зазор колен 0,20 мм. Нажмите «Выровнять на копии». | Keep the tolerance at ±0.05 mm and the turn spacing at 0.20 mm. Click Match on copy. |
| 02:30 | Сравните исходную прямую и меандр на A0. | Compare the original straight segment with the meander on A0. |
| 02:45 | Проверьте DRC и обрывы в отчёте. | Check the report for DRC violations and open connections. |

| Результат / Result | Исходник / Input | После прокладки / Pair routed | После выравнивания / Lengths matched |
|---|---:|---:|---:|
| DATA_P / DATA_N (mm) | — | 22.828 / 22.828 | 22.828 / 22.828 |
| A0 (mm) | 16 | 16 | 20 |
| A1 (mm) | 20 | 20 | 20 |
| Обрывы / Opens | 2 | 0 | 0 |
| Ошибки DRC / DRC errors | 0 | 0 | 0 |

У пары разница длин 0 мм. Параллельно пройдено 21,267 мм (93,16%). Анимация построена по координатам из `pair/summary.json` и `lengths.json`. На четырёх копиях после повторного открытия в KiCad изменился только путь A0, сохранились все восемь закреплённых сегментов пары. Размеры выбраны для учебной платы. Для своего проекта проверьте стек и требования к импедансу. Длины измеряются по осевым линиям без высоты переходов. Задержку сигнала проверяйте отдельно.

The pair has zero skew and 21.267 mm of coupled length (93.16%). The animations use coordinates from `pair/summary.json` and `lengths.json`. Reopening all four copies in KiCad confirmed that length matching changed only A0 and preserved all eight locked pair segments. The dimensions are specific to this exercise. Check your own stackup and impedance requirements. Centerline lengths exclude via height. Verify propagation delay separately.

## 26:00–29:00 · Питание, развязка, кварцы и сигналы / Power, decoupling, crystals and signals

[Монтажный лист / Cue sheet](power.tsv) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

Для записи взяли копию оптимизированной Pro v0.6 из соревнования (seed 7). Откройте сохранённую плату с одноимённой схемой, профилем и настройками сетки. Используйте проверку без расширения дорожек. Для ролика данные о ширине, развязке и сигналах собраны в одном HTML-отчёте. В интерфейсе отдельные проверки создают свои папки результатов.

The recording uses a copy of the optimized Pro v0.6 from the seed race (seed 7). Open the saved PCB with its matching schematic, profile and grid settings. Run the audit without widening. The recording combines width, decoupling and signal data in one HTML report. Separate GUI audits create their own result folders.

| В главе / Offset | Что проверить | What to inspect |
|---|---|---|
| 00:00 | Сравните два конденсатора по 100 нФ с противоположных сторон U1 в плане. Оба стоят на B.Cu. | Locate the two 100 nF capacitors on B.Cu near opposite edges of U1. |
| 00:15 | В окне «Питание…» выберите `+1V1`. | Open Power and select `+1V1`. |
| 00:30 | Задайте для примера 0,40 мм и нажмите «Проверить». Красным показаны более узкие сегменты. | Set the example target to 0.40 mm and click Audit. Red marks narrower tracks. |
| 00:45 | Суммарная длина таких сегментов 41,92 мм, из них закреплено 34,90 мм. Нажмите строку участка для увеличения. | Of the 41.92 mm below target across layers and branches, 34.90 mm is locked. Click a segment row to zoom in. |
| 01:00 | В «Развязке» проверьте назначение выводов по схеме. Для C4 и C5 расстояние между центрами площадок в плане одинаково. | Open Decouple. Check the pin assignments against the schematic. Both pad pairs have the same centre distance in plan view. |
| 01:15 | Сравните путь по меди. Для наглядности слои в анимации разнесены по высоте. | Compare the paths along the tracks. The animation separates layers vertically for clarity. |
| 01:30 | У C8 знак * указывает на заливку, а ? означает, что путь по дорожкам не определён. Связность проверьте в KiCad. | For C8, * marks a net with a pour and ? indicates an unknown track path. Check connectivity in KiCad. |
| 01:45 | В окне «Кварцы и DC/DC» выберите ветвь U1.30 → Y1.1. | Open Crystals and DC/DC. Select the U1.30 → Y1.1 branch. |
| 02:00 | Выберите ветвь U4.6 → L2.1 и сопоставьте строку с подсветкой справа. | Select U4.6 → L2.1 and compare the row with the highlighted path on the right. |
| 02:15 | В «Сигналах» проверьте роли цепей и землю. Для зазора, параллельного участка и просвета оставьте пороги 0,50 мм. | Open Signals. Review sensitive, digital and ground assignments. Keep the 0.50 mm thresholds for gap, parallel length and opening length. |
| 02:30 | Строка ∥ для `/KS_EXT_P` и `/USB_DM` на In2.Cu показывает 9,213 мм параллельного пути при зазоре 0,162 мм. | The parallel run of `/KS_EXT_P` and `/USB_DM` on In2.Cu measures 9.213 mm with a 0.162 mm edge gap. |
| 02:45 | Выберите просвет для `/A4`. Участок оси дорожки длиной 2,87 мм на F.Cu проходит вне проекции заливки GND на In1.Cu. | Select the opening for `/A4`. A 2.87 mm section of its F.Cu centreline lies outside the projected GND fill on In1.Cu. |

| Выводы / Pins | В плане / Direct (mm) | По дорожкам / Track path (mm) | Переходы / Vias |
|---|---:|---:|---:|
| C4.1 → U1.10 | 0.301 | 17.153 | 2 |
| C5.1 → U1.51 | 0.301 | 1.625 | 1 |
| U1.30 → Y1.1 | 4.743 | 5.232 | 0 |
| U4.6 → L2.1 | 3.728 | 4.166 | 0 |

Путь развязки рассчитан по дорожкам без высоты переходов и заливок. Цель по ширине и пороги служат для отбора мест на просмотр. Токовую нагрузку, наводки и обратный путь тока проверяют отдельно. На копии KiCad показал 0 ошибок, обрывов и расхождений со схемой. Сохранилось предупреждение о несовпадении J1 с библиотечным посадочным местом.

The decoupling path excludes via height and copper pours. Width and signal thresholds flag areas for review. Evaluate current capacity, coupling and return paths separately. KiCad reported no errors, opens or schematic discrepancies on this copy. One warning remained about the difference between J1 and its library footprint.

## 29:00–32:00 · DRC и исправление термобарьеров / DRC and thermal relief repair

[Монтажный лист / Cue sheet](thermal.tsv) · [Thermal.kicad_pcb](boards/thermal/Thermal.kicad_pcb) · [Dense.kicad_pcb](boards/thermal/Dense.kicad_pcb) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

Скопируйте две учебные платы KiCad 10 в отдельные рабочие папки. На обеих специально оставлена ошибка `starved_thermal`. Площадка TP1 соединена с GND одним термомостиком. Для этой зоны требуется минимум два. Поэтому KiCad показывает одну ошибку даже при нуле обрывов. На TP2 видны четыре мостика для сравнения.

Copy the two KiCad 10 practice boards to separate working folders. Both intentionally contain a `starved_thermal` error. One spoke connects TP1 to GND, so the pad is connected, but the zone requires at least two spokes. KiCad reports one error and zero opens. TP2 provides a four-spoke reference.

| В главе / Offset | Действие | Action |
|---|---|---|
| 00:00 | Откройте Thermal. Сравните число ошибок и обрывов. | Open Thermal. Compare DRC errors with open connections. |
| 00:15 | Сосчитайте мостики на TP2 и TP1. | Count the spokes at TP2 and TP1. |
| 00:30 | Перезалейте зоны в KiCad и запустите DRC. Сравните требуемое и фактическое число мостиков. | Refill zones in KiCad and run DRC. Compare the required and actual spoke counts. |
| 00:45 | Найдите TP1.1 на F.Cu в точке X 7, Y 7 мм. Проверьте расстояние до трёх соседних площадок. | Locate TP1.1 on F.Cu at X 7, Y 7 mm. Inspect the clearance to its three neighbors. |
| 01:00 | В PCB Assist нажмите «Автодоводка…» справа и выберите открытую плату. | In PCB Assist click Auto-finish on the right and choose the opened board. |
| 01:15 | Оставьте только «Термомостики и сшивка GND». Нажмите «Запустить». | Leave only GND thermals and stitching checked. Click Start. |
| 01:30 | На копии проверьте локальные настройки TP1. Зазор и ширина мостика изменились с 0,50 до 0,32 мм. | Check the local overrides on TP1. Both the thermal gap and spoke width changed from 0.50 to 0.32 mm. |
| 01:45 | Сравните медь после заливки. У TP1 появились ещё три мостика. | Inspect the refilled copper. TP1 gained three spokes. |
| 02:00 | Повторите опыт с Dense. Соседние площадки ближе. Ошибка осталась, поэтому помощник отклонил пробную правку. | Repeat with Dense. The neighboring pads are closer. The error persisted and the assistant rejected the trial. |
| 02:15 | В отчёте Thermal сравните вход и результат. Прочерк у схемы означает, что сверка не проводилась. | Compare the baseline and result in the Thermal report. A dash means schematic parity was not checked. |
| 02:30 | Откройте файл из `finish/result/` в KiCad. Перезалейте зоны и повторите DRC. | Open the board from `finish/result/` in KiCad. Refill zones and rerun DRC. |
| 02:45 | Проверьте ограничения своего производства перед экспортом. | Check the manufacturer's limits before exporting. |

| Плата / Board | Решение / Decision | Мостики TP1 / Spokes | Ошибки / Errors | Обрывы / Opens |
|---|---|---:|---:|---:|
| Thermal | Принято / Accepted | 1 → 4 | 1 → 0 | 0 → 0 |
| Dense | Отклонено / Rejected | 1 → 1 | 1 → 1 | 0 → 0 |

Крупные планы построены по геометрии заливки KiCad. При проверке четырёх языковых версий Thermal сохранились координаты площадок, дорожка A0 и общие настройки зоны. Переходных отверстий не добавилось. Файлы `finish/baseline/drc.json`, `finish/stages.json` и `finish/result/reopened.json` содержат исходную проверку, решения и результат после повторного открытия. Обе платы без схемы, размеры выбраны для демонстрации.

The close-ups use KiCad's filled polygons. All four localized Thermal runs preserved pad coordinates, the A0 track and the zone defaults. No vias were added. See `finish/baseline/drc.json`, `finish/stages.json` and `finish/result/reopened.json` for the baseline, decisions and reopened result. Both examples are standalone boards without schematics. Dimensions are illustrative.

## 15 · Gerber, сверловка и BOM / Gerbers, drill files and BOM

[Монтажный лист / Cue sheet](fabrication.tsv) · [Разведённый делитель / Routed divider](boards/fabrication/divider.kicad_pcb) · 03:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

Скопируйте в одну пустую папку [плату](boards/fabrication/divider.kicad_pcb), [проект](../examples/divider/divider.kicad_pro) и [схему](../examples/divider/divider.kicad_sch). Откройте эту копию в PCB Assist. Это сохранённый результат трассировки из урока про мастер. Повторная трассировка может изменить число переходных отверстий.

Copy the [board](boards/fabrication/divider.kicad_pcb), [project](../examples/divider/divider.kicad_pro) and [schematic](../examples/divider/divider.kicad_sch) into one empty directory. Open this copy in PCB Assist. This is a saved routing result from the wizard lesson. Routing it again may change the via count.

| Время / Time | Что проверить | What to check |
|---|---|---|
| 00:00 | Два комплекта для одной ревизии платы. | Prepare separate fabrication and assembly packages from one revision. |
| 00:15 | Откройте «Производство» для `divider.kicad_pcb`. | Open Fabrication for `divider.kicad_pcb`. |
| 00:30 | В примере выбран JLCPCB · 2L · 1 oz. | The example uses JLCPCB · 2L · 1 oz. |
| 00:45 | Нажмите «Проверить и собрать ZIP». При ошибках сборка архива блокируется. | Click Check and build ZIP. Errors block the archive. |
| 01:00 | В отчёте одно предупреждение. На этой плате нижняя шелкография намеренно пустая. | The one warning is expected here. The bottom silkscreen is empty. |
| 01:15 | В `divider-jlcpcb-2-1.zip` семь Gerber X2 и один Excellon. | Expect seven Gerber X2 files and one Excellon file in `divider-jlcpcb-2-1.zip`. |
| 01:30 | В `PTH.drl` один переход Ø0,30 мм и два отверстия J1 Ø1,00 мм. Круглый вырез между резисторами описан в `Edge_Cuts.gbr`. | The PTH file contains one 0.30 mm via and two 1.00 mm J1 holes. The round cutout between the resistors belongs to Edge.Cuts. |
| 01:45 | В главном окне выберите «Сборка», оставьте все файлы и нажмите «Создать комплект». | In the main window select Assembly, keep all files selected and click Export package. |
| 02:00 | В `BOM.csv` три строки на четыре детали. R1 и R2 объединены по 10 кОм и корпусу 0603. | Three BOM rows cover four parts. R1 and R2 share the 10 kΩ value and 0603 footprint. |
| 02:15 | В `PickPlace-SMD.csv` три позиции. J1 есть в `PickPlace-All.csv`. Сверьте сторону, угол и начало координат. | The SMD list has three placements. Find J1 in the All file. Verify side, angle and origin. |
| 02:30 | Сверьте `Assembly.pdf` с BOM. В учебном проекте поля Manufacturer и MPN пусты. | Compare the assembly PDF with the BOM. Manufacturer and MPN are blank in this example. |
| 02:45 | Наложите сверловку на медь в просмотрщике. Уточните стек, допуски и формат файлов у завода. | Overlay the drills and copper in a viewer. Confirm the stackup, tolerances and file formats with the supplier. |

В четырёх прогонах на KiCad 10 проверены обе ZIP-сборки. Ошибок DRC, обрывов и расхождений со схемой нет. Центры трёх отверстий совпадают с центрами площадок на обеих сторонах. Профиль проверяет только часть требований. Номинальные диаметры в файле сверловки нужно согласовать с изготовителем. Отправка файлов остаётся за пользователем.

Four KiCad 10 runs verified both archives. DRC errors, opens and schematic mismatches were all zero. All three drill centers match the copper pads on both sides. The profile covers only part of the manufacturing requirements. Confirm nominal drill sizes with the fabricator. Sending files is a separate manual step.

## 16 · Помощник по пайке / Soldering assistant

[Монтажный лист / Cue sheet](soldering.tsv) · [Учебная плата / Practice board](boards/fabrication/divider.kicad_pcb) · [Помощник / Assistant](../soldering/README.md) · 02:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

Продолжайте с сохранённой копией делителя из главы 15. В кадре показан автоматический порядок без файла инструкции. Все четыре позиции учебные. Отмечайте деталь только после пайки и осмотра соединений.

Continue with the saved divider from chapter 15. The walkthrough uses automatic grouping without an instruction file. All four placements are for practice. Mark each part only after soldering and inspecting its joints.

| Время / Time | Действие | Action |
|---|---|---|
| 00:00 | Найдите на плате R1, R2, C1 и J1. | Locate R1, R2, C1 and J1 on the board. |
| 00:12 | Откройте «Помощник по пайке». Выберите встроенный помощник. Оставьте инструкцию пустой. | Open Soldering assistant. Use the bundled assistant and leave the instructions field empty. |
| 00:24 | Нажмите «Экспортировать» и «Открыть в браузере». Для другого устройства скопируйте `divider.solder.html`. | Click Export, then Open in browser. Copy `divider.solder.html` to another device for offline use. |
| 00:36 | Сверьте R1 с карточкой под платой. Нужен неполярный резистор 10 кОм в корпусе 0603. | Check R1 against the card below the board. It calls for a nonpolarized 10 kΩ resistor in a 0603 package. |
| 00:48 | Нажмите → и ←. Прогресс остаётся 0/4. Колесо меняет масштаб. | Press → and ←. Progress stays at 0/4. Use the mouse wheel to zoom. |
| 01:00 | Пробел отмечает R1 и переводит к такому же R2. | Space marks R1 and advances to the matching R2. |
| 01:12 | Вернитесь к R1 и нажмите «Снять отметку». Отметьте R1 заново и завершите R2. | Return to R1 and undo the mark. Mark R1 again, then complete R2. |
| 01:24 | Обновите страницу. При сохранённом прогрессе появится C1 и счётчик 2/4. Сверьте 100 нФ по этикетке ленты. | Reload the page. With saved progress, C1 appears at 2/4. Check the strip label for 100 nF. |
| 01:36 | Сверьте подсвеченный вывод 1 разъёма J1 со схемой. Разъём ставится сверху, выводы паяются снизу. | Check the highlighted pin 1 of J1 against the schematic. Fit from the top and solder on the back. |
| 01:48 | При 4/4 осмотрите соединения. Счётчик отражает только ваши отметки. | At 4/4 inspect the joints. The counter reflects only your own marks. |

Прогресс зависит от локального хранилища браузера. Для продолжения используйте тот же файл по тому же пути в том же профиле. При копировании HTML отметки на другое устройство не переносятся. В съёмочной копии для одиночных деталей применён перевод из встроенного словаря. В исходном шаблоне у C1 и J1 может оставаться русская подпись «одна такая».

Progress depends on browser storage. Reopen the same file at the same path in the same browser profile. Copying the HTML to another device does not transfer check marks. The recording copy uses the bundled dictionary for the single-part label. The original template may still show the Russian label “одна такая” for C1 and J1.

## 17 · Результаты на шести платах / Six-board benchmark

[Монтажный лист / Cue sheet](six-boards.tsv) · [Методика и исходные проекты / Method and source boards](../docs/REGRESSION.md#fixtures--состав-набора) · 02:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

Взяли первые шесть проектов набора из [полного прогона 20 декабря 2026](../docs/REGRESSION.md#2026-12-20--kicad-1009--grid-2468) на KiCad 10.0.9, ревизия `09b87ad`. Расстановка фиксирована. Сравниваем исходную и повторно разведённую копии одного проекта. Результаты отдельных соревнований seed в таблицу не входят. В повторной проверке запускали только аудит на копиях, без новой трассировки.

We selected the original six fixtures from the [20 December 2026 full run](../docs/REGRESSION.md#2026-12-20--kicad-1009--grid-2468) with KiCad 10.0.9 at revision `09b87ad`. Each comparison uses the input and rerouted copy of the same project with fixed placement. Separate seed races are excluded. We repeated the audit on copies without rerouting.

| Время / Time | Проект / Project | Слои / Layers | Seed | DRC до → после / Errors before → after | SCH после / Mismatches | Предупреждения после / Warnings | Переходы / Vias |
|---|---|---:|---:|---:|---:|---:|---:|
| 00:24 | P13Live Pro v0.6 | 4 | 42 | 0 → 0 | 0 | 1 | 307 → 307 |
| 00:36 | iCESIO V2 | 2 | 7 | 224 → 224 | 236 | 53 | 98 → 101 |
| 00:48 | 16Ch Sensor Hub | 4 | 42 | 0 → 0 | 0 | 14 | 236 → 201 |
| 01:00 | Trellis Core | 4 | 42 | 0 → 0 | 0 | 158 | 80 → 84 |
| 01:12 | THAT Mic Pre v2 | 2 | 7 | 0 → 0 | 81 | 211 | 21 → 8 |
| 01:24 | Micro 8088 | 2 | 7 | 502 → 0 | — | 154 | 139 → 399 |

**00:00–00:24.** Слева исходная копия, справа результат. В кадре упрощённый вид дорожек, площадок и переходов по данным KiCad. Заливки скрыты. На Pro совпал хеш геометрии дорожек и переходов. На 16Ch стало на 35 переходов меньше при увеличении длины на 135,74 мм. Для Trellis показан лимит из сравнения с исходной платой, 80 переходов.

**00:00–00:24.** Input on the left, output on the right. The schematic views of tracks, pads and vias use KiCad geometry with zones hidden. The Pro track and via hashes matched. The 16Ch layout saved 35 vias at the cost of 135.74 mm of extra track. The Trellis via budget of 80 comes from its input board.

**iCESIO.** Красные точки показывают позиции объектов на меди из изменившихся записей исходного сравнения. В первом сравнении различались 129 маркеров, в повторном 110. Все они относятся к `solder_mask_bridge`. KiCad может выбрать разные отрезки для описания одного нарушения. Количество изменившихся записей нельзя считать количеством новых дефектов. В обеих проверках до и после было 224 ошибки, включая 199 по маске.

**iCESIO.** Red dots mark copper objects from differing entries in the original comparison. The first comparison found 129 changed markers and the repeat found 110, all of type `solder_mask_bridge`. KiCad can select different representative segments for the same violation. A changed marker need not be a new physical defect. Both audits found 224 errors before and after, including 199 mask errors.

**01:36–02:00.** На шести платах нет обрывов, на пяти нет ошибок DRC. Для трёх из этих пяти подтверждено совпадение со схемой. Прочерк для Micro 8088 означает, что сверка со старым форматом схемы недоступна. Предупреждения и ограничения производства требуют отдельного разбора.

**01:36–02:00.** Six boards have no opens. Five have zero DRC errors. Three of those five also match the schematic. The dash for Micro 8088 means the legacy schematic could not be checked. Review warnings and manufacturing limits separately.

## 18 · GitHub, документация и планы / GitHub, documentation and roadmap

[Монтажный лист / Cue sheet](github.tsv) · [Оглавление / Chapters](chapters.tsv) · 39:00–41:00 · 02:00 · 1920 × 1080 · 24 fps · RU / EN / DE / 简体中文

У каждого эпизода справа есть QR-код. Он ведёт к публичной странице, без автоматической загрузки или публикации. Адреса и имена файлов проверены по состоянию репозитория на `2eb620d`. В кадре показан выпуск v0.1.0. В более новых выпусках названия файлов могут отличаться.

Each scene has a QR code on the right. It opens a public page without starting a download or posting anything. The walkthrough uses the repository at `2eb620d` and release v0.1.0. Asset names may differ in subsequent releases.

| В главе / Local | В выпуске / Full | Раздел / Page | Что сделать / What to try |
|---|---|---|---|
| 00:00 | 39:00 | [PCB Assist](https://github.com/icelord75/pcb_assist) | Сохраните адрес проекта. / Bookmark the project. |
| 00:12 | 39:12 | [README](../README.md) · [Русский](../README.ru.md) | Найдите руководство и тесты. / Find the guide and test results. |
| 00:24 | 39:24 | [Releases](https://github.com/icelord75/pcb_assist/releases) | Откройте Assets. В примере есть установщик и ZIP для Windows x64, архив Linux и SHA256SUMS.txt. / Expand Assets to see the Windows x64 installer, portable ZIP, Linux archive and checksums. |
| 00:36 | 39:36 | [GUI](../docs/GUI.md) | Нажмите Ctrl+F и найдите «Мастер» или Wizard. / Press Ctrl+F and search for Wizard. |
| 00:48 | 39:48 | [examples/contours](../examples/contours) | Скопируйте папку целиком и откройте divider.kicad_pcb. / Copy the whole folder and open divider.kicad_pcb. |
| 01:00 | 40:00 | [Regression](../docs/REGRESSION.md) | Сверьте исходники, версию и seed. / Match inputs, version and seed. |
| 01:12 | 40:12 | [Issues](https://github.com/icelord75/pcb_assist/issues) | Поищите похожие обращения. Укажите версии, шаги, ожидаемый и фактический результат. / Check existing issues. Include versions, steps, expected and actual results. |
| 01:24 | 40:24 | [Отчёт о сбое / Crash report](../docs/GUI.md#отчёт-о-сбое--crash-report) | Проверьте сводку до открытия формы. При её открытии GitHub получит заголовок и текст. / Review the summary before opening the form. Opening it sends the title and body to GitHub. |
| 01:36 | 40:36 | [Приложение / App](../ROADMAP.md) · [Видео / Video](ROADMAP.md) | ✓ означает проверенный сценарий. Переход из приложения к опубликованной главе запланирован в №81. / A check mark indicates a tested workflow. Direct links to published chapters are planned under #81. |
| 01:48 | 40:48 | [GitHub](https://github.com/icelord75/pcb_assist) | Попробуйте на копии своей платы. / Try it on a copy of your board. |

В кадре диагностики использованы учебные данные. При записи форму обращения не открывали. Перед отправкой проверьте вложения и снимки экрана. Журнал и плата автоматически не прикладываются.

The diagnostics scene uses sample data. No issue form was opened during recording. Review attachments and screenshots before posting. Logs and board files are not attached automatically.
