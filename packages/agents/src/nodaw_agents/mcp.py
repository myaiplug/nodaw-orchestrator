"""MCP stdio server that exposes the crew to any MCP client (Claude Desktop, Cursor, AI DAW's own agent).

It proxies to a running agents server over HTTP, so the HUD and MCP clients see the same runs.
Minimal hand written implementation of MCP 2025-06-18: initialize, tools/list, tools/call, ping.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

import httpx

TOOLS = [
    {"name": "do_your_thing", "description": "Start the full orchestrator from an idea. Stops for approval.",
     "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "hum_path": {"type": "string"},
                                                      "reference_path": {"type": "string"}, "duration_s": {"type": "number"}}}},
    {"name": "run_status", "description": "Get a run's state and step log.",
     "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "undo", "description": "Undo a step (default the last one) of a run awaiting approval.",
     "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}, "step_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "resume", "description": "Re-run production from the first undone step.",
     "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "approve", "description": "Approve a run. The Librarian files the deliverables.",
     "inputSchema": {"type": "object", "properties": {"run_id": {"type": "string"}}, "required": ["run_id"]}},
    {"name": "list_roles", "description": "List the nine crew roles and their tools.", "inputSchema": {"type": "object", "properties": {}}},
]


def _call(http: httpx.Client, name: str, args: dict[str, Any]) -> Any:
    if name == "do_your_thing":
        r = http.post("/api/runs", json=args)
    elif name == "run_status":
        r = http.get(f"/api/runs/{args['run_id']}")
    elif name == "undo":
        r = http.post(f"/api/runs/{args['run_id']}/undo", json={"step_id": args.get("step_id")})
    elif name in {"resume", "approve"}:
        r = http.post(f"/api/runs/{args['run_id']}/{name}")
    elif name == "list_roles":
        r = http.get("/api/roles")
    else:
        raise ValueError(f"unknown tool {name}")
    if r.status_code >= 400:
        raise ValueError(r.json().get("detail", r.text))
    return r.json()


def handle(http: httpx.Client, msg: dict[str, Any]) -> dict[str, Any] | None:
    mid, method = msg.get("id"), msg.get("method")
    if mid is None:
        return None  # notification
    if method == "initialize":
        result: Any = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                       "serverInfo": {"name": "nodaw-agents", "version": "0.1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        p = msg.get("params") or {}
        try:
            data = _call(http, p.get("name", ""), p.get("arguments") or {})
            result = {"content": [{"type": "text", "text": json.dumps(data)}], "structuredContent": data if isinstance(data, dict) else {"items": data}}
        except (ValueError, KeyError, httpx.HTTPError) as exc:
            result = {"content": [{"type": "text", "text": str(exc)}], "isError": True}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(url: str | None = None, stdin=sys.stdin, stdout=sys.stdout) -> None:
    base = url or os.environ.get("NODAW_AGENTS_URL", "http://127.0.0.1:8720")
    with httpx.Client(base_url=base, timeout=30) as http:
        for line in stdin:
            if not line.strip():
                continue
            try:
                reply = handle(http, json.loads(line))
            except json.JSONDecodeError:
                reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
            if reply is not None:
                stdout.write(json.dumps(reply) + "\n")
                stdout.flush()
