"""Reusable async MCP client helper targeting Twiggy Genie's /mcp Streamable HTTP endpoint."""

from __future__ import annotations

import json
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def default_mcp_url() -> str:
    return os.getenv("MCP_BASE_URL", "http://127.0.0.1:8000/mcp").strip()


def parse_tool_result(result: Any) -> dict[str, Any]:
    """Extract a Python dict from an MCP CallToolResult."""
    structured = getattr(result, "structuredContent", None)
    if structured is None:
        structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        # FastMCP / MCPServer wraps non-object returns under 'result' sometimes
        if "result" in structured and len(structured) == 1 and isinstance(structured["result"], dict):
            return structured["result"]
        return structured

    content = getattr(result, "content", None) or []
    for block in content:
        text = getattr(block, "text", None)
        if text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
                return {"result": parsed}
            except json.JSONDecodeError:
                return {"text": text}
    return {"raw": str(result)}


@asynccontextmanager
async def open_mcp_session(
    token: str,
    mcp_url: str | None = None,
    timeout: float = 30.0,
) -> AsyncGenerator[ClientSession, None]:
    """Open an authenticated MCP ClientSession against /mcp."""
    url = mcp_url or default_mcp_url()
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(headers=headers, timeout=timeout) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                yield session


async def call_mcp_tool(
    token: str,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    mcp_url: str | None = None,
) -> dict[str, Any]:
    """Invoke a single MCP tool over /mcp and return its parsed dict payload."""
    async with open_mcp_session(token, mcp_url=mcp_url) as session:
        result = await session.call_tool(tool_name, arguments or {})
        return parse_tool_result(result)
