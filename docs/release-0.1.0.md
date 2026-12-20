## English

PCB Assist helps you place and route 2, 4, 6 and 8-layer boards in KiCad 10. Start with the Wizard, inspect crowded channels and compare parallel routing runs. Check DRC and connectivity on a copy, inspect the 3D assembly, then export fabrication files or an offline soldering guide.

- **Windows x64** — install KiCad 10 x64 first. Choose Setup for the optional PCB Editor plugin or extract the Portable ZIP and start `PCB Assist.exe`. Both packages are unsigned.
- **Linux** — extract the Linux tarball. From its directory run `python3 -B tools/install.py` without sudo, then `~/.local/bin/pcb-assist`. Requires KiCad 10 with kicad-cli, pcbnew and wx, PyQt6 with CreateNewSession, NumPy, PyCairo and g++ with C++17.
- Verify downloads against `SHA256SUMS.txt`. Find the version under **Settings (gear) → About**.

The Windows 11 plugin was tested interactively on the preceding build. Windows 10 desktop testing is pending. Grid 6/8 uses through vias only. Check the layer map, returns, clearances and schematic before fabrication. Some complex boards failed validation in the [nine-board tests](https://github.com/icelord75/pcb_assist/blob/v0.1.0/docs/REGRESSION.md#девять-плат--nine-boards).

[Desktop guide](https://github.com/icelord75/pcb_assist/blob/v0.1.0/docs/GUI.md#english) · [Windows guide](https://github.com/icelord75/pcb_assist/blob/v0.1.0/docs/WINDOWS.md#english)

## Русский

PCB Assist помогает расставлять компоненты и разводить платы на 2, 4, 6 и 8 слоях в KiCad 10. Начните с мастера, найдите загруженные участки и сравните параллельные прогоны. Проверьте связность и DRC на копии, осмотрите сборку в 3D и выгрузите файлы для завода или помощника по пайке.

- **Windows x64** — сначала установите KiCad 10 x64. Выберите Setup для установки с плагином редактора плат или распакуйте Portable ZIP и запустите `PCB Assist.exe`. Оба пакета без цифровой подписи.
- **Linux** — распакуйте архив Linux. В его каталоге выполните `python3 -B tools/install.py` без sudo, затем запустите `~/.local/bin/pcb-assist`. Нужны KiCad 10 с kicad-cli, pcbnew и wx, PyQt6 с CreateNewSession, NumPy, PyCairo и g++ с C++17.
- Сверьте контрольные суммы с `SHA256SUMS.txt`. Версия доступна по кнопке с шестерёнкой в разделе **О программе**.

Плагин Windows 11 проверяли вручную на предыдущей сборке. Интерфейс Windows 10 пока не проверен. Grid 6/8 поддерживает только сквозные переходы. Перед производством проверьте назначение слоёв, обратные пути тока, зазоры и соответствие схеме. Часть сложных плат не прошла проверку в [прогонах на девяти платах](https://github.com/icelord75/pcb_assist/blob/v0.1.0/docs/REGRESSION.md#девять-плат--nine-boards).

[Руководство](https://github.com/icelord75/pcb_assist/blob/v0.1.0/docs/GUI.md) · [Установка Windows](https://github.com/icelord75/pcb_assist/blob/v0.1.0/docs/WINDOWS.md)
