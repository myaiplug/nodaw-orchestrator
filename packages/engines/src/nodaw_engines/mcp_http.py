"""Minimal MCP client for the streamable HTTP transport (JSON or SSE replies).

Enough for tools/list and tools/call against a local server. Not a full MCP implementation:
no server-initiated requests, no resumption.
"""

from __future__ import annotations

import itertools
import json
from typing import Any

import httpx

PROTOCOL = "2025-06-18"


class McpError(RuntimeError):
    pass


class McpHttpClient:
    def __init__(self, url: str, timeout: float = 120.0, client: httpx.AsyncClient | None = None):
        self.url = url
        self._client = client or httpx.AsyncClient(timeout=timeout)
        self._ids = itertools.count(1)
        self.session_id: str | None = None
        self._initialized = False

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
            headers["MCP-Protocol-Version"] = PROTOCOL
        r = await self._client.post(self.url, json=payload, headers=headers)
        r.raise_for_status()
        self.session_id = r.headers.get("mcp-session-id", self.session_id)
        if "id" not in payload:
            return None
        ctype = r.headers.get("content-type", "")
        if ctype.startswith("text/event-stream"):
            for line in r.text.splitlines():
                if line.startswith("data:"):
                    msg = json.loads(line[5:].strip())
                    if msg.get("id") == payload["id"]:
                        return msg
            raise McpError("no reply in event stream")
        return r.json()

    async def request(self, method: str, params: dict[str, Any] | None = None) -> Any:
        if not self._initialized and method != "initialize":
            await self.initialize()
        msg = await self._post({"jsonrpc": "2.0", "id": next(self._ids), "method": method, "params": params or {}})
        if msg is None:
            return None
        if msg.get("error"):
            raise McpError(msg["error"].get("message", str(msg["error"])))
        return msg.get("result")

    async def initialize(self) -> Any:
        res = await self.request("initialize", {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "nodaw", "version": "0.1.0"}})
        await self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})
        self._initialized = True
        return res

    async def list_tools(self) -> list[dict[str, Any]]:
        return (await self.request("tools/list")).get("tools", [])

    async def call_tool(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        res = await self.request("tools/call", {"name": name, "arguments": arguments or {}})
        if res and res.get("isError"):
            raise McpError(_text(res))
        if res and "structuredContent" in res:
            return res["structuredContent"]
        text = _text(res)
        try:
            return json.loads(text)
        except (TypeError, ValueError):
            return text

    async def close(self) -> None:
        await self._client.aclose()


def _text(res: dict[str, Any] | None) -> str:
    if not res:
        return ""
    return "\n".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
