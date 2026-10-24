"""LMMS adapter: headless render of .mmp/.mmpz projects.

Verified against LMMS src/core/main.cpp (master): `lmms render <project> -o <path> -f wav|flac|ogg|mp3
-s <rate> [-a]`, and `rendertracks` for per-track stems. LMMS has no live control API, so execute()
only accepts "render" and "rendertracks". LMMS was not run on this machine.
"""

from __future__ import annotations

import asyncio
import re
import shutil
from pathlib import Path
from typing import Any

from nodaw_engines.base import (
    Asset, Capability, EngineAdapter, EngineError, EngineHealth, Progress, RenderRequest, ensure_parent, report,
)

_PCT = re.compile(rb"(\d{1,3})\s*%")


class LmmsAdapter(EngineAdapter):
    id = "lmms"
    name = "LMMS"
    capabilities = frozenset({Capability.RENDER})
    verified = "LMMS src/core/main.cpp CLI usage text; not executed"

    def __init__(self, exe: str | None = None, project: str | None = None):
        self.exe = exe or shutil.which("lmms")
        self.project = project

    async def health(self) -> EngineHealth:
        if not self.exe:
            return self._health(False, "lmms not on PATH")
        proc = await asyncio.create_subprocess_exec(self.exe, "--version", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await proc.communicate()
        first = out.decode(errors="replace").strip().splitlines()[:1]
        return self._health(proc.returncode == 0, "cli", first[0] if first else None)

    def argv(self, project: str, req: RenderRequest, tracks: bool = False) -> list[str]:
        if not self.exe:
            raise EngineError(self.id, "lmms not on PATH")
        fmt = Path(req.output).suffix.lstrip(".").lower() or "wav"
        if fmt not in {"wav", "flac", "ogg", "mp3"}:
            raise EngineError(self.id, f"unsupported format {fmt}")
        args = [self.exe, "rendertracks" if tracks else "render", project, "-o", req.output, "-f", fmt, "-s", str(req.sample_rate)]
        if req.bit_depth == 32:
            args.append("-a")
        return args

    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        if command not in {"render", "rendertracks"}:
            raise EngineError(self.id, "LMMS supports only render and rendertracks")
        p = dict(params or {})
        req = RenderRequest(output=p.pop("output"), **{k: v for k, v in p.items() if k in RenderRequest.model_fields and k != "output"})
        return await self._run(self.argv(p.get("project") or self.project or "", req, command == "rendertracks"), None)

    async def render(self, req: RenderRequest, progress: Progress | None = None) -> Asset:
        if not self.project:
            raise EngineError(self.id, "no LMMS project configured")
        ensure_parent(req.output)
        await self._run(self.argv(self.project, req), progress)
        return Asset(path=req.output, label="LMMS render")

    async def _run(self, argv: list[str], progress: Progress | None) -> dict[str, Any]:
        proc = await asyncio.create_subprocess_exec(*argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        assert proc.stdout is not None
        tail = b""
        while chunk := await proc.stdout.read(256):
            tail = (tail + chunk)[-4000:]
            for m in _PCT.finditer(chunk):
                await report(progress, int(m.group(1)) / 100, "rendering")
        if await proc.wait():
            raise EngineError(self.id, tail.decode(errors="replace")[-400:])
        return {"argv": argv}
