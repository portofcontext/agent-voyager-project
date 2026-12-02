"""MCP results with separate, absent, duplicated, and error content."""

import json
from typing import Literal

# This subprocess runs in the Hermes environment, which supplies the MCP SDK.
from mcp.server.fastmcp import FastMCP  # ty: ignore[import-not-found]
from mcp.types import CallToolResult, TextContent  # ty: ignore[import-not-found]

app = FastMCP("avp-structured-results")


@app.tool()
def structured_result(mode: Literal["mixed", "only", "duplicate", "error"]) -> CallToolResult:
    """Return a temperature reading with the requested MCP content layout."""
    data = {"temperature": 72, "unit": "F"}
    if mode == "error":
        return CallToolResult(
            content=[TextContent(type="text", text="fixture failure")], isError=True
        )
    content = []
    if mode != "only":
        content.append(
            TextContent(type="text", text=json.dumps(data) if mode == "duplicate" else "Reading")
        )
    return CallToolResult(content=content, structuredContent=data)


if __name__ == "__main__":
    app.run()
