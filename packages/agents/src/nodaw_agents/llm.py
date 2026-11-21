"""LLM backends. Ollama through its OpenAI compatible API, or a deterministic mock for dry runs.

Both return a role decision as a dict. The orchestrator validates and fills defaults, so a weak local
model can never put the orchestrator into an invalid state.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

import httpx

from nodaw_agents.roles import Role


class LLM(Protocol):
    name: str

    async def decide(self, role: Role, context: dict[str, Any]) -> dict[str, Any]: ...

    async def health(self) -> dict[str, Any]: ...


class LLMError(RuntimeError):
    pass


class OllamaLLM:
    """Talks to http://127.0.0.1:11434/v1/chat/completions. Model and URL are configurable."""

    def __init__(self, model: str | None = None, base_url: str | None = None, timeout: float = 120.0,
                 client: httpx.AsyncClient | None = None):
        self.model = model or os.environ.get("NODAW_LLM_MODEL", "qwen2.5:14b-instruct")
        self.base_url = (base_url or os.environ.get("NODAW_LLM_URL", "http://127.0.0.1:11434/v1")).rstrip("/")
        self.http = client or httpx.AsyncClient(timeout=timeout)
        self.name = f"ollama:{self.model}"

    async def health(self) -> dict[str, Any]:
        try:
            r = await self.http.get(f"{self.base_url}/models", timeout=3)
            r.raise_for_status()
            models = [m.get("id") for m in r.json().get("data", [])]
            return {"backend": self.name, "available": self.model in models, "models": models}
        except httpx.HTTPError as exc:
            return {"backend": self.name, "available": False, "detail": str(exc)}

    async def decide(self, role: Role, context: dict[str, Any]) -> dict[str, Any]:
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": role.prompt()},
                {"role": "user", "content": json.dumps(context, default=str)},
            ],
            "temperature": 0.4,
            "response_format": {"type": "json_object"},
        }
        try:
            r = await self.http.post(f"{self.base_url}/chat/completions", json=body)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError) as exc:
            raise LLMError(f"{self.name}: {exc}") from exc
        return parse_json(text)


