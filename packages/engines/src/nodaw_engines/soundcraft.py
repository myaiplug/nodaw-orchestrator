"""SoundCraft adapter.

Verified against the SoundCraft sources (apps/soundcraft-cli/src/main.rs, crates/automation/src/lib.rs,
crates/automation/src/mcp.rs at commit ef646cf):
- Control channel: TCP on 127.0.0.1, port 7979 or $SOUNDCRAFT_CONTROL_PORT, one JSON object per line.
  Request {"id", "method", "params"}; reply {"result": ...} or {"error": "..."}.
- Engine commands go through method "engine.execute" with {"command": ID, "params": {...}}.
- Headless: `soundcraft-cli run --demo|--in S.scraft --cmd ID=JSON ... --bounce OUT`.
- Bounce command id: file.bounce_mix {path, start: {seconds}, end: {seconds}, bit_depth}.
- MCP: `soundcraft-cli mcp` on stdio (the agents server can mount it as an MCP tool source).
Not run on this machine. SoundCraft was read, not executed.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import os
import shutil
from typing import Any

from nodaw_engines.base import (
    Asset, Capability, EngineAdapter, EngineError, EngineHealth, Progress, RenderRequest, ensure_parent, report,
)


class SoundCraftAdapter(EngineAdapter):
    id = "soundcraft"
    name = "SoundCraft"
    capabilities = frozenset({Capability.MIX, Capability.PLUGIN_INSERT, Capability.RENDER, Capability.APPLY_RECIPE, Capability.ARRANGE, Capability.TRANSPORT})
    verified = "storytold/soundcraft@ef646cf sources (control channel, CLI, MCP tool list)"

    def __init__(self, host: str = "127.0.0.1", port: int | None = None, cli: str | None = None, timeout: float = 120.0):
        self.host = host
        self.port = int(port or os.environ.get("SOUNDCRAFT_CONTROL_PORT", 7979))
        self.cli = cli or shutil.which("soundcraft-cli")
        self.timeout = timeout
        self._ids = itertools.count(1)
        self._conn: tuple[asyncio.StreamReader, asyncio.StreamWriter] | None = None
        self._lock = asyncio.Lock()

    async def _connect(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        if self._conn is None or self._conn[1].is_closing():
            try:
                self._conn = await asyncio.wait_for(asyncio.open_connection(self.host, self.port), 0.8)
            except (OSError, asyncio.TimeoutError) as exc:
                raise EngineError(self.id, f"cannot reach SoundCraft at {self.host}:{self.port} ({exc})") from exc
        return self._conn

    async def call(self, method: str, params: dict[str, Any] | None = None) -> Any:
        async with self._lock:
            reader, writer = await self._connect()
            line = json.dumps({"id": next(self._ids), "method": method, "params": params or {}}) + "\n"
            writer.write(line.encode())
            await writer.drain()
            raw = await asyncio.wait_for(reader.readline(), self.timeout)
            if not raw:
                self._conn = None
                raise EngineError(self.id, "connection closed")
            reply = json.loads(raw)
            if "error" in reply and reply["error"] is not None:
                raise EngineError(self.id, str(reply["error"]))
            return reply.get("result")

    async def health(self) -> EngineHealth:
        try:
            await self.call("session.inspect")
            return self._health(True, f"control channel {self.host}:{self.port}")
        except EngineError as exc:
            hint = f"; headless CLI at {self.cli}" if self.cli else "; soundcraft-cli not on PATH"
            return self._health(False, str(exc) + hint)

    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        return await self.call("engine.execute", {"command": command, "params": params or {}})

    async def apply(self, exports: dict[str, Any], progress: Progress | None = None) -> list[Any]:
        cmds = exports.get("commands", [])
        out = []
        for i, c in enumerate(cmds):
            out.append(await self.execute(c["command"], c.get("params")))
            await report(progress, (i + 1) / max(1, len(cmds)), c["command"])
        return out

    async def render(self, req: RenderRequest, progress: Progress | None = None) -> Asset:
        path = ensure_parent(req.output)
        params: dict[str, Any] = {"path": str(path), "bit_depth": str(req.bit_depth)}
        if req.start_s is not None:
            params["start"] = {"seconds": req.start_s}
        if req.end_s is not None:
            params["end"] = {"seconds": req.end_s}
        await report(progress, 0.05, "bounce started")
        await self.execute("file.bounce_mix", params)
        await report(progress, 1.0, "bounce done")
        return Asset(path=str(path), label="SoundCraft bounce")

    def headless_args(self, exports: dict[str, Any], bounce: str, session: str | None = None) -> list[str]:
        """argv for a one-shot headless run of translator commands (no app needed)."""
        if not self.cli:
            raise EngineError(self.id, "soundcraft-cli not found on PATH")
        args = [self.cli, "run", *(["--in", session] if session else ["--demo"])]
        for c in exports.get("commands", []):
            args += ["--cmd", f"{c['command']}={json.dumps(c.get('params', {}), separators=(',', ':'))}"]
        return args + ["--bounce", bounce]

    async def close(self) -> None:
        if self._conn:
            self._conn[1].close()
            self._conn = None
