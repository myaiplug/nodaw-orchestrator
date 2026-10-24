"""Render job queue: bounded parallelism, progress events, and a content keyed result cache.

Identical work (same engine, operation and inputs) returns the cached result instead of rendering
again, which is what makes undo and re-approve instant.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
import uuid
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, Field

from nodaw_agents.events import EventBus

Work = Callable[[Callable[[float, str], Awaitable[None]]], Awaitable[Any]]


class Job(BaseModel):
    id: str
    kind: str
    run_id: str | None = None
    role: str | None = None
    status: str = "queued"  # queued | running | done | error | cached
    progress: float = 0.0
    message: str = ""
    error: str | None = None
    created: float = Field(default_factory=time.time)
    finished: float | None = None


def cache_key(kind: str, payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps([kind, payload], sort_keys=True, default=str).encode()).hexdigest()[:24]


class JobQueue:
    def __init__(self, bus: EventBus, concurrency: int = 2):
        self.bus = bus
        self.sem = asyncio.Semaphore(concurrency)
        self.jobs: dict[str, Job] = {}
        self.cache: dict[str, Any] = {}

    async def run(self, kind: str, work: Work, run_id: str | None = None, key_payload: dict[str, Any] | None = None,
                  role: str | None = None) -> Any:
        job = Job(id=uuid.uuid4().hex[:10], kind=kind, run_id=run_id, role=role)
        self.jobs[job.id] = job
        key = cache_key(kind, key_payload) if key_payload is not None else None
        if key and key in self.cache:
            job.status, job.progress, job.message, job.finished = "cached", 1.0, "cache hit", time.time()
            self.bus.publish("job.done", run_id, job=job.model_dump(), cached=True)
            return self.cache[key]
        self.bus.publish("job.progress", run_id, job=job.model_dump())

        async def progress(fraction: float, message: str) -> None:
            job.progress, job.message = round(fraction, 3), message
            self.bus.publish("job.progress", run_id, job=job.model_dump())

        async with self.sem:
            job.status = "running"
            try:
                result = await work(progress)
            except asyncio.CancelledError:
                job.status, job.error, job.finished = "error", "cancelled", time.time()
                self.bus.publish("job.error", run_id, job=job.model_dump())
                raise
            except Exception as exc:
                job.status, job.error, job.finished = "error", str(exc), time.time()
                self.bus.publish("job.error", run_id, job=job.model_dump())
                raise
        job.status, job.progress, job.finished = "done", 1.0, time.time()
        if key:
            self.cache[key] = result
        self.bus.publish("job.done", run_id, job=job.model_dump())
        return result

    async def gather(self, items: list[tuple[str, Work, dict[str, Any] | None]], run_id: str | None = None,
                     role: str | None = None) -> list[Any]:
        """Run independent jobs in parallel, bounded by the queue's concurrency."""
        return await asyncio.gather(*(self.run(k, w, run_id, p, role) for k, w, p in items))
