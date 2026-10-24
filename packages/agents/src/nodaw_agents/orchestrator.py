"""Do Your Thing: idea in, approved master out.

idea (text, hum or reference) -> [reference analysis] -> brief -> generation -> arrangement ->
sound design -> mix -> master -> QA -> pause for approval.

Every stage is a Step that stores a snapshot of the project before and after it ran. While a run is
awaiting approval the user can undo back to any step, redo, resume production from the first undone
step, approve (the Librarian catalogs the deliverables) or reject. Undo restores the project and its
files; engine side session state is re-applied when production resumes, because every stage writes
new files and never overwrites earlier ones.
"""

from __future__ import annotations

import asyncio
import copy
import json
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from nodaw_engines import Asset, Capability, EngineAdapter, EngineError, GenerateRequest, MixSettings, RenderRequest, StemMix
from nodaw_engines.mock import analyze as analyze_samples
from nodaw_engines.mock import read_wav

from nodaw_agents.events import EventBus
from nodaw_agents.jobs import JobQueue
from nodaw_agents.llm import LLM, LLMError, MockLLM
from nodaw_agents.roles import ROLES, Role
from nodaw_agents.state import PIPELINE, STAGES, TERMINAL, IllegalTransition, S, check


class Idea(BaseModel):
    text: str = ""
    hum_path: str | None = None
    reference_path: str | None = None
    duration_s: float | None = Field(default=None, ge=8, le=240)


class Step(BaseModel):
    id: str
    index: int
    stage: str
    role: str
    summary: str = ""
    decision: dict[str, Any] = Field(default_factory=dict)
    assets: list[dict[str, Any]] = Field(default_factory=list)
    before: dict[str, Any] = Field(default_factory=dict)
    after: dict[str, Any] = Field(default_factory=dict)
    started: float = Field(default_factory=time.time)
    finished: float | None = None
    undone: bool = False
    fallback: bool = False  # the LLM reply was unusable and rule based defaults were used

    def public(self) -> dict[str, Any]:
        d = self.model_dump(exclude={"before", "after"})
        d["changes"] = sorted(k for k in set(self.before) | set(self.after) if self.before.get(k) != self.after.get(k))
        return d


class Run(BaseModel):
    id: str
    idea: Idea
    state: S = S.IDLE
    project: dict[str, Any] = Field(default_factory=dict)
    steps: list[Step] = Field(default_factory=list)
    error: str | None = None
    workdir: str
    created: float = Field(default_factory=time.time)
    updated: float = Field(default_factory=time.time)

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "idea": self.idea.model_dump(), "state": self.state.value, "project": self.project,
                "steps": [s.public() for s in self.steps], "error": self.error, "workdir": self.workdir,
                "created": self.created, "updated": self.updated}


class RunError(RuntimeError):
    pass


