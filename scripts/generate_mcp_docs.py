#!/usr/bin/env python3
"""Generate docs/mcp/tools.md and docs/mcp/tools/{name}.md from app.mcp.catalog.

Run from repo root: PYTHONPATH=. python3 scripts/generate_mcp_docs.py
"""
from __future__ import annotations

from pathlib import Path

from app.mcp.catalog import TOOLS, render_all_tools_markdown, render_tool_markdown


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    out_dir = root / "docs" / "mcp" / "tools"
    out_dir.mkdir(parents=True, exist_ok=True)
    (root / "docs" / "mcp" / "tools.md").write_text(render_all_tools_markdown(), encoding="utf-8")
    for t in TOOLS:
        (out_dir / f"{t['name']}.md").write_text(render_tool_markdown(t) + "\n", encoding="utf-8")
    print(f"Wrote {len(TOOLS)} tool docs under {out_dir}")


if __name__ == "__main__":
    main()
