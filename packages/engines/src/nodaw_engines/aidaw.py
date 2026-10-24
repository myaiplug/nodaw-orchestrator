"""AI DAW adapter (heshengtao/ai-daw, checked at v1.5.2).

Verified from the repository (README, skills/aidaw/SKILL.md, src-tauri/src/mcp.rs):
- The running app serves MCP over streamable HTTP on 127.0.0.1. The URL is written to
  <config>/com.aidaw.app/mcp-url while the app runs (Linux ~/.config, macOS ~/Library/Application Support,
  Windows %APPDATA%).
- Tools and argument structs used here: get_project_overview, set_tempo {bpm}, add_track {name},
  set_gain {track, gain_db}, set_pan {track, pan}, add_effect {track, plugin_id},
  import_audio {path, track, start}, separate_stems {track, model?},
  export_wav {path, sample_rate?, start_beat?, end_beat?, tracks?},
  master_project {path, target_lufs?=-14, ceiling_dbtp?=-1, stereo_width?=1}.
  Gateway tools aidaw_help(topic) and aidaw_call(op, args) also exist.
- CLI: `aidaw status`, `aidaw call <tool> --json '{...}'`.
Return payloads were not checked, so results are passed through as the server sends them.
AI DAW was not run on this machine.
"""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any

import httpx

from nodaw_engines.base import (
    Asset, Capability, EngineAdapter, EngineError, EngineHealth, Progress, RenderRequest, ensure_parent, report,
)
from nodaw_engines.mcp_http import McpError, McpHttpClient


def config_dir() -> Path:
    system = platform.system()
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "com.aidaw.app"
    if system == "Windows":
        return Path(os.environ.get("APPDATA", Path.home())) / "com.aidaw.app"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "com.aidaw.app"


def discover_url() -> str | None:
    if os.environ.get("AIDAW_MCP_URL"):
        return os.environ["AIDAW_MCP_URL"]
    f = config_dir() / "mcp-url"
    return f.read_text("utf-8").strip() if f.exists() else None


class AiDawAdapter(EngineAdapter):
    id = "aidaw"
    name = "AI DAW"
    capabilities = frozenset({Capability.ARRANGE, Capability.MIX, Capability.PLUGIN_INSERT, Capability.MASTER, Capability.RENDER, Capability.SPLIT, Capability.ANALYZE, Capability.TRANSPORT})
    verified = "heshengtao/ai-daw v1.5.2 README, SKILL.md, src-tauri/src/mcp.rs"

    def __init__(self, url: str | None = None):
        self.url = url
        self._mcp: McpHttpClient | None = None

    def _client(self) -> McpHttpClient:
        url = self.url or discover_url()
        if not url:
            raise EngineError(self.id, f"AI DAW is not running (no {config_dir() / 'mcp-url'}, no $AIDAW_MCP_URL)")
        if self._mcp is None or self._mcp.url != url:
            self._mcp = McpHttpClient(url)
        return self._mcp

    async def health(self) -> EngineHealth:
        try:
            overview = await self.execute("get_project_overview")
            name = overview.get("name") if isinstance(overview, dict) else None
            return self._health(True, f"project {name!r}" if name else "connected")
        except EngineError as exc:
            return self._health(False, str(exc))

    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        try:
            return await self._client().call_tool(command, params or {})
        except (McpError, httpx.HTTPError) as exc:
            raise EngineError(self.id, f"{command}: {exc}") from exc

    async def render(self, req: RenderRequest, progress: Progress | None = None) -> Asset:
        path = str(ensure_parent(req.output))
        await report(progress, 0.05, "export started")
        if req.master:
            res = await self.execute("master_project", {"path": path, "target_lufs": req.target_lufs, "ceiling_dbtp": req.ceiling_dbtp})
        else:
            res = await self.execute("export_wav", {"path": path, "sample_rate": req.sample_rate})
        await report(progress, 1.0, "export done")
        return Asset(path=path, label="AI DAW master" if req.master else "AI DAW export", meta={"report": res} if isinstance(res, dict) else {})

    async def split(self, source: str, progress: Progress | None = None) -> list[Asset]:
        """Separate stems. `source` is an AI DAW track id, or an audio path imported onto a new track."""
        if source.isdigit():
            track = int(source)
        else:
            created = await self.execute("add_track", {"name": Path(source).stem})
            track = int(created["id"] if isinstance(created, dict) else created)
            await self.execute("import_audio", {"path": source, "track": track, "start": 0.0})
        await report(progress, 0.1, "separating")
        res = await self.execute("separate_stems", {"track": track})
        await report(progress, 1.0, "separated")
        return [Asset(path=f"aidaw://track/{track}", kind="stem", meta={"result": res})]

    async def close(self) -> None:
        if self._mcp:
            await self._mcp.close()
