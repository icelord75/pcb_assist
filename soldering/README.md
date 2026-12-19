# Помощник по пайке / Soldering assistant

Откройте **[solder.html](solder.html)** с диска и выберите учебный делитель. Интернет и сервер не нужны. Стрелки меняют шаг, пробел отмечает установленную деталь. Отметки сохраняются в браузере, если доступно локальное хранилище.

В PCB Assist нажмите **Помощник по пайке → Использовать встроенный помощник → Экспортировать**. Передайте на телефон только файл `.solder.html`. Для общего списка включите **Добавить копию в общий каталог**. Он хранится отдельно от учебной страницы в папке вывода, по умолчанию в `~/tmp/pcb-assist-runs/solder-catalog/`. Проверяйте полярность по документации детали.

[Настройки, порядок сборки и проверки](solder-helper/README.md) · [Экспорт из GUI](../docs/GUI.md#solder-export)

## English

Open **[solder.html](solder.html)** locally and select the sample voltage divider. No server or network connection is needed. The assembly page is in Russian. Arrow keys move between steps. Space marks a part fitted. Progress is local to the browser when storage is available.

In PCB Assist choose **Soldering assistant → Use bundled assistant → Export**. Copy the standalone `.solder.html` file to your phone. **Add a copy to the shared catalog** creates a separate local collection under the output directory, by default `~/tmp/pcb-assist-runs/solder-catalog/`. Check component orientation against the datasheet before soldering.

## Tests / Проверка

Run from the repository root. The browser test needs Node.js, playwright-core and a local Chromium executable. Optional additional arguments are standalone assembly pages.

```sh
python3 -B -m pytest soldering/solder-helper/tests tests/test_solder.py
CHROMIUM=/path/to/chromium node soldering/solder-helper/tests/browser.cjs
```