def _clamp(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        return max(lo, min(hi, float(v)))
    except (TypeError, ValueError):
        return default


class Orchestrator:
    def __init__(self, engines: dict[str, EngineAdapter], llm: LLM, bus: EventBus | None = None,
                 jobs: JobQueue | None = None, workdir: str | Path = "~/.nodaw/runs", think_delay: float = 0.0,
                 dry_run: bool = False):
        self.engines = engines
        self.llm = llm
        self.fallback_llm = MockLLM()
        self.bus = bus or EventBus()
        self.jobs = jobs or JobQueue(self.bus)
        self.workdir = Path(workdir).expanduser()
        self.think_delay = think_delay
        self.dry_run = dry_run
        self.runs: dict[str, Run] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    # ---------- public API ----------

    def start(self, idea: Idea) -> Run:
        if not (idea.text.strip() or idea.hum_path or idea.reference_path):
            raise RunError("an idea needs text, a hum or a reference")
        rid = uuid.uuid4().hex[:8]
        wd = self.workdir / rid
        wd.mkdir(parents=True, exist_ok=True)
        run = Run(id=rid, idea=idea, workdir=str(wd), project={"idea": idea.model_dump()})
        self.runs[rid] = run
        self.bus.publish("run.state", rid, state=run.state.value, run=run.public())
        self._spawn(run, 0)
        return run

    def get(self, rid: str) -> Run:
        if rid not in self.runs:
            raise RunError(f"no run {rid}")
        return self.runs[rid]

    async def wait(self, rid: str) -> Run:
        task = self._tasks.get(rid)
        if task:
            await asyncio.shield(task)
        return self.get(rid)

    def undo(self, rid: str, step_id: str | None = None) -> Run:
        run = self._awaiting(rid)
        active = [s for s in run.steps if not s.undone]
        if not active:
            raise RunError("nothing to undo")
        target = next((s for s in active if s.id == step_id), None) if step_id else active[-1]
        if target is None:
            raise RunError(f"no active step {step_id}")
        for s in run.steps[target.index:]:
            s.undone = True
        run.project = copy.deepcopy(target.before)
        self._log(run, f"Undid {target.stage} and everything after it")
        self._touch(run, "run.step", action="undo", step=target.public())
        return run

    def redo(self, rid: str) -> Run:
        run = self._awaiting(rid)
        nxt = next((s for s in run.steps if s.undone), None)
        if nxt is None:
            raise RunError("nothing to redo")
        nxt.undone = False
        run.project = copy.deepcopy(nxt.after)
        self._touch(run, "run.step", action="redo", step=nxt.public())
        return run

    def resume(self, rid: str) -> Run:
        """Re-run production from the first undone step."""
        run = self._awaiting(rid)
        first = next((s for s in run.steps if s.undone), None)
        if first is None:
            raise RunError("no undone steps to resume from")
        stage_index = STAGES.index(S(first.stage))
        run.steps = run.steps[: first.index]
        self._spawn(run, stage_index)
        return run

    def approve(self, rid: str) -> Run:
        run = self._awaiting(rid)
        self._spawn(run, None)
        return run

    def reject(self, rid: str, reason: str = "") -> Run:
        run = self._awaiting(rid)
        self._transition(run, S.REJECTED)
        if reason:
            self._log(run, f"Rejected: {reason}")
        return run

    def cancel(self, rid: str) -> Run:
        run = self.get(rid)
        if run.state in TERMINAL:
            raise RunError(f"run is already {run.state.value}")
        task = self._tasks.get(rid)
        if task and not task.done():
            task.cancel()
        self._transition(run, S.CANCELLED)
        return run

    # ---------- driving ----------

    def _spawn(self, run: Run, from_stage: int | None) -> None:
        coro = self._catalog(run) if from_stage is None else self._produce(run, from_stage)
        self._tasks[run.id] = asyncio.create_task(coro, name=f"run-{run.id}")

    async def _produce(self, run: Run, from_stage: int) -> None:
        handlers = {
            S.ANALYZING: self._analyze_stage, S.BRIEFING: self._brief_stage, S.GENERATING: self._generate_stage,
            S.ARRANGING: self._arrange_stage, S.DESIGNING: self._design_stage, S.MIXING: self._mix_stage,
            S.MASTERING: self._master_stage, S.REVIEWING: self._review_stage,
        }
        try:
            for stage, role_id in PIPELINE[from_stage:]:
                if stage is S.ANALYZING and not (run.idea.reference_path or run.idea.hum_path):
                    continue
                self._transition(run, stage)
                await self._step(run, stage, ROLES[role_id], handlers[stage])
            self._transition(run, S.AWAITING_APPROVAL)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # any stage failure ends the run with a readable error
            self._fail(run, exc)

    async def _catalog(self, run: Run) -> None:
        try:
            self._transition(run, S.CATALOGING)
            await self._step(run, S.CATALOGING, ROLES["librarian"], self._librarian_stage)
            self._transition(run, S.APPROVED)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._fail(run, exc)

    async def _step(self, run: Run, stage: S, role: Role, handler: Any) -> None:
        step = Step(id=uuid.uuid4().hex[:8], index=len(run.steps), stage=stage.value, role=role.id,
                    before=copy.deepcopy(run.project))
        self._agent(run, role, "thinking", f"{role.title} is deciding")
        summary, decision, assets, fallback = await handler(run, role, step)
        step.summary, step.decision, step.fallback = summary, decision, fallback
        step.assets = [a.model_dump() for a in assets]
        step.finished = time.time()
        step.after = copy.deepcopy(run.project)
        run.steps.append(step)
        self._agent(run, role, "done", summary)
        self._touch(run, "run.step", action="add", step=step.public())

    # ---------- decisions ----------

    async def _decide(self, run: Run, role: Role, context: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        if self.think_delay:
            await asyncio.sleep(self.think_delay)
        default = await self.fallback_llm.decide(role, context)
        try:
            got = await self.llm.decide(role, context)
            missing = [k for k in role.decision_schema.get("required", []) if k not in got]
            if missing:
                raise LLMError(f"missing {', '.join(missing)}")
            return {**default, **got}, False
        except LLMError as exc:
            self._log(run, f"{role.title}: LLM reply unusable ({exc}), using rule based defaults", level="warn")
            return default, True

    # ---------- stages ----------

    async def _analyze_stage(self, run: Run, role: Role, step: Step):
        path = run.idea.reference_path or run.idea.hum_path
        kind = "reference" if run.idea.reference_path else "hum"
        self._agent(run, role, "working", f"Measuring the {kind}")
        analysis = await self._analyze_file(run, path)
        decision, fb = await self._decide(run, role, {"kind": kind, "analysis": analysis})
        decision["target_lufs"] = _clamp(decision.get("target_lufs"), -24, -6, -14)
        run.project["reference"] = {**decision, "kind": kind, "path": path, "analysis": analysis}
        return f"{kind.capitalize()} measured, confidence {decision.get('confidence', 'low')}", decision, [], fb

    async def _brief_stage(self, run: Run, role: Role, step: Step):
        ctx = {"idea": run.idea.text, "hum": bool(run.idea.hum_path), "reference": run.project.get("reference")}
        d, fb = await self._decide(run, role, ctx)
        d["bpm"] = int(_clamp(d.get("bpm"), 40, 240, 120))
        d["duration_s"] = run.idea.duration_s or _clamp(d.get("duration_s"), 8, 240, 48)
        d["key"] = str(d.get("key") or "A minor")
        run.project["brief"] = d
        return f"{d['title']}: {d['genre']}, {d['bpm']} BPM, {d['key']}, {int(d['duration_s'])}s", d, [], fb

    async def _generate_stage(self, run: Run, role: Role, step: Step):
        brief = run.project["brief"]
        d, fb = await self._decide(run, role, {"brief": brief, "hum": bool(run.idea.hum_path)})
        engine = self._pick(Capability.GENERATE)
        req = GenerateRequest(prompt=str(d["prompt"]), duration_s=brief["duration_s"], bpm=brief["bpm"], key=brief["key"],
                              reference_path=run.idea.hum_path or run.idea.reference_path, seed=d.get("seed"))
        self._agent(run, role, "working", f"Generating on {engine.name}")
        asset = await self.jobs.run("generate", lambda p: engine.generate(req, p), run.id,
                                    {"engine": engine.id, **req.model_dump()}, role.id)
        asset.meta["engine_id"] = engine.id
        run.project["generation"] = asset.model_dump()
        return f"Generated {asset.duration_s or brief['duration_s']:.0f}s on {engine.name}", d, [asset], fb

    async def _arrange_stage(self, run: Run, role: Role, step: Step):
        brief = run.project["brief"]
        d, fb = await self._decide(run, role, {"brief": brief})
        sections = []
        for s in d.get("sections", []):
            bars = max(4, int(round(_clamp(s.get("bars"), 1, 256, 8) / 4)) * 4)
            sections.append({"name": str(s.get("name", "section")), "bars": bars,
                             "energy": int(_clamp(s.get("energy"), 1, 10, 5)), "elements": list(s.get("elements", []))})
        d["sections"] = sections
        engine = self._maybe(Capability.ARRANGE)
        if engine:
            await engine.execute("arrangement.set", {"sections": sections, "bpm": brief["bpm"]})
        run.project["arrangement"] = {"sections": sections, "bars": sum(s["bars"] for s in sections)}
        return " | ".join(f"{s['name']} {s['bars']}" for s in sections), d, [], fb

    async def _design_stage(self, run: Run, role: Role, step: Step):
        gen = run.project["generation"]
        d, fb = await self._decide(run, role, {"brief": run.project["brief"], "generation": gen})
        stems: list[Asset] = []
        if d.get("split", True):
            engine = self._pick(Capability.SPLIT, prefer=gen["meta"].get("engine_id"))
            source = gen["meta"].get("track_id") or gen["path"]
            self._agent(run, role, "working", f"Splitting stems on {engine.name}")
            stems = await self.jobs.run("split", lambda p: engine.split(source, p), run.id, {"engine": engine.id, "source": source}, role.id)
            for st in stems:
                st.meta["engine_id"] = engine.id
            inserter = self._maybe(Capability.PLUGIN_INSERT, prefer=engine.id)
            if inserter:
                for spec in d.get("stems", []):
                    for proc in spec.get("processors", []):
                        await inserter.execute("stem.insert", {"stem": spec.get("name"), **proc})
        run.project["stems"] = [s.model_dump() for s in stems]
        run.project["design"] = {"stems": d.get("stems", [])}
        return f"{len(stems)} stems, {sum(len(s.get('processors', [])) for s in d.get('stems', []))} processors", d, stems, fb

    async def _mix_stage(self, run: Run, role: Role, step: Step):
        gen, stems = run.project["generation"], run.project.get("stems") or []
        d, fb = await self._decide(run, role, {"brief": run.project["brief"], "stems": [s.get("label") for s in stems]})
        by_name = {s.get("name"): s for s in d.get("stems", [])}
        sources = stems or [{"label": "full", "path": gen["path"], "meta": gen["meta"]}]
        mix = []
        for st in sources:
            p = by_name.get(st.get("label"), {})
            mix.append(StemMix(name=st.get("label") or "stem", ref=st["meta"].get("stem_id") or st["path"],
                               gain_db=_clamp(p.get("gain_db"), -24, 12, 0), pan=_clamp(p.get("pan"), -1, 1, 0),
                               eq_low_db=_clamp(p.get("eq_low_db"), -18, 18, 0), eq_mid_db=_clamp(p.get("eq_mid_db"), -18, 18, 0),
                               eq_high_db=_clamp(p.get("eq_high_db"), -18, 18, 0), comp=_clamp(p.get("comp"), 0, 1, 0),
                               reverb=_clamp(p.get("reverb"), 0, 1, 0)))
        settings = MixSettings(stems=mix, master_gain_db=_clamp(d.get("master_gain_db"), -12, 6, 0),
                               output=str(Path(run.workdir) / f"{step.index:02d}-mix.wav"), source=gen["meta"].get("track_id"))
        engine = self._pick(Capability.MIX, prefer=(stems[0]["meta"].get("engine_id") if stems else gen["meta"].get("engine_id")))
        self._agent(run, role, "working", f"Mixing {len(mix)} stems on {engine.name}")
        asset = await self.jobs.run("mix", lambda p: engine.mix(settings, p), run.id, {"engine": engine.id, **settings.model_dump()}, role.id)
        run.project["mix"] = {"settings": settings.model_dump(), "asset": asset.model_dump()}
        return f"Mix bounced, peak {asset.meta.get('peak_dbfs', '?')} dBFS", d, [asset], fb

    async def _master_stage(self, run: Run, role: Role, step: Step):
        mix_asset = run.project["mix"]["asset"]
        ref = run.project.get("reference") or {}
        d, fb = await self._decide(run, role, {"brief": run.project["brief"], "reference_targets": {"target_lufs": ref.get("target_lufs")} if ref else {},
                                               "mix": mix_asset.get("meta", {})})
        target = _clamp(d.get("target_lufs"), -24, -6, -14)
        ceiling = _clamp(d.get("ceiling_dbtp"), -3, 0, -1)
        d.update(target_lufs=target, ceiling_dbtp=ceiling)
        engine = self._pick(Capability.MASTER)
        wd = Path(run.workdir)
        variants = [("master", target)] + ([("streaming", -14.0)] if abs(target + 14) > 0.5 else [])
        self._agent(run, role, "working", f"Rendering {len(variants)} master{'s' if len(variants) > 1 else ''} in parallel")

        def job(name: str, lufs: float):
            req = RenderRequest(output=str(wd / f"{step.index:02d}-{name}.wav"), source=mix_asset["path"], master=True,
                                target_lufs=lufs, ceiling_dbtp=ceiling)
            return (f"master:{name}", lambda p: engine.render(req, p), {"engine": engine.id, **req.model_dump()})

        assets = await self.jobs.gather([job(n, l) for n, l in variants], run.id, role.id)
        for (name, lufs), a in zip(variants, assets):
            a.label, a.meta["target_lufs"] = name, lufs
        run.project["master"] = {"target_lufs": target, "ceiling_dbtp": ceiling, "assets": [a.model_dump() for a in assets]}
        return f"Mastered to {target} LUFS target, ceiling {ceiling} dBTP" + (", plus a -14 LUFS streaming version" if len(assets) > 1 else ""), d, assets, fb

    async def _review_stage(self, run: Run, role: Role, step: Step):
        master = run.project["master"]
        main = master["assets"][0]
        self._agent(run, role, "working", "Measuring the master")
        measured = await self._analyze_file(run, main["path"])
        ctx = {"brief": run.project["brief"], "measured": measured, "spec": {"target_lufs": master["target_lufs"], "ceiling_dbtp": master["ceiling_dbtp"]}}
        d, fb = await self._decide(run, role, ctx)
        run.project["qa"] = {**d, "measured": measured}
        passed = sum(1 for c in d.get("checks", []) if c.get("status") == "pass")
        return f"QA {d.get('verdict', 'unchecked')}: {passed}/{len(d.get('checks', []))} checks passed", d, [], fb

    async def _librarian_stage(self, run: Run, role: Role, step: Step):
        brief = run.project["brief"]
        d, fb = await self._decide(run, role, {"brief": brief})
        out = Path(run.workdir) / "deliverables"
        out.mkdir(exist_ok=True)
        files = []
        for a in run.project["master"]["assets"]:
            if Path(a["path"]).exists():
                dst = out / f"{_slug(brief['title'])}-v{int(d.get('version', 1))}-{a['label']}.wav"
                shutil.copy2(a["path"], dst)
                files.append(str(dst))
        manifest = {"title": d["title"], "tags": d.get("tags", []), "version": d.get("version", 1), "brief": brief,
                    "chain": [s.public() for s in run.steps if not s.undone], "files": files, "dry_run": self.dry_run}
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str))
        run.project["catalog"] = {"files": files, "manifest": str(out / "manifest.json"), "tags": d.get("tags", [])}
        return f"Filed {len(files)} deliverables with manifest", d, [Asset(path=f, kind="audio", label=Path(f).stem) for f in files], fb

    # ---------- helpers ----------

    async def _analyze_file(self, run: Run, path: str | None) -> dict[str, Any]:
        """Loudness from 16 bit WAV, converting other formats with ffmpeg when installed."""
        if not path or not Path(path).exists():
            return {"note": "file missing"}
        src = Path(path)
        if src.suffix.lower() != ".wav":
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                return {"note": f"{src.suffix} not analyzed: install ffmpeg to decode it"}
            dst = Path(run.workdir) / f"{src.stem}-decoded.wav"
            proc = await asyncio.to_thread(subprocess.run, [ffmpeg, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "22050", "-sample_fmt", "s16", str(dst)], capture_output=True)
            if proc.returncode:
                return {"note": "ffmpeg could not decode the file"}
            src = dst
        try:
            stats = analyze_samples(await asyncio.to_thread(read_wav, src))
        except (ValueError, EOFError, OSError) as exc:
            return {"note": f"not analyzed: {exc}"}
        return {**stats, "method": "RMS estimate, not BS.1770"}

    def _pick(self, cap: Capability, prefer: str | None = None) -> EngineAdapter:
        eng = self._maybe(cap, prefer)
        if eng is None:
            raise EngineError("orchestrator", f"no configured engine supports {cap.value}")
        return eng

    def _maybe(self, cap: Capability, prefer: str | None = None) -> EngineAdapter | None:
        if prefer and prefer in self.engines and self.engines[prefer].supports(cap):
            return self.engines[prefer]
        return next((e for e in self.engines.values() if e.supports(cap)), None)

    def _awaiting(self, rid: str) -> Run:
        run = self.get(rid)
        if run.state is not S.AWAITING_APPROVAL:
            raise RunError(f"run is {run.state.value}, not awaiting approval")
        return run

    def _transition(self, run: Run, dst: S) -> None:
        check(run.state, dst)
        run.state = dst
        self._touch(run, "run.state", state=dst.value)

    def _fail(self, run: Run, exc: Exception) -> None:
        run.error = str(exc)
        self._log(run, f"Failed: {exc}", level="error")
        try:
            self._transition(run, S.FAILED)
        except IllegalTransition:
            pass

    def _agent(self, run: Run, role: Role, status: str, message: str) -> None:
        self.bus.publish("agent.status", run.id, role=role.id, title=role.title, status=status, message=message, state=run.state.value)

    def _log(self, run: Run, message: str, level: str = "info") -> None:
        self.bus.publish("run.log", run.id, level=level, message=message)

    def _touch(self, run: Run, type: str, **data: Any) -> None:
        run.updated = time.time()
        self.bus.publish(type, run.id, run=run.public(), **data)


def _slug(s: str) -> str:
    return "".join(c.lower() if c.isalnum() else "-" for c in s).strip("-") or "untitled"
