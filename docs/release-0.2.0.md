## English

PCB Assist 0.2.0 can look for better places for the parts of a finished board, asks for currents before routing, and finishes far more boards without new errors.

**Results.** On 500 open two-layer boards with their original placement, 0.2.0 finished 454 with every connection routed and no new KiCad errors. Version 0.1.1 finished 306. The number of boards without a result fell from 156 to 26. On the boards that both versions finish, narrow sections below the net class width shrank from 330 m to 6 m. The price is 21 % more vias and 1 % more track length.

**New**

- **Rearrange parts (experimental).** On a finished two-layer board the program looks for new places for the parts, routes up to four variants and compares them with your board in one table. Connectors stay in place. A variant is recommended only when it has no longer tracks, no more vias and no more errors. Vias added for the current of wide tracks are counted apart. Often the advice is to keep your board.
- **Important nets.** Tell the program how much current the supplies and loads carry. It computes track widths by IPC-2221, keeps room for them while routing, and shows the weakest track of each net in the report.
- **Widths from KiCad net classes.** Grid 2 uses the width of each net class. It also keeps the tracks that you drew wider, and puts larger or additional vias on them.
- **Copper areas.** After routing, Grid 2 connects pieces of a copper area that new tracks have cut off, and repairs more thermal relief errors.
- **One-sided boards** stay one-sided when a route is found within 10 minutes. Otherwise both sides are used and the program says so.
- **Through-hole parts and DIP packages** can be placed as well, with a choice of three layouts.
- **Wide gaps** between groups of nets, from 2 mm, are kept on two-layer boards where possible. If one gets clearly smaller, the program warns. This does not check insulation.
- Parts that lie beside the board are now visible in the window together with it.

**Fixed**

- The fabrication archive is not created when the board has a short, crossing tracks or an open connection, even if the project has switched that check off.
- Boards from KiCad 4 and 5 keep their own design rules, and copper can be optimized on them.
- Boards with parts at 45°, custom pads or pads without a free center no longer stop with `Blocked pad anchor`.
- Boards with repeated or empty references get a report.

The [changelog](https://github.com/icelord75/pcb_assist/blob/v0.2.0/CHANGELOG.md) (in Russian) has the full list.

**Install.** You need KiCad 10. On Windows, use its x64 (x86_64) build, then run Setup or extract the Portable ZIP. Setup installs over an earlier version. Both packages are unsigned. On Linux, extract the tarball and run `python3 -B tools/install.py` in its directory without sudo. Verify downloads against `SHA256SUMS.txt`.

**Limitations.** The program does not judge heat, noise or insulation. Computed widths apply to a single track in still air. On four layers the answers about currents are only checked after routing. Rearrange parts works on two-layer boards only. Some dense boards still cannot be routed. Windows 10 desktop testing is pending, and ARM64 has not been tested. Inspect DRC, clearances and schematic parity before fabrication.

[Desktop guide](https://github.com/icelord75/pcb_assist/blob/v0.2.0/docs/GUI.md#english) · [Windows guide](https://github.com/icelord75/pcb_assist/blob/v0.2.0/docs/WINDOWS.md#english)

## Русский

PCB Assist 0.2.0 умеет искать деталям готовой платы места получше, спрашивает о токах до разводки и доводит без новых ошибок гораздо больше плат.

**Результаты.** Из 500 открытых двухслойных плат с исходной расстановкой версия 0.2.0 развела полностью и без новых ошибок KiCad 454, версия 0.1.1 — 306. Без результата осталось 26 плат вместо 156. На платах, которые разводят обе версии, участков уже ширины класса стало 6 м вместо 330 м. Переходных при этом на 21 % больше, длина дорожек больше на 1 %.

**Новое**

- **Переставить детали (опытная функция).** Программа ищет деталям готовой двухслойной платы новые места, разводит до четырёх вариантов и сравнивает их с вашей платой в одной таблице. Разъёмы стоят на месте. Вариант рекомендуется, только если дорожки не длиннее, а переходных и ошибок не больше. Переходные, добавленные для тока на широких дорожках, считаются отдельно. Часто программа советует оставить вашу плату.
- **Важные цепи.** Укажите, какой ток идёт по питанию и нагрузкам. Программа посчитает ширину дорожек по IPC-2221, оставит под неё место при разводке и покажет в отчёте слабое место каждой цепи.
- **Ширина из классов цепей KiCad.** Grid 2 берёт ширину каждого класса, сохраняет дорожки, которые вы провели шире, и ставит на них переходные большего размера или по несколько штук.
- **Заливка.** После разводки Grid 2 соединяет куски заливки, которые отрезали новые дорожки, и чинит больше ошибок терморазгрузки.
- **Односторонняя плата** остаётся односторонней, если путь нашёлся за 10 минут. Иначе программа разводит плату на двух сторонах и сообщает об этом.
- **Выводные детали и корпуса DIP** тоже можно расставлять, на выбор есть три варианта расстановки.
- **Широкие зазоры** между группами цепей, от 2 мм, на двухслойных платах по возможности сохраняются. Если зазор заметно уменьшился, программа предупреждает. Изоляцию это не проверяет.
- Детали, которые лежат рядом с платой, теперь видны в окне вместе с ней.

**Исправлено**

- Архив для заказа не создаётся для платы с замыканием, пересечением дорожек или обрывом, даже если эта проверка в проекте отключена.
- Платы KiCad 4 и 5 сохраняют свои правила проектирования, и на них работает оптимизация меди.
- Платы с корпусами под 45°, площадками сложной формы и площадками с занятым центром больше не останавливаются с ошибкой `Blocked pad anchor`.
- Отчёт строится и на платах с повторяющимися или пустыми обозначениями.

Полный список — в [истории изменений](https://github.com/icelord75/pcb_assist/blob/v0.2.0/CHANGELOG.md).

**Установка.** Нужен KiCad 10. В Windows используйте его сборку x64 (x86_64), затем запустите Setup или распакуйте Portable ZIP. Setup ставится поверх прежней версии. Оба пакета без цифровой подписи. В Linux распакуйте архив и выполните в его папке `python3 -B tools/install.py` без sudo. Контрольные суммы записаны в `SHA256SUMS.txt`.

**Ограничения.** Нагрев, помехи и изоляцию программа не оценивает. Рассчитанная ширина верна для одной дорожки в спокойном воздухе. На четырёх слоях ответы о токах только проверяются после разводки. Окно «Переставить детали» работает только с двухслойными платами. Некоторые плотные платы по-прежнему не разводятся. Интерфейс в Windows 10 пока не проверен, на ARM64 программа не проверялась. Перед производством проверьте DRC, зазоры и соответствие схеме.

[Руководство](https://github.com/icelord75/pcb_assist/blob/v0.2.0/docs/GUI.md) · [Установка Windows](https://github.com/icelord75/pcb_assist/blob/v0.2.0/docs/WINDOWS.md)
