#!/bin/sh
if ! command -v pcb-assist-mcp >/dev/null 2>&1; then
    printf '%s\n' 'PCB Assist MCP is missing. Install pcb-assist-mcp and make it available on PATH.' >&2
    exit 127
fi
exec pcb-assist-mcp
