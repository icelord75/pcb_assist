# PCB Assist Video Guide · План / Roadmap

[Главный план / Product roadmap](../ROADMAP.md) · [Старт / Start](README.md)

У подпроекта свой статус. Пункты 77–82 не входят в 76 задач приложения.
This workstream tracks its own progress separately from the 76 application features.

| № | Статус / Status | Проверяемый результат | Acceptance check |
|---|---|---|---|
| 77 | ✓ | Деморежим проходит путь от открытия учебной платы до отчёта без изменения оригинала | Demo mode opens a sample, runs it and shows the report without modifying the source |
| 78 | ✓ | Запись и повтор действий по элементам GUI с ожиданием завершения этапов | Record and replay actions by widget, waiting for each stage to finish |
| 79 | ✓ | Сборка видео по главам и экспорт оглавления из итоговых длительностей | Render chapters and derive the chapter list from final durations |
| 80 | ✓ | Четыре проверенные звуковые дорожки и синхронные субтитры | Review four audio tracks and their synchronized captions |
| 81 | ☐ | Ссылка из GUI открывает нужную главу опубликованной версии | Open the matching published chapter from the GUI |
| 82 | ✓ | Самостоятельный ролик на 60–90 секунд с демонстрацией и результатом DRC | Standalone 60–90 second trailer with a demo and DRC result |

✓ Проверено для текущего монтажа. ☐ Работа впереди.
✓ Verified for the current cut. ☐ Planned.

### Первый монтаж / First cut

[Сборка и проверка / Build and verification](README.md#build) · 1920 × 1080 · 24 fps · 03:15

- 00:00 — Разводка в движении / Watch the board come together
- 00:45 — Первая плата с мастером / First board with the wizard

№79. Проверены отдельные главы и общий монтаж. Оглавления рассчитаны по 4 680 кадрам. План полного выпуска остаётся отдельным документом.

№80. Проверены четыре комплекта звука и субтитров по 23 реплики. В MKV звук совпал с исходными миксами. SenseVoice распознал 17 китайских реплик с совпадением текста без пунктуации. В остальных шести совпал пиньинь с тонами по словарю. Проверка носителем языка остаётся частью подготовки к публикации.

№79. Tested independent chapter builds and the combined cut. Chapter boundaries come from 4,680 frames. The full guide outline remains separate.

№80. Verified four audio and subtitle pairs with 23 cues each. MKV audio matched the original mixes. SenseVoice matched 17 Chinese lines after punctuation removal. The other six matched in dictionary pinyin including tones. Native-speaker review is still recommended before publication.

### №82 · Трейлер / Trailer

[Монтажный лист / Cue sheet](trailer.tsv) · 01:30 · 1920 × 1080 · 24 fps · 2 160 frames

Четыре локальных MP4 с музыкой, диктором и переключаемыми субтитрами. На делителе число обрывов снизилось с пяти до нуля. Результат Micro 8088 показан отдельно, включая 154 предупреждения. Проверены длительность, декодирование и совпадение с SRT. Из 13 китайских реплик 9 совпали с текстом, 4 с пиньинем и тонами по словарю. Перед публикацией нужна проверка носителем языка.

Four local MP4 files with music, narration and selectable subtitles. The divider goes from five opens to zero. The Micro 8088 result separately shows 154 warnings. Duration, decoding and SRT parity verified. Nine Chinese lines matched the text and four matched dictionary pinyin with tones. Native-speaker review remains pending before publication.
