import asyncio
import json
import wave
from pathlib import Path

import pytest

from nodaw_agents.llm import LLMError, MockLLM
from nodaw_agents.orchestrator import Idea, RunError
from nodaw_agents.state import PIPELINE, STAGES, TERMINAL, TRANSITIONS, IllegalTransition, S, check


def test_transition_table_shape():
    # Production is strictly linear, terminals are dead ends, every live state can fail or cancel.
    for a, b in zip(STAGES[1:], STAGES[2:]):
        assert b in TRANSITIONS[a]
    for t in TERMINAL:
        assert t not in TRANSITIONS
    for s, dsts in TRANSITIONS.items():
        assert {S.FAILED, S.CANCELLED} <= dsts, s
    assert TRANSITIONS[S.AWAITING_APPROVAL] >= {S.CATALOGING, S.REJECTED, *STAGES}


@pytest.mark.parametrize("src,dst", [(S.IDLE, S.MIXING), (S.BRIEFING, S.MASTERING), (S.REVIEWING, S.APPROVED),
                                     (S.APPROVED, S.BRIEFING), (S.CATALOGING, S.REJECTED), (S.MIXING, S.GENERATING)])
def test_illegal_transitions(src, dst):
    with pytest.raises(IllegalTransition):
        check(src, dst)


async def test_text_idea_runs_to_approval(make_orch):
    orch = make_orch()
    q = orch.bus.subscribe()
    run = await orch.wait(orch.start(Idea(text="lofi study beat with rhodes")).id)
    assert run.state is S.AWAITING_APPROVAL, run.error
    assert [s.role for s in run.steps] == [r for st, r in PIPELINE if st is not S.ANALYZING]
    states = []
    while not q.empty():
        ev = q.get_nowait()
        if ev.type == "run.state":
            states.append(ev.data["state"])
    assert states == ["idle", "briefing", "generating", "arranging", "designing", "mixing", "mastering", "reviewing", "awaiting_approval"]
    assert run.project["brief"]["genre"] == "lofi" and run.project["brief"]["bpm"] == 82
    master = run.project["master"]["assets"]
    assert [a["label"] for a in master] == ["master"]  # lofi target is -14, so no extra streaming version
    with wave.open(master[0]["path"]) as w:
        assert w.getnframes() > 0


async def test_parallel_masters_and_job_events(make_orch):
    orch = make_orch()
    run = await orch.wait(orch.start(Idea(text="dark trap")).id)
    labels = [a["label"] for a in run.project["master"]["assets"]]
    assert labels == ["master", "streaming"]
    kinds = {j.kind for j in orch.jobs.jobs.values()}
    assert {"generate", "split", "mix", "master:master", "master:streaming"} <= kinds
    assert all(j.status == "done" for j in orch.jobs.jobs.values())


async def test_reference_adds_analysis_stage(make_orch, tmp_path):
    orch = make_orch()
    seed = await orch.wait(orch.start(Idea(text="house")).id)
    ref = seed.project["master"]["assets"][0]["path"]
    run = await orch.wait(orch.start(Idea(text="like this", reference_path=ref)).id)
    assert run.steps[0].role == "reference" and run.steps[0].stage == "analyzing_reference"
    assert "lufs_estimate" in run.project["reference"]["analysis"]


async def test_undo_redo_resume(make_orch):
    orch = make_orch()
    run = await orch.wait(orch.start(Idea(text="techno 132 bpm")).id)
    mix_step = next(s for s in run.steps if s.role == "mix_engineer")
    before_mix = mix_step.before
    orch.undo(run.id, mix_step.id)
    assert run.project == before_mix and "mix" not in run.project and "master" not in run.project
    assert [s.undone for s in run.steps] == [False] * mix_step.index + [True] * (len(run.steps) - mix_step.index)
    orch.redo(run.id)
    assert run.project["mix"] == mix_step.after["mix"]
    orch.undo(run.id)  # last active step is the mix again
    assert "mix" not in run.project
    cached_before = sum(1 for j in orch.jobs.jobs.values() if j.status == "cached")
    orch.resume(run.id)
    run = await orch.wait(run.id)
    assert run.state is S.AWAITING_APPROVAL
    assert not any(s.undone for s in run.steps) and len(run.steps) == 7
    # Same inputs re-render from cache, which is what makes undo then resume instant.
    assert sum(1 for j in orch.jobs.jobs.values() if j.status == "cached") > cached_before


async def test_approve_catalogs(make_orch):
    orch = make_orch()
    run = await orch.wait(orch.start(Idea(text="afrobeats sunset")).id)
    run = await orch.wait(orch.approve(run.id).id)
    assert run.state is S.APPROVED and run.steps[-1].role == "librarian"
    manifest = json.loads(Path(run.project["catalog"]["manifest"]).read_text())
    assert manifest["dry_run"] and "afrobeats" in manifest["tags"] and len(manifest["files"]) == 1
    with pytest.raises(RunError):
        orch.undo(run.id)


async def test_reject_and_guards(make_orch):
    orch = make_orch()
    run = orch.start(Idea(text="pop"))
    with pytest.raises(RunError):
        orch.approve(run.id)  # not awaiting approval yet
    await orch.wait(run.id)
    orch.reject(run.id, "not the vibe")
    assert run.state is S.REJECTED
    with pytest.raises(RunError):
        orch.start(Idea())


async def test_engine_failure_fails_run(make_orch):
    orch = make_orch(fail_on={"mix"})
    run = await orch.wait(orch.start(Idea(text="drill")).id)
    assert run.state is S.FAILED and "simulated failure in mix" in run.error
    assert any(j.status == "error" for j in orch.jobs.jobs.values())


async def test_cancel_mid_run(make_orch):
    orch = make_orch(latency=0.5)
    run = orch.start(Idea(text="ambient"))
    await asyncio.sleep(0.05)
    orch.cancel(run.id)
    await asyncio.sleep(0.05)
    assert run.state is S.CANCELLED
    with pytest.raises(RunError):
        orch.cancel(run.id)


class BrokenLLM(MockLLM):
    name = "broken"

    async def decide(self, role, context):
        if role.id == "producer":
            raise LLMError("model offline")
        if role.id == "arranger":
            return {"notes": "forgot the sections"}
        return await super().decide(role, context)


async def test_bad_llm_falls_back_and_is_flagged(make_orch):
    orch = make_orch(llm=BrokenLLM())
    run = await orch.wait(orch.start(Idea(text="trap")).id)
    assert run.state is S.AWAITING_APPROVAL
    flagged = {s.role for s in run.steps if s.fallback}
    assert flagged == {"producer", "arranger"}


class WildLLM(MockLLM):
    async def decide(self, role, context):
        d = await super().decide(role, context)
        if role.id == "producer":
            d.update(bpm=900, duration_s=-5)
        if role.id == "mastering":
            d.update(target_lufs=3, ceiling_dbtp=4)
        return d


async def test_out_of_range_decisions_are_clamped(make_orch):
    orch = make_orch(llm=WildLLM())
    run = await orch.wait(orch.start(Idea(text="house")).id)
    assert run.project["brief"]["bpm"] == 240 and run.project["brief"]["duration_s"] == 8
    assert run.project["master"]["target_lufs"] == -6 and run.project["master"]["ceiling_dbtp"] == 0
