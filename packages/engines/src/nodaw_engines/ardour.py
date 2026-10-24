"""Ardour adapter: OSC for strip state, Lua for plugin insertion and export.

Verified against the Ardour manual (OSC: Controlling Ardour with OSC, default UDP port 3819) and the
Lua bindings reference. OSC cannot insert plugins, so the translator's Lua script does that part.
OSC is fire and forget over UDP: health() can only confirm a reply when feedback is enabled with
/set_surface, so "available" means a reply arrived on the feedback port. Ardour was not run here.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import socket
import tempfile
from pathlib import Path
from typing import Any

from nodaw_engines.base import (
    Asset, Capability, EngineAdapter, EngineError, EngineHealth, Progress, RenderRequest, ensure_parent, report,
)
from nodaw_engines.osc import OscSender

class ArdourAdapter(EngineAdapter):
    id = "ardour"
    name = "Ardour"
    capabilities = frozenset({Capability.MIX, Capability.APPLY_RECIPE, Capability.TRANSPORT, Capability.PLUGIN_INSERT})
    verified = "Ardour 8 manual (OSC paths, port 3819) and Lua bindings docs; not executed"

    def __init__(self, host: str = "127.0.0.1", port: int | None = None, lua_runner: str | None = None):
        self.host = host
        self.port = int(port or os.environ.get("ARDOUR_OSC_PORT", 3819))
        self.lua_runner = lua_runner or shutil.which("ardour8-lua") or shutil.which("ardour9-lua")
        self.osc = OscSender(self.host, self.port)

    async def health(self) -> EngineHealth:
        listen = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        listen.bind(("127.0.0.1", 0))
        listen.setblocking(False)
        reply_port = listen.getsockname()[1]
        try:
            # /set_surface: bank 0, strip types 159, feedback 7, gainmode 0, send page 0, plugin page 0, reply port.
            self.osc.send("/set_surface", [0, 159, 7, 0, 0, 0, reply_port])
            loop = asyncio.get_running_loop()
            data = await asyncio.wait_for(loop.sock_recv(listen, 2048), 0.6)
            return self._health(True, f"OSC feedback from {self.host}:{self.port} ({len(data)} bytes)")
        except (asyncio.TimeoutError, OSError):
            runner = f"; Lua runner {self.lua_runner}" if self.lua_runner else "; no ardour8-lua on PATH"
            return self._health(False, f"no OSC reply on {self.host}:{self.port}. Enable OSC in Preferences > Control Surfaces{runner}")
        finally:
            listen.close()

    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        """command is an OSC path, params {"args": [...]}."""
        if not command.startswith("/"):
            raise EngineError(self.id, "commands are OSC paths, such as /strip/gain")
        self.osc.send(command, list((params or {}).get("args", [])))
        return {"sent": command}

    async def apply(self, exports: dict[str, Any], progress: Progress | None = None) -> list[Any]:
        out: list[Any] = []
        lua = exports.get("lua")
        if lua:
            out.append(await self.run_lua(lua))
            await report(progress, 0.5, "lua applied")
        msgs = exports.get("osc", {}).get("messages", [])
        for i, m in enumerate(msgs):
            out.append(await self.execute(m["path"], {"args": m["args"]}))
            await report(progress, 0.5 + 0.5 * (i + 1) / max(1, len(msgs)), m["path"])
        return out

    async def run_lua(self, script: str, session: str | None = None) -> dict[str, Any]:
        """Run a script with the headless Lua interpreter when installed; otherwise write it for the
        user to paste into Window > Scripting."""
        path = Path(tempfile.mkstemp(prefix="nodaw-", suffix=".lua")[1])
        path.write_text(script, encoding="utf-8")
        if not self.lua_runner:
            return {"ran": False, "script": str(path), "hint": "Open Window > Scripting in Ardour and run this file"}
        proc = await asyncio.create_subprocess_exec(self.lua_runner, *( [session] if session else []), str(path),
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, err = await proc.communicate()
        if proc.returncode:
            raise EngineError(self.id, f"lua failed: {err.decode(errors='replace')[-400:]}")
        return {"ran": True, "script": str(path), "stdout": out.decode(errors="replace")[-2000:]}

    async def render(self, req: RenderRequest, progress: Progress | None = None) -> Asset:
        raise EngineError(self.id, "export needs a session file and ardour8-export; see NEXT_STEPS.md")

    async def close(self) -> None:
        self.osc.close()


def export_command(session_dir: str, snapshot: str, output: str) -> list[str]:
    """argv for Ardour's bundled headless exporter (ardour8-export ships with Ardour 8 builds)."""
    exe = shutil.which("ardour8-export") or "ardour8-export"
    ensure_parent(output)
    return [exe, "-o", output, session_dir, snapshot]
