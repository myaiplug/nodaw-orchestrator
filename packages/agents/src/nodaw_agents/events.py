"""In process pub/sub. Every state change, progress tick and log line is an Event."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Any

from pydantic import BaseModel, Field


class Event(BaseModel):
    type: str  # run.state | run.step | run.log | agent.status | job.progress | job.done | job.error
    run_id: str | None = None
    ts: float = Field(default_factory=time.time)
    data: dict[str, Any] = Field(default_factory=dict)


class EventBus:
    def __init__(self, history: int = 500):
        self._subs: set[asyncio.Queue[Event]] = set()
        self.history: deque[Event] = deque(maxlen=history)

    def publish(self, type: str, run_id: str | None = None, **data: Any) -> Event:
        ev = Event(type=type, run_id=run_id, data=data)
        self.history.append(ev)
        for q in list(self._subs):
            if q.full():
                q.get_nowait()  # drop the oldest for slow consumers rather than block producers
            q.put_nowait(ev)
        return ev

    def subscribe(self, maxsize: int = 1000) -> asyncio.Queue[Event]:
        q: asyncio.Queue[Event] = asyncio.Queue(maxsize=maxsize)
        self._subs.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[Event]) -> None:
        self._subs.discard(q)
