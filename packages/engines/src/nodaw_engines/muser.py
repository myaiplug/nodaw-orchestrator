"""The Muser studio server adapter (/workspace/the-muser, branch studio-frontend, port 8765).

Verified against studio/server/app.py and engine.py in that repo:
POST /api/generate {prompt, lyrics, duration_s 4..240, bpm?, key, title, force_demo} -> {job_id}
POST /api/tracks/{tid}/split {mode: 4stem|2stem} -> {job_id}
POST /api/mix {track_id, stems[...], master_gain_db, normalize} -> {job_id}
POST /api/export {track_id, formats, include_stems, title, artist, normalize} -> {job_id}
GET  /api/jobs/{jid} -> {status: queued|running|done|error, message, result, error}
"""

from __future__ import annotations

import asyncio
import os
from typing import Any

import httpx

from nodaw_engines.base import (
    Asset, Capability, EngineAdapter, EngineError, EngineHealth, GenerateRequest, MixSettings, Progress, report,
)


class MuserAdapter(EngineAdapter):
    id = "muser"
    name = "The Muser"
    capabilities = frozenset({Capability.GENERATE, Capability.SPLIT, Capability.MIX, Capability.RENDER})
    verified = "the-muser studio/server/app.py (studio-frontend branch)"

    def __init__(self, url: str | None = None, poll_s: float = 0.5, client: httpx.AsyncClient | None = None):
        self.url = (url or os.environ.get("MUSER_URL", "http://127.0.0.1:8765")).rstrip("/")
        self.poll_s = poll_s
        self.http = client or httpx.AsyncClient(base_url=self.url, timeout=30)

    async def health(self) -> EngineHealth:
        try:
            r = await self.http.get("/api/status")
            r.raise_for_status()
            body = r.json()
            return self._health(True, f"studio server, mode {body.get('mode', 'unknown')}")
        except httpx.HTTPError as exc:
            return self._health(False, f"{self.url}: {exc}")

    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        """command is 'METHOD /path', for example 'POST /api/mix'."""
        method, _, path = command.partition(" ")
        try:
            r = await self.http.request(method or "GET", path, json=params)
            r.raise_for_status()
            return r.json()
        except httpx.HTTPError as exc:
            raise EngineError(self.id, f"{command}: {exc}") from exc

    async def _job(self, submitted: dict[str, Any], progress: Progress | None, label: str) -> dict[str, Any]:
        jid = submitted["job_id"]
        tick = 0
        while True:
            j = await self.execute(f"GET /api/jobs/{jid}")
            if j["status"] == "done":
                await report(progress, 1.0, j.get("message") or f"{label} done")
                return j.get("result") or {}
            if j["status"] == "error":
                raise EngineError(self.id, j.get("error") or f"{label} failed")
            tick += 1
            await report(progress, min(0.95, 0.05 + tick * 0.03), j.get("message") or label)
            await asyncio.sleep(self.poll_s)

    async def generate(self, req: GenerateRequest, progress: Progress | None = None) -> Asset:
        body = {"prompt": req.prompt, "duration_s": max(4, min(240, req.duration_s)), "bpm": req.bpm, "key": req.key or "", "title": req.prompt[:60]}
        res = await self._job(await self.execute("POST /api/generate", body), progress, "generate")
        track = res.get("track", {})
        return Asset(path=track.get("path", ""), label=track.get("title"), meta={"track_id": track.get("id"), "url": track.get("url"), "engine": res.get("engine")})

    async def split(self, source: str, progress: Progress | None = None) -> list[Asset]:
        res = await self._job(await self.execute(f"POST /api/tracks/{source}/split", {"mode": "4stem"}), progress, "split")
        stems = res.get("track", {}).get("stems") or res.get("stems") or []
        return [Asset(path=s.get("path", ""), kind="stem", label=s.get("name"), meta={"stem_id": s.get("id"), "url": s.get("url")}) for s in stems]

    async def mix(self, settings: MixSettings, progress: Progress | None = None) -> Asset:
        """POST /api/mix. Stem refs are the-muser stem ids; the mixdown lands in its track store, not at
        settings.output, so the returned asset points at the server side path."""
        if not settings.source:
            raise EngineError(self.id, "mix needs the parent track id as settings.source")
        stems = [{"stem_id": s.ref, "gain_db": s.gain_db, "pan": s.pan, "mute": s.mute, "solo": False,
                  "eq_low_db": s.eq_low_db, "eq_mid_db": s.eq_mid_db, "eq_high_db": s.eq_high_db,
                  "comp": s.comp, "reverb": s.reverb, "room": 0.5} for s in settings.stems if s.ref]
        body = {"track_id": settings.source, "stems": stems, "master_gain_db": settings.master_gain_db, "normalize": False}
        res = await self._job(await self.execute("POST /api/mix", body), progress, "mix")
        track = res.get("track", {})
        return Asset(path=track.get("path", ""), label="mix", meta={"track_id": track.get("id"), "url": track.get("url")})

    async def close(self) -> None:
        await self.http.aclose()
