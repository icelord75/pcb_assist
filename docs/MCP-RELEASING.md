# Сборка и публикация PCB Assist MCP

Python-пакет `pcb-assist-mcp` версии 0.1.0 опубликован на [PyPI](https://pypi.org/project/pcb-assist-mcp/0.1.0/). Карточка локального stdio-сервера описана в [`server.json`](../server.json) и опубликована в [MCP Registry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.icelord75%2Fpcb-assist/versions/0.1.0). Пакет содержит исходники Grid 2 и ресурсы отчётов. Для работы на Linux нужны KiCad 10 и, для трассировки, C++17-компилятор.

## Собрать и проверить

Запустите сборку из корня репозитория в отдельном окружении.

```bash
python3 -m venv build/mcp-build
build/mcp-build/bin/python -m pip install build twine
build/mcp-build/bin/python -m build --outdir build/mcp-dist
build/mcp-build/bin/python -m twine check --strict build/mcp-dist/*.whl build/mcp-dist/*.tar.gz
```

Для проверки установите wheel в отдельное окружение, например `build/mcp-smoke`, и прогоните существующий тест stdio через установленную команду. Тестовое окружение с pytest должно иметь доступ к KiCad и MCP SDK.

```bash
python3 -m venv build/mcp-smoke
build/mcp-smoke/bin/python -m pip install build/mcp-dist/*.whl
/usr/bin/python3 -m venv --system-site-packages build/mcp-tests
build/mcp-tests/bin/python -m pip install -r requirements-mcp.txt pytest
PCB_ASSIST_TEST_EXECUTABLE="$PWD/build/mcp-smoke/bin/pcb-assist-mcp" \
  build/mcp-tests/bin/python -m pytest -q tests/test_mcp_server.py
```

При нестандартной установке задайте путь к Python KiCad в `PCB_ASSIST_KICAD_PYTHON`. Пример подключения и демоплата описаны в [инструкции MCP](MCP.md).

Плагин для Claude Code находится в `plugins/pcb-assist`, плагин для Codex — в `plugins/pcb-assist-codex`. При обновлении версии сервера в Claude-плагине обновите зависимость в его `pyproject.toml` и выполните `uv lock --project plugins/pcb-assist`. При сборке архива из репозитория сохраните `plugins/` и корневые манифесты каталогов `.claude-plugin/marketplace.json` и `.agents/plugins/marketplace.json`.

## Опубликовать

1. Загрузите wheel и sdist в PyPI под учётной записью владельца проекта. [Инструкция PyPI](https://packaging.python.org/en/latest/tutorials/packaging-projects/#uploading-the-distribution-archives)

   ```bash
   build/mcp-build/bin/python -m twine upload build/mcp-dist/*.whl build/mcp-dist/*.tar.gz
   ```

2. Установите `mcp-publisher` и войдите через GitHub под учётной записью с доступом к namespace `io.github.icelord75`. Реестр проверит, что опубликованный пакет содержит строку `mcp-name: io.github.icelord75/pcb-assist` в описании PyPI. Она задана в [описании пакета](PYPI.md). [MCP Registry Quickstart](https://modelcontextprotocol.io/registry/quickstart)

   ```bash
   mcp-publisher login github
   mcp-publisher publish
   ```

3. Проверьте, что опубликованная карточка ссылается на `pcb-assist-mcp` нужной версии. Версию сервера обновляйте в `pyproject.toml` и `server.json`. У плагинов свои версии в манифестах Codex и Claude Code.
