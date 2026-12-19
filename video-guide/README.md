# PCB Assist Video Guide

[План / Roadmap №77–82](ROADMAP.md) · [Оглавление / Chapters](chapters.tsv) · [Вступление / Opening](opening.tsv)

## Русский

Отдельный подпроект для видеоруководства на YouTube. Цель — один монтаж с главами, озвучкой и субтитрами на русском, английском, немецком и упрощённом китайском. Порядок глав и время пока черновые. Записи экрана и голоса ещё предстоит сделать.

Из корня репозитория запустите `python3 -B video-guide/export.py`. Скрипт проверяет порядок глав, наличие переводов и пересечения реплик. В новой папке `~/tmp/pcb-assist-video/<время запуска>/` появятся четыре оглавления TXT и четыре файла SRT для первых 45 секунд. Приложение и KiCad запускать не нужно.

Правьте таблицы в UTF-8 с разделителем табуляции. Время задаётся в минутах и секундах. После записи сверяйте реплики с голосом и обновляйте начало каждой главы по монтажу. Перед публикацией проверьте произношение терминов и перевод на слух. Храните видеозаписи, звук и сборки за пределами Nextcloud.

## English

A separate workstream for a chaptered YouTube tutorial with Russian, English, German and Simplified Chinese captions and narration. Timings and translations are drafts. Screen recordings and audio are still to be produced.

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
