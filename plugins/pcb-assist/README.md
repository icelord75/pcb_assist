# PCB Assist

PCB Assist inspects saved KiCad boards, runs design-rule and manufacturing checks, and routes copies of two-layer projects with Grid 2. It returns counts and diagnostics to the client and writes full JSON and HTML reports locally. Routing returns the path to a new board, with before and after design-rule counts.

## Setup

Install KiCad 10 on Linux with the `pcbnew` Python module and `kicad-cli`. Grid 2 also needs `g++` with C++17 support. Install Python 3.11 or later and [uv](https://docs.astral.sh/uv/getting-started/installation/). Restart Claude Code so it can find uv on its `PATH`. If KiCad uses a different Python interpreter, set `PCB_ASSIST_KICAD_PYTHON` to its absolute path.

Claude Code starts the bundled `server.py` with uv. On the first launch, uv can fetch the [PCB Assist MCP package](https://pypi.org/project/pcb-assist-mcp/0.1.0/) and its dependencies from PyPI using the included lockfile. uv needs a Python interpreter already installed.

In a Claude Code session, install the plugin from the PCB Assist marketplace.

```text
/plugin install pcb-assist --marketplace icelord75/pcb_assist
```

For Codex, see the [installation guide](https://github.com/icelord75/pcb_assist/blob/main/docs/MCP.md).

## Use

Give the PCB Assist skill the absolute path of a saved `.kicad_pcb` file and ask it to inspect the board, run DFM with a named fabrication profile, or route a two-layer copy. For example, ask it to inspect the [sample voltage divider](https://github.com/icelord75/pcb_assist/tree/main/examples/divider), check it with the `rezonit-2-18-adv` profile, and route a copy with seed 7.

## Data handling

The local MCP server reads the specified KiCad board and associated project files. It runs KiCad and Grid 2 locally, writes reports and board copies to `~/.local/state/pcb-assist/runs` by default, and returns summaries and output paths to the client. The MCP server makes no network requests. Local copies and reports remain on disk until you remove them.
