"""Launch the locked PCB Assist MCP package from Claude Code."""

import os

from pcb_assist_mcp.runtime.src.mcp_server import main


if __name__ == "__main__":
    project = os.environ.get("CLAUDE_PROJECT_DIR")
    if project:
        os.chdir(project)
    main()
