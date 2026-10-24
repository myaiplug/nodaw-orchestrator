"""The common engine adapter contract.

Every engine (a DAW, a renderer, a generator) is wrapped in an EngineAdapter. Agents only talk to
this interface, so swapping SoundCraft for Ardour, or a real engine for the mock, changes no agent code.

Rules every adapter follows:
- Never raise for "engine not running". health() reports it, other calls raise EngineError.
- Long work (render, generate, split) reports progress through the callback, 0.0 to 1.0.
- apply() takes translator exports (nodaw-translate output) for the adapter's own engine key.
- Nothing leaves the machine: adapters talk to loopback or local processes only, unless the
  user configures a remote host explicitly.
"""

from __future__ import annotations

import abc
import inspect
from enum import Enum
from pathlib import Path
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, Field

Progress = Callable[[float, str], Awaitable[None] | None]


async def report(cb: Progress | None, fraction: float, message: str) -> None:
    if cb is None:
        return
    res = cb(max(0.0, min(1.0, fraction)), message)
    if inspect.isawaitable(res):
        await res


class EngineError(RuntimeError):
    def __init__(self, engine: str, message: str):
        super().__init__(f"{engine}: {message}")
        self.engine = engine


class Capability(str, Enum):
    GENERATE = "generate"  # text or audio prompt to audio
    ARRANGE = "arrange"  # tracks, clips, notes
    MIX = "mix"  # gain, pan, mute, inserts
    PLUGIN_INSERT = "plugin_insert"  # add a plugin to a strip
    MASTER = "master"  # loudness targeted master
    RENDER = "render"  # bounce to a file
    SPLIT = "split"  # stem separation
    ANALYZE = "analyze"  # loudness, spectrum
    APPLY_RECIPE = "apply_recipe"  # consume translator exports
    TRANSPORT = "transport"


class EngineHealth(BaseModel):
    engine: str
    available: bool
    version: str | None = None
    detail: str = ""
    capabilities: list[Capability] = Field(default_factory=list)


class Asset(BaseModel):
    """A file an engine produced, on local disk."""

    path: str
    kind: str = "audio"  # audio | stem | midi | project | report
    label: str | None = None
    duration_s: float | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class GenerateRequest(BaseModel):
    prompt: str
    duration_s: float = 30.0
    bpm: int | None = None
    key: str | None = None
    reference_path: str | None = None  # hum or reference audio
    seed: int | None = None


class RenderRequest(BaseModel):
    output: str
    source: str | None = None  # file to process, for engines that render from a file rather than a session
    start_s: float | None = None
    end_s: float | None = None
    bit_depth: int = 24
    sample_rate: int = 48000
    master: bool = False
    target_lufs: float = -14.0
    ceiling_dbtp: float = -1.0


class StemMix(BaseModel):
    name: str
    ref: str | None = None  # engine side id of the stem, when the engine has one
    gain_db: float = 0.0
    pan: float = 0.0  # -1 left .. 1 right
    mute: bool = False
    eq_low_db: float = 0.0
    eq_mid_db: float = 0.0
    eq_high_db: float = 0.0
    comp: float = 0.0  # 0..1 amount
    reverb: float = 0.0  # 0..1 send


class MixSettings(BaseModel):
    stems: list[StemMix]
    master_gain_db: float = 0.0
    output: str
    source: str | None = None  # engine side id of the parent track


class EngineAdapter(abc.ABC):
    id: str = "engine"
    name: str = "Engine"
    capabilities: frozenset[Capability] = frozenset()
    verified: str = ""  # what the integration was checked against

    @abc.abstractmethod
    async def health(self) -> EngineHealth: ...

    @abc.abstractmethod
    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        """Run one native engine command. The vocabulary is the engine's own."""

    async def apply(self, exports: dict[str, Any], progress: Progress | None = None) -> list[Any]:
        raise EngineError(self.id, "apply_recipe is not supported")

    async def render(self, req: RenderRequest, progress: Progress | None = None) -> Asset:
        raise EngineError(self.id, "render is not supported")

    async def generate(self, req: GenerateRequest, progress: Progress | None = None) -> Asset:
        raise EngineError(self.id, "generate is not supported")

    async def split(self, source: str, progress: Progress | None = None) -> list[Asset]:
        raise EngineError(self.id, "split is not supported")

    async def mix(self, settings: MixSettings, progress: Progress | None = None) -> Asset:
        """Apply engine neutral stem settings and bounce the mix."""
        raise EngineError(self.id, "mix is not supported")

    async def close(self) -> None:  # noqa: B027
        pass

    def supports(self, cap: Capability) -> bool:
        return cap in self.capabilities

    def _health(self, available: bool, detail: str = "", version: str | None = None) -> EngineHealth:
        return EngineHealth(engine=self.id, available=available, detail=detail, version=version, capabilities=sorted(self.capabilities, key=str))


def ensure_parent(path: str) -> Path:
    p = Path(path).expanduser().resolve()
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