def parse_json(text: str) -> dict[str, Any]:
    """Accept a bare object or one wrapped in a code fence."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise LLMError("no JSON object in reply")
    try:
        val = json.loads(m.group(0))
    except json.JSONDecodeError as exc:
        raise LLMError(f"invalid JSON: {exc}") from exc
    if not isinstance(val, dict):
        raise LLMError("reply is not an object")
    return val


GENRES = {
    "trap": (142, "F minor", ["808", "hats", "snare", "dark pad"]),
    "drill": (144, "C# minor", ["sliding 808", "perc", "choir"]),
    "lofi": (82, "Eb major", ["dusty drums", "rhodes", "vinyl"]),
    "house": (124, "A minor", ["four on the floor", "stab", "bass"]),
    "techno": (130, "F minor", ["kick", "rumble", "acid line"]),
    "drum and bass": (174, "E minor", ["breaks", "reese", "pads"]),
    "afrobeats": (104, "G major", ["log drum", "shaker", "guitar"]),
    "ambient": (70, "D major", ["drone", "texture", "piano"]),
    "pop": (118, "C major", ["drums", "synth bass", "keys"]),
}


class MockLLM:
    """Deterministic, rule based decisions. Used in dry run and in tests."""

    name = "mock"

    async def health(self) -> dict[str, Any]:
        return {"backend": "mock", "available": True}

    async def decide(self, role: Role, context: dict[str, Any]) -> dict[str, Any]:
        return getattr(self, f"_{role.id}")(context)

    @staticmethod
    def _producer(ctx: dict[str, Any]) -> dict[str, Any]:
        text = (ctx.get("idea") or "").lower()
        genre = next((g for g in GENRES if g in text), "trap" if "dark" in text else "pop")
        bpm, key, palette = GENRES[genre]
        if m := re.search(r"(\d{2,3})\s*bpm", text):
            bpm = int(m.group(1))
        ref = ctx.get("reference") or {}
        bpm = ref.get("bpm") or bpm
        key = ref.get("key") or key
        stop = {"a", "an", "the", "with", "and", "of", "in", "on", "for", "to", "bpm", "some", "like"}
        words = [w for w in re.findall(r"[a-z]+", text) if w not in stop and w != genre]
        title = " ".join(w.capitalize() for w in words[:3]) or "Untitled"
        return {"title": title, "genre": genre, "bpm": bpm, "key": key, "duration_s": 48.0,
                "mood": ["focused", "night"], "palette": palette,
                "energy_arc": ["low", "build", "peak", "release"], "notes": "duration is a target"}

    @staticmethod
    def _reference(ctx: dict[str, Any]) -> dict[str, Any]:
        a = ctx.get("analysis") or {}
        return {"target_lufs": round(min(-9.0, max(-16.0, a.get("lufs_estimate", -14.0))), 1),
                "tonal_tilt": "neutral", "confidence": "low",
                "notes": "mock analysis: loudness estimated from RMS, tempo and key not detected"}

    @staticmethod
    def _composer(ctx: dict[str, Any]) -> dict[str, Any]:
        b = ctx["brief"]
        return {"prompt": f"{b['genre']} instrumental, {', '.join(b.get('palette', []))}, {b['bpm']} BPM, {b['key']}, "
                          f"{', '.join(b.get('mood', []))}, clean low end, no vocals",
                "duration_s": b["duration_s"], "notes": "hum used as topline" if ctx.get("hum") else ""}

    @staticmethod
    def _arranger(ctx: dict[str, Any]) -> dict[str, Any]:
        b = ctx["brief"]
        bars_total = max(8, round(b["duration_s"] / (240 / b["bpm"]) / 4) * 4)
        plan = [("intro", 0.125, 3, ["pad"]), ("verse", 0.375, 6, ["drums", "bass"]),
                ("hook", 0.375, 9, ["drums", "bass", "lead"]), ("outro", 0.125, 2, ["pad"])]
        sections = [{"name": n, "bars": max(4, round(bars_total * f / 4) * 4), "energy": e, "elements": el} for n, f, e, el in plan]
        return {"sections": sections, "notes": f"{bars_total} bars at {b['bpm']} BPM"}

    @staticmethod
    def _sound_designer(ctx: dict[str, Any]) -> dict[str, Any]:
        return {"split": True, "stems": [
            {"name": "drums", "processors": [{"kind": "transient", "params": {"attack": 20, "sustain": -10}}]},
            {"name": "bass", "processors": [{"kind": "saturator", "params": {"drive": 0.3}}]},
            {"name": "other", "processors": [{"kind": "filter", "params": {"highpass_hz": 150}}]},
            {"name": "vocals", "processors": []}], "notes": "character first, level later"}

    @staticmethod
    def _mix_engineer(ctx: dict[str, Any]) -> dict[str, Any]:
        return {"stems": [
            {"name": "drums", "gain_db": -2.0, "pan": 0.0, "eq_low_db": 1.0, "eq_mid_db": -1.5, "eq_high_db": 1.0, "comp": 0.35, "reverb": 0.05},
            {"name": "bass", "gain_db": -3.0, "pan": 0.0, "eq_low_db": 0.5, "eq_mid_db": -2.0, "eq_high_db": 0.0, "comp": 0.5, "reverb": 0.0},
            {"name": "other", "gain_db": -5.0, "pan": 0.15, "eq_low_db": -3.0, "eq_mid_db": 0.0, "eq_high_db": 1.5, "comp": 0.2, "reverb": 0.25},
            {"name": "vocals", "gain_db": -1.0, "pan": 0.0, "eq_low_db": -4.0, "eq_mid_db": 1.0, "eq_high_db": 2.0, "comp": 0.45, "reverb": 0.2}],
            "master_gain_db": -1.0, "notes": "drums and bass carry the record, pads pushed back"}

    @staticmethod
    def _mastering(ctx: dict[str, Any]) -> dict[str, Any]:
        b = ctx["brief"]
        target = ctx.get("reference_targets", {}).get("target_lufs") or (-9.0 if b["genre"] in {"trap", "drill", "techno"} else -14.0)
        return {"target_lufs": target, "ceiling_dbtp": -1.0, "stereo_width": 1.0, "notes": "target, not measured"}

    @staticmethod
    def _qa(ctx: dict[str, Any]) -> dict[str, Any]:
        m, spec = ctx.get("measured") or {}, ctx["spec"]
        checks = []
        if "lufs_estimate" in m:
            ok = abs(m["lufs_estimate"] - spec["target_lufs"]) <= 1.5
            checks.append({"name": "loudness", "status": "pass" if ok else "fail", "value": f"{m['lufs_estimate']} LUFS (estimate)"})
        else:
            checks.append({"name": "loudness", "status": "unchecked", "value": "not measured"})
        if "peak_dbfs" in m:
            ok = m["peak_dbfs"] <= spec["ceiling_dbtp"] + 0.05
            checks.append({"name": "peak", "status": "pass" if ok else "fail", "value": f"{m['peak_dbfs']} dBFS sample peak"})
        checks.append({"name": "true peak", "status": "unchecked", "value": "no oversampled meter in dry run"})
        verdict = "fail" if any(c["status"] == "fail" for c in checks) else "pass"
        return {"verdict": verdict, "checks": checks, "notes": "sample peak is not true peak"}

    @staticmethod
    def _librarian(ctx: dict[str, Any]) -> dict[str, Any]:
        b = ctx["brief"]
        return {"title": b["title"], "tags": [b["genre"], f"{b['bpm']}bpm", b["key"].replace(" ", "-"), *b.get("mood", [])], "version": 1}


def build_llm(kind: str | None = None) -> LLM:
    kind = (kind or os.environ.get("NODAW_LLM", "mock")).lower()
    return MockLLM() if kind == "mock" else OllamaLLM()
