"""
mcp_server.py — the two agent tools over MCP (stdio).

    python daw_project/mcp_server.py <project directory>

The project directory is created (an empty song at 120 BPM) if it does not exist yet. The tool
descriptions are agent.TOOLS, so a client sees exactly what agent.describe() measures.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import agent  # noqa: E402
from project import FILE, Project  # noqa: E402

DESCRIPTIONS = {t["name"]: t["description"] for t in agent.TOOLS}


def build(directory: str | Path, author: str = "agent") -> FastMCP:
    directory = Path(directory)
    if not (directory / FILE).exists():
        Project.new().save(directory)
    server = FastMCP("agent-daw")

    @server.tool(description=DESCRIPTIONS["search_api"])
    def search_api(query: str = "", limit: int = 8) -> list:
        return agent.search_api(query, limit)

    @server.tool(description=DESCRIPTIONS["execute"])
    def execute(code: str, label: str = "", dry_run: bool = False) -> dict:
        return agent.execute(directory, code, author=author, label=label, dry_run=dry_run)

    return server


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(sys.argv[1]).run()
