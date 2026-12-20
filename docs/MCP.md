# PCB Assist MCP

PCB Assist MCP работает локально через `stdio` с сохранёнными файлами `.kicad_pcb`. Сервер версии 0.1.0 опубликован на [PyPI](https://pypi.org/project/pcb-assist-mcp/0.1.0/) и зарегистрирован как [`io.github.icelord75/pcb-assist`](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.icelord75%2Fpcb-assist/versions/0.1.0) в MCP Registry.

| Инструмент | Результат |
| --- | --- |
| `inspect_board(board)` | Число слоёв, компонентов, цепей, сегментов и переходов, размеры, замечания и полный JSON анализа |
| `check_dfm(board, profile)` | DRC и DFM по [профилю производства](../assets/fabricators.json), до 50 находок с координатами в ответе, полный JSON и HTML. Для DFM нужен соседний `.kicad_pro`. Поле `complete` показывает, завершились ли проверки. |
| `route_board(board, seed=7, reroute=false, smooth=false)` | Копия двухслойной платы, DRC до и после, метрики и HTML. Grid 2 использует `grid2.json` рядом с платой, если он есть. Для замены имеющихся незаблокированных дорожек и переходов на копии укажите `reroute=true`. Поле `audit_passed` показывает результат итоговой проверки. |

MCP сохраняет каждый запуск в отдельной папке. DFM и трассировка работают с копиями проекта. Пути к файлам отчётов и папке запуска возвращаются в ответе. `board` принимает абсолютные пути и пути относительно рабочего каталога сервера.

## Подключение на Linux

Нужны KiCad 10 с Python-модулем `pcbnew` и `kicad-cli`, Python 3.11+, а для Grid 2 — компилятор `g++` с C++17. Если установлен `uv`, подключите опубликованный сервер к Codex напрямую.

```bash
codex mcp add pcb-assist -- uvx pcb-assist-mcp@0.1.0
```

### Подключение Codex из исходников

Запустите команды из корня репозитория. Если KiCad привязан к другому Python, используйте этот интерпретатор для создания окружения.

```bash
/usr/bin/python3 -c 'import pcbnew; print(pcbnew.Version())'
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements-mcp.txt
```

Для подключения только в этом доверенном проекте добавьте блок в `.codex/config.toml`, указав абсолютные пути своего репозитория.

```toml
[mcp_servers.pcb-assist]
command = "/path/to/pcb_assist/.venv/bin/python"
args = ["-B", "/path/to/pcb_assist/src/mcp_server.py", "--runs-dir", "/path/to/pcb_assist/build/mcp-runs"]
cwd = "/path/to/pcb_assist"
tool_timeout_sec = 7300
```

`codex mcp get pcb-assist` проверяет регистрацию. В новой сессии Codex попросите проанализировать `examples/divider/divider.kicad_pcb`, проверить её по профилю `rezonit-2-18-adv` и запустить Grid 2 с seed 7. Тест через MCP SDK можно запустить командой `.venv/bin/python -m pytest -q tests/test_mcp_server.py`, если установлен pytest.

Для отключения удалите блок `[mcp_servers.pcb-assist]` из конфигурации проекта. Папки запусков можно сохранить для просмотра отчётов.

## Плагины Codex и Claude Code

Оба плагина используют сервер PCB Assist MCP 0.1.0 и добавляют навык PCB Assist. Если вы уже подключили MCP напрямую, выберите один способ подключения, чтобы инструменты не дублировались.

Для Codex установите сервер и проверьте, что `pcb-assist-mcp` доступна в `PATH` клиента.

```bash
uv tool install pcb-assist-mcp==0.1.0
codex plugin marketplace add icelord75/pcb_assist
codex plugin add pcb-assist@pcb-assist-tools
```

Для Claude Code нужен [uv](https://docs.astral.sh/uv/getting-started/installation/) в `PATH` клиента. Плагин запускает свой `server.py` в изолированном окружении. При первом запуске uv может загрузить сервер и зависимости с PyPI по версиям и контрольным суммам из `uv.lock`.

```bash
claude plugin marketplace add https://github.com/icelord75/pcb_assist.git
claude plugin install pcb-assist@pcb-assist-tools
```

В новой сессии Codex выберите навык `pcb-assist:pcb-assist` через `$`. В Claude Code вызовите `/pcb-assist:pcb-assist`. Передайте абсолютный путь к плате и нужное действие. Установленный сервер хранит отчёты и копии в `$XDG_STATE_HOME/pcb-assist/runs` или, по умолчанию, в `~/.local/state/pcb-assist/runs`. Если KiCad установлен отдельно от системного Python, передайте путь к его интерпретатору в `PCB_ASSIST_KICAD_PYTHON`.
