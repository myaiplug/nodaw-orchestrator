"""Mock engine for dry runs and tests.

Behaves like a real engine (latency, progress, real WAV files on disk) so the whole agent orchestrator can
run with nothing else installed. Audio is a simple synthesized loop, good enough to drive the HUD
visualizer and to exercise file handling. Loudness numbers are RMS based estimates, not BS.1770.
"""

from __future__ import annotations

import array
import asyncio
import math
import random
import tempfile
import wave
from pathlib import Path
from typing import Any

from nodaw_engines.base import (
    Asset, Capability, EngineAdapter, EngineError, EngineHealth, GenerateRequest, MixSettings, Progress,
    RenderRequest, ensure_parent, report,
)

SR = 22050
_NOTES = {"C": 0, "C#": 1, "DB": 1, "D": 2, "D#": 3, "EB": 3, "E": 4, "F": 5, "F#": 6, "GB": 6, "G": 7,
          "G#": 8, "AB": 8, "A": 9, "A#": 10, "BB": 10, "B": 11}


def _root_hz(key: str | None) -> float:
    name = (key or "A").strip().split()[0].upper().rstrip("M") or "A"
    semis = _NOTES.get(name, 9)
    return 55.0 * 2 ** ((semis - 9) / 12)


def synth_loop(seconds: float, bpm: int, key: str | None, seed: int, gain: float = 0.6) -> array.array:
    """Kick on quarters, hat on eighths, a sub bass line and a soft pad. Mono, 16 bit."""
    rnd = random.Random(seed)
    n = int(seconds * SR)
    beat = 60.0 / bpm
    root = _root_hz(key)
    steps = [0, 0, 7, 5, 0, 3, 7, 10]
    out = array.array("h", bytes(2 * n))
    for i in range(n):
        t = i / SR
        bt = t % beat
        kick = math.sin(2 * math.pi * (45 + 120 * math.exp(-bt * 30)) * bt) * math.exp(-bt * 9)
        ht = t % (beat / 2)
        hat = (rnd.random() * 2 - 1) * math.exp(-ht * 70) * 0.18
        note = root * 2 ** (steps[int(t / (beat * 2)) % len(steps)] / 12)
        bass = math.sin(2 * math.pi * note * t) * 0.35 * (1 - math.exp(-bt * 40))
        pad = (math.sin(2 * math.pi * note * 4 * t) + math.sin(2 * math.pi * note * 6 * t)) * 0.04
        s = math.tanh((kick * 0.8 + hat + bass + pad) * 1.4) * gain
        out[i] = int(max(-1.0, min(1.0, s)) * 32767)
    return out


