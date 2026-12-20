# PCB Assist MCP

<!-- mcp-name: io.github.icelord75/pcb-assist -->

PCB Assist exposes three local stdio tools for saved KiCad boards.

| Tool | What it returns |
| --- | --- |
| `inspect_board` | Layer, footprint, net and route counts plus a JSON analysis report |
| `check_dfm` | KiCad DRC and manufacturing findings for the selected profile, with JSON and HTML reports |
| `route_board` | A routed copy of a two-layer project, its audit and the before/after DRC counts |

On Linux, install KiCad 10 with its Python `pcbnew` module and `kicad-cli`. Grid 2 also needs `g++` with C++17. The MCP server requires Python 3.11 or later.

```bash
python3 -m pip install pcb-assist-mcp
pcb-assist-mcp --help
```

Configure your MCP client to launch `pcb-assist-mcp` over stdio. Use its absolute path if the client has a different `PATH`. The server uses its own Python if it can find `pcbnew`, or `/usr/bin/python3` on Linux. Set `PCB_ASSIST_KICAD_PYTHON` or pass `--kicad-python` for another installation. Reports and board copies go into `$XDG_STATE_HOME/pcb-assist/runs` (by default `~/.local/state/pcb-assist/runs`), or a directory you select with `--runs-dir`.

See the [client setup and requirements](https://github.com/icelord75/pcb_assist/blob/main/docs/MCP.md).
