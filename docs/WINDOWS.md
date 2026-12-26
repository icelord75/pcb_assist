# PCB Assist · Windows 10/11 x64

Установите KiCad 10 x64. Распакуйте ZIP и откройте **PCB Assist.exe** либо запустите установщик для текущего пользователя. После установки плагина перезапустите редактор плат KiCad. Для нестандартной установки задайте KICAD10_BIN с полным путём к папке bin.

Install KiCad 10 x64. Extract the ZIP and open **PCB Assist.exe**, or run the per-user installer. Restart PCB Editor after installing the plugin. For custom KiCad installations set KICAD10_BIN to the absolute path of its bin directory.

## Русский

**Требования.** Windows 10 x64 версии 1903 или новее либо Windows 11 x64, [KiCad 10 x64](https://www.kicad.org/download/windows/) с Python 3.11 и модулями pcbnew. При установке KiCad оставьте библиотеки посадочных мест и 3D-моделей, если нужны сверка с библиотекой и детальный вид сборки. Системный Python, компилятор и права администратора для PCB Assist не нужны.

**Windows на ARM64.** KiCad для ARM64 не подходит: PCB Assist загружает в Python из KiCad свои библиотеки, собранные только для x64. Нужна сборка KiCad x86_64. Если она стоит в другой папке, укажите путь к её `bin` в `KICAD10_BIN`. Работу на компьютерах с ARM64 мы пока не проверяли.

Скачайте один из двух пакетов [v0.1.1](https://github.com/icelord75/pcb_assist/releases/tag/v0.1.1). Обе сборки без цифровой подписи.

1. **Переносимая версия.** Распакуйте архив `PCB-Assist-0.1.1-Windows-x64-Portable.zip` целиком. Запустите `PCB Assist.exe`. Можно передать путь к сохранённой плате первым аргументом. Переносимая версия не устанавливает плагин. Настройки и результаты остаются в профиле Windows.
2. **Установщик.** Закройте PCB Assist и редактор плат, запустите `PCB-Assist-0.1.1-Windows-x64-Setup.exe`. Установка в `%LOCALAPPDATA%\Programs\PCB Assist` добавляет ярлык в меню «Пуск». Отметьте плагин для KiCad. Он устанавливается в `KiCad\10.0\scripting\plugins` внутри личной папки «Документы». В [редакторе плат KiCad](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html) сохраните плату, откройте меню внешних плагинов и выберите PCB Assist. Откроется последняя сохранённая версия. Если плагина нет, проверьте пути поиска плагинов в редакторе.
3. **Проверка.** Откройте `examples\divider\divider.kicad_pcb`. Включите трассировку и запустите расчёт. В результате проверьте связность и отчёт DRC. Результаты по умолчанию находятся в `%USERPROFILE%\tmp\pcb-assist-runs`.
4. **Диагностика.** В PowerShell из папки программы выполните команды ниже. Проверка в фоновом режиме использует демонстрационные платы. Код 0 и PASS в конце журнала означают успех. Начиная с версии 0.1.1 при любом запуске создаётся ещё и `%TEMP%\pcb-assist-start.log`. Если программа не открылась, причина записана там.
5. **Откат.** Закройте приложение и редактор плат. Удалите установленную версию через «Установленные приложения». Для переносимой версии достаточно убрать папку распаковки. При необходимости верните предыдущую сборку и копию файла плагина с суффиксом `.bak-…`. Не удаляйте каталог результатов.

```powershell
$p = Start-Process '.\PCB Assist.exe' -ArgumentList '--check' -Wait -PassThru
$p.ExitCode
Get-Content "$env:TEMP\pcb-assist-check.log" -Encoding UTF8
```

## English

**Requirements.** Windows 10 x64 1903 or later, or Windows 11 x64, with [KiCad 10 x64](https://www.kicad.org/download/windows/) including Python 3.11 and pcbnew. Include the footprint and 3D libraries for library checks and detailed models. PCB Assist uses KiCad's interpreter and its own libraries. No system Python, compiler or administrator access is required for the packaged app.

**Windows on ARM64.** The ARM64 build of KiCad will not work. PCB Assist loads its own libraries into KiCad's Python, and they are built for x64 only. Use the x86_64 build of KiCad. If it is in another folder, set `KICAD10_BIN` to its `bin` directory. We have not tested PCB Assist on ARM64 computers yet.

Download either unsigned package from [v0.1.1](https://github.com/icelord75/pcb_assist/releases/tag/v0.1.1).

1. **Portable.** Extract all of `PCB-Assist-0.1.1-Windows-x64-Portable.zip`. Run `PCB Assist.exe`, optionally passing a saved board as the first argument. This version installs no plugin. Preferences and output use the Windows user profile.
2. **Setup.** Close PCB Assist and PCB Editor. Run `PCB-Assist-0.1.1-Windows-x64-Setup.exe` for a Start menu shortcut and per-user installation in `%LOCALAPPDATA%\Programs\PCB Assist`. Select the KiCad plugin to install into `KiCad\10.0\scripting\plugins` under Documents. Restart [PCB Editor](https://docs.kicad.org/10.0/en/pcbnew/pcbnew.html), save the board and select PCB Assist from the external plugins menu. Only saved edits will be present. Check the editor's plugin search paths if the entry is missing.
3. **Test.** Open `examples\divider\divider.kicad_pcb`, enable Routing and run. Inspect connectivity and KiCad DRC. Default output is `%USERPROFILE%\tmp\pcb-assist-runs`.
4. **Diagnostics.** Run the PowerShell commands above from the app directory. The headless checks use demo projects. Expect exit code 0 and PASS at the end of the log. Starting with version 0.1.1, the app also creates `%TEMP%\pcb-assist-start.log` on every launch. If the app does not open, look for the reason there.
5. **Rollback.** Close both applications. Use Windows Installed apps to uninstall Setup, or remove the portable folder. Reinstall your previous build and restore the plugin from its adjacent backup if necessary. Keep the results directory.

<a id="win11"></a>
## Проверка в Windows 11 / Windows 11 verification

**20.12.2026 · [fd117bd](https://github.com/icelord75/pcb_assist/actions/runs/50626003590) · Windows 11 x64 · VirtualBox · KiCad 10**

**RU.** Переносимая и установленная версии прошли `--check`. После обновления через установщик в редакторе плат выбрали **Инструменты → Внешние плагины → PCB Assist** и подтвердили открытие сохранённой платы. В новом окне сверили результат для шести слоёв — 28,03 мм дорожек и 4 переходных отверстия. KiCad использовал программную отрисовку. В Windows 10 интерфейс пока не проверяли.

Отдельно проверили мастер и соревнования на контрольном делителе. На 6 слоях победил seed 7, на 8 слоях — seed 42 (27,22 мм, 4 переходных). Для обоих seed на каждой плате KiCad сообщил о нуле обрывов, ошибок DRC и расхождений со схемой.

**EN.** Both portable and installed packages passed `--check`. After upgrading with the installer, we selected **Tools → External Plugins → PCB Assist** in PCB Editor and confirmed the saved board. The new window showed the six-layer result with 28.03 mm of tracks and four vias. KiCad used software rendering. Windows 10 desktop testing is still pending.

Separate wizard and seed race checks used the sample divider. Seed 7 won on six layers and seed 42 won on eight layers (27.22 mm, four vias). Both seeds on each board had zero opens, DRC errors and schematic mismatches.

### Build / Сборка

[Windows x64](https://github.com/icelord75/pcb_assist/actions/workflows/windows.yml) запускается при каждом push в `main` и вручную через **Run workflow**. Оба пакета проверяются автоматически без графического рабочего стола. Проверку меню редактора повторяйте на установленной версии.

The workflow runs on pushes to `main` and can also be started with **Run workflow**. Check the editor menu separately with the installed package.

On a clean Windows x64 checkout with KiCad 10 installed in Program Files, use PowerShell 7, MinGW-w64 GCC with windres, 7-Zip and Inno Setup 6. Run `./windows/build.ps1`. The workflow records the exact input compiler and KiCad versions. The installer and ZIP share a payload. The workflow tests both packages with the Qt offscreen platform. Plugin registration and launch arguments are tested using a loaded board and simulated dialog responses.