def write_wav(path: str | Path, samples: array.array) -> Path:
    p = ensure_parent(str(path))
    with wave.open(str(p), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(samples.tobytes())
    return p


def read_wav(path: str | Path) -> array.array:
    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("mock reader handles 16 bit PCM only")
        data = array.array("h", w.readframes(w.getnframes()))
        ch = w.getnchannels()
    return data[::ch] if ch > 1 else data


def analyze(samples: array.array) -> dict[str, float]:
    if not samples:
        return {"peak_dbfs": -120.0, "rms_dbfs": -120.0, "lufs_estimate": -120.0, "crest_db": 0.0}
    peak = max(abs(x) for x in samples) / 32768
    rms = math.sqrt(sum(x * x for x in samples) / len(samples)) / 32768
    db = lambda v: 20 * math.log10(max(v, 1e-6))  # noqa: E731
    return {"peak_dbfs": round(db(peak), 2), "rms_dbfs": round(db(rms), 2),
            "lufs_estimate": round(db(rms) - 0.7, 2), "crest_db": round(db(peak) - db(rms), 2)}


class MockEngine(EngineAdapter):
    id = "mock"
    name = "Mock engine"
    capabilities = frozenset(Capability)
    verified = "self contained, no external engine"

    def __init__(self, workdir: str | None = None, latency: float = 0.35, fail_on: set[str] | None = None,
                 max_seconds: float = 16.0):
        self.workdir = Path(workdir or tempfile.mkdtemp(prefix="nodaw-mock-"))
        self.latency = latency
        self.fail_on = fail_on or set()
        self.max_seconds = max_seconds
        self.log: list[tuple[str, dict[str, Any]]] = []
        self._current: Path | None = None
        self._gain = 1.0

    async def _steps(self, progress: Progress | None, labels: list[str], op: str) -> None:
        if op in self.fail_on:
            await report(progress, 0.3, labels[0])
            raise EngineError(self.id, f"simulated failure in {op}")
        for i, label in enumerate(labels):
            await asyncio.sleep(self.latency / len(labels))
            await report(progress, (i + 1) / len(labels), label)

    async def health(self) -> EngineHealth:
        return self._health(True, f"dry run, writing to {self.workdir}", "mock-1")

    async def execute(self, command: str, params: dict[str, Any] | None = None) -> Any:
        params = dict(params or {})
        self.log.append((command, params))
        if command in self.fail_on:
            raise EngineError(self.id, f"simulated failure in {command}")
        await asyncio.sleep(self.latency / 10)
        if command == "analyze":
            src = params.get("path") or self._current
            if not src:
                raise EngineError(self.id, "nothing to analyze")
            return analyze(await asyncio.to_thread(read_wav, src))
        if command == "mixer.set_gain":
            self._gain *= 10 ** (float(params.get("gain_db", 0.0)) / 20)
        return {"ok": True, "command": command}

    async def apply(self, exports: dict[str, Any], progress: Progress | None = None) -> list[Any]:
        cmds = exports.get("commands") or exports.get("messages") or []
        out = []
        for i, c in enumerate(cmds):
            out.append(await self.execute(c.get("command") or c.get("path", "cmd"), c.get("params") or {"args": c.get("args")}))
            await report(progress, (i + 1) / max(1, len(cmds)), str(c.get("command") or c.get("path")))
        return out

    async def generate(self, req: GenerateRequest, progress: Progress | None = None) -> Asset:
        await self._steps(progress, ["conditioning", "sampling latent", "decoding audio", "writing file"], "generate")
        seconds = min(req.duration_s, self.max_seconds)
        bpm = req.bpm or 120
        seed = req.seed if req.seed is not None else abs(hash(req.prompt)) % 10_000
        samples = await asyncio.to_thread(synth_loop, seconds, bpm, req.key, seed)
        path = write_wav(self.workdir / f"gen-{seed}.wav", samples)
        self._current = path
        return Asset(path=str(path), label=req.prompt[:60], duration_s=seconds, meta={"bpm": bpm, "key": req.key, "seed": seed, "engine": "mock"})

    async def split(self, source: str, progress: Progress | None = None) -> list[Asset]:
        await self._steps(progress, ["loading", "separating drums", "separating bass", "separating other", "separating vocals"], "split")
        base = await asyncio.to_thread(read_wav, source)
        stems = []
        for idx, name in enumerate(["drums", "bass", "other", "vocals"]):
            scale = [0.8, 0.6, 0.3, 0.05][idx]
            data = array.array("h", (int(x * scale) for x in base))
            p = write_wav(self.workdir / f"{Path(source).stem}-{name}.wav", data)
            stems.append(Asset(path=str(p), kind="stem", label=name))
        return stems

    async def mix(self, settings: MixSettings, progress: Progress | None = None) -> Asset:
        await self._steps(progress, ["loading stems", "summing", "bouncing"], "mix")
        sources = []
        for st in settings.stems:
            if st.mute or not st.ref:
                continue
            data = await asyncio.to_thread(read_wav, st.ref)
            sources.append((data, 10 ** (st.gain_db / 20)))
        if not sources:
            raise EngineError(self.id, "no audible stems to mix")
        n = min(len(d) for d, _ in sources)
        master = 10 ** (settings.master_gain_db / 20)
        out = array.array("h", bytes(2 * n))
        for i in range(n):
            v = sum(d[i] * g for d, g in sources) * master / 2
            out[i] = int(max(-32767, min(32767, v)))
        p = write_wav(settings.output, out)
        self._current = p
        return Asset(path=str(p), label="mix", duration_s=n / SR, meta=analyze(out))

    async def render(self, req: RenderRequest, progress: Progress | None = None) -> Asset:
        labels = ["bouncing", "dithering", "finalizing"] if not req.master else ["analyzing loudness", "limiting", "true peak check", "finalizing"]
        await self._steps(progress, labels, "render")
        source = req.source or self._current
        if source is None:
            src = await asyncio.to_thread(synth_loop, 8.0, 120, "A", 1)
        else:
            src = await asyncio.to_thread(read_wav, source)
        gain = self._gain
        if req.master:
            stats = analyze(src)
            gain *= 10 ** ((req.target_lufs - stats["lufs_estimate"]) / 20)
            ceiling = 10 ** (req.ceiling_dbtp / 20) * 32767
            data = array.array("h", (int(max(-ceiling, min(ceiling, x * gain))) for x in src))
        else:
            data = array.array("h", (int(max(-32767, min(32767, x * gain))) for x in src))
        p = write_wav(req.output, data)
        self._current = p
        return Asset(path=str(p), label="master" if req.master else "mix", duration_s=len(data) / SR, meta=analyze(data))
