---
name: pcb-assist
description: Inspect saved KiCad boards, check DFM and route two-layer copies using PCB Assist.
---

Use the PCB Assist MCP tools with an absolute path to a saved `.kicad_pcb` file.

1. For inspection, call `inspect_board`. Report layer, component and net counts and any relevant issues.
2. For DFM, call `check_dfm` with the requested fabricator profile ID. If the profile is unknown, determine the intended fabricator, layer count and process before choosing an ID. Summarize findings by severity and link the HTML report. If `complete` is false, report why the checks stopped.
3. For routing, use `route_board` on a two-layer board. Set `reroute=true` only when the user asks to replace existing unlocked copper on the copy. Report open connections and DRC violations before and after, and link the routed copy and its audit. If `audit_passed` is false, describe the remaining issues.
