## English

This release explains Windows startup errors and adds German and Simplified Chinese.

- **Windows: unsupported KiCad builds.** If KiCad is not the x64 build, for example on ARM64, PCB Assist now says so and names the build you need. Version 0.1.0 only reported that it had stopped. See [issue 1](https://github.com/icelord75/pcb_assist/issues/1).
- **Windows: startup log.** Every launch creates `%TEMP%\pcb-assist-start.log` with errors from Python, Qt and the launcher. The error window shows the log path and the exit code.
- **Four languages.** The desktop, HTML reports, board viewer and soldering guide are available in English, Russian, German and Simplified Chinese. KiCad messages and parts of the reports keep their own language.

**Install.** You need KiCad 10. On Windows, use its x64 (x86_64) build, then run Setup or extract the Portable ZIP. Setup installs over 0.1.0. Both packages are unsigned. On Linux, extract the tarball and run `python3 -B tools/install.py` in its directory without sudo. Verify downloads against `SHA256SUMS.txt`.

**Limitations.** PCB Assist has not been tested on ARM64 computers, and the cause of issue 1 is not confirmed yet. If the app does not start, attach `pcb-assist-start.log` to the issue. Check it for personal paths first. Windows 10 desktop testing is pending. Inspect DRC, clearances and schematic parity before fabrication.

[Desktop guide](https://github.com/icelord75/pcb_assist/blob/v0.1.1/docs/GUI.md#english) · [Windows guide](https://github.com/icelord75/pcb_assist/blob/v0.1.1/docs/WINDOWS.md#english)

## Русский

Этот выпуск объясняет ошибки запуска в Windows и добавляет немецкий и упрощённый китайский.

- **Windows: неподходящая сборка KiCad.** Если KiCad собран не для x64, например для ARM64, PCB Assist прямо сообщает об этом и называет нужную сборку. Версия 0.1.0 писала только, что программа остановлена. См. [issue 1](https://github.com/icelord75/pcb_assist/issues/1).
- **Windows: журнал запуска.** При каждом запуске создаётся `%TEMP%\pcb-assist-start.log` с ошибками Python, Qt и лаунчера. Окно с ошибкой показывает путь к журналу и код завершения.
- **Четыре языка.** Приложение, HTML-отчёты, просмотр платы и помощник по пайке доступны на русском, английском, немецком и упрощённом китайском. Сообщения KiCad и часть отчётов сохраняют собственный язык.

**Установка.** Нужен KiCad 10. В Windows используйте его сборку x64 (x86_64), затем запустите Setup или распакуйте Portable ZIP. Setup ставится поверх 0.1.0. Оба пакета без цифровой подписи. В Linux распакуйте архив и выполните в его папке `python3 -B tools/install.py` без sudo. Контрольные суммы записаны в `SHA256SUMS.txt`.

**Ограничения.** На компьютерах с ARM64 программа не проверялась, причина ошибки из issue 1 пока не подтверждена. Если приложение не запускается, приложите к issue файл `pcb-assist-start.log`, сначала проверив, нет ли в нём личных путей. Интерфейс в Windows 10 пока не проверен. Перед производством проверьте DRC, зазоры и соответствие схеме.

[Руководство](https://github.com/icelord75/pcb_assist/blob/v0.1.1/docs/GUI.md) · [Установка Windows](https://github.com/icelord75/pcb_assist/blob/v0.1.1/docs/WINDOWS.md)
