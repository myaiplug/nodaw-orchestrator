// In-browser stand in for packages/agents. It reproduces the orchestrator's state machine and event shapes
// so the HUD stays usable without a backend. Nothing here renders audio. Every surface that shows
// simulated data is labelled SIMULATED by the UI.

import type { AgentEvent, Job, RoleId, Run, RunState, Step } from "./types";

const GENRES: Record<string, { bpm: number; key: string; lufs: number; sections: string[] }> = {
  trap: { bpm: 140, key: "F minor", lufs: -9, sections: ["intro", "hook", "verse", "hook", "outro"] },
  drill: { bpm: 142, key: "C# minor", lufs: -9, sections: ["intro", "hook", "verse", "hook", "outro"] },
  house: { bpm: 124, key: "A minor", lufs: -9, sections: ["intro", "build", "drop", "break", "drop", "outro"] },
  techno: { bpm: 132, key: "D minor", lufs: -9, sections: ["intro", "groove", "peak", "break", "peak", "outro"] },
  lofi: { bpm: 82, key: "Eb major", lufs: -14, sections: ["intro", "a", "b", "a", "outro"] },
  ambient: { bpm: 70, key: "E major", lufs: -16, sections: ["swell", "drift", "bloom", "fade"] },
  pop: { bpm: 112, key: "G major", lufs: -10, sections: ["intro", "verse", "pre", "chorus", "verse", "chorus", "outro"] },
  afrobeats: { bpm: 106, key: "Bb minor", lufs: -10, sections: ["intro", "verse", "hook", "verse", "hook", "outro"] },
};

const STAGES: { state: RunState; role: RoleId; render?: string[] }[] = [
  { state: "briefing", role: "producer" },
  { state: "generating", role: "composer", render: ["generate"] },
  { state: "arranging", role: "arranger" },
  { state: "designing", role: "sound_designer", render: ["split"] },
  { state: "mixing", role: "mix_engineer", render: ["mix"] },
  { state: "mastering", role: "mastering", render: ["master:master", "master:streaming"] },
  { state: "reviewing", role: "qa" },
];

const TITLES: Record<RoleId, string> = {
  producer: "Producer / Director",
  composer: "Composer / Generator",
  arranger: "Arranger",
  sound_designer: "Sound Designer",
  mix_engineer: "Mix Engineer",
  mastering: "Mastering Engineer",
  reference: "Reference Analyst",
  qa: "QA Critic",
  librarian: "Librarian / Batch Processor",
};

const uid = () => Math.random().toString(36).slice(2, 12);
const clone = <T,>(v: T): T => structuredClone(v);

class Cancelled extends Error {}

interface SimRun extends Run {
  _snap: { before: Record<string, any>; after: Record<string, any> }[];
  _token: number;
}

export class Simulator {
  private runs = new Map<string, SimRun>();
  private jobs: Job[] = [];
  private alive = true;

  constructor(private emit: (e: AgentEvent) => void, private pace = 1) {}

  get runCount() {
    return this.runs.size;
  }

  hello() {
    return { version: "simulated", dry_run: true, llm: "simulated", engines: ["simulated"], runs: [] as Run[] };
  }

  dispose() {
    this.alive = false;
  }

  async call(method: string, p: Record<string, any>): Promise<unknown> {
    const run = p.run_id ? this.runs.get(p.run_id) : undefined;
    const need = () => {
      if (!run) throw new Error("unknown run");
      return run;
    };
    switch (method) {
      case "hello":
        return { ...this.hello(), runs: [...this.runs.values()].map(this.pub) };
      case "run.start":
        return this.pub(this.start(p));
      case "run.get":
        return this.pub(need());
      case "run.list":
        return [...this.runs.values()].map(this.pub);
      case "jobs.list":
        return this.jobs.slice(-50);
      case "run.undo":
        return this.pub(this.undo(need(), p.step_id));
      case "run.redo":
        return this.pub(this.redo(need()));
      case "run.resume":
        return this.pub(this.resume(need()));
      case "run.approve":
        return this.pub(this.approve(need()));
      case "run.reject":
        return this.pub(this.finish(need(), "rejected", ["awaiting_approval"]));
      case "run.cancel":
        return this.pub(this.cancel(need()));
      default:
        throw new Error(`method not found: ${method}`);
    }
  }

  private pub = (r: SimRun): Run => {
    const { _snap, _token, ...rest } = r;
    return clone(rest);
  };

  private ev(type: string, run: SimRun | null, data: Record<string, any>) {
    if (this.alive) this.emit({ type, run_id: run?.id ?? null, ts: Date.now() / 1000, data });
  }

  private setState(run: SimRun, state: RunState) {
    run.state = state;
    run.updated = Date.now() / 1000;
    this.ev("run.state", run, { state, run: this.pub(run) });
  }

  private agent(run: SimRun, role: RoleId, status: string, message: string) {
    this.ev("agent.status", run, { role, title: TITLES[role], status, message, state: run.state });
  }

  private start(p: Record<string, any>): SimRun {
    const text = (p.text ?? "").trim();
    if (!text && !p.hum_path && !p.reference_path) throw new Error("give me an idea: text, a hum or a reference");
    const run: SimRun = {
      id: uid(),
      idea: { text: text || null, hum_path: p.hum_path ?? null, reference_path: p.reference_path ?? null, duration_s: p.duration_s ?? null },
      state: "idle",
      project: {},
      steps: [],
      error: null,
      workdir: "simulated",
      created: Date.now() / 1000,
      updated: Date.now() / 1000,
      _snap: [],
      _token: 0,
    };
    this.runs.set(run.id, run);
    this.setState(run, "idle");
    void this.drive(run, 0);
    return run;
  }

  private stagesFor(run: SimRun) {
    const ref = run.idea.hum_path || run.idea.reference_path;
    return ref ? [{ state: "analyzing_reference" as RunState, role: "reference" as RoleId }, ...STAGES] : STAGES;
  }

  private async sleep(ms: number, run: SimRun, token: number) {
    await new Promise((r) => setTimeout(r, ms * this.pace));
    if (!this.alive || run._token !== token) throw new Cancelled();
  }

  private async drive(run: SimRun, from: number) {
    const token = ++run._token;
    const stages = this.stagesFor(run);
    try {
      for (let i = from; i < stages.length; i++) {
        const { state, role, render } = stages[i] as (typeof STAGES)[number];
        this.setState(run, state);
        this.agent(run, role, "thinking", "reading the project");
        await this.sleep(650, run, token);
        this.agent(run, role, "working", "deciding");
        const before = clone(run.project);
        const { summary, decision, patch } = this.decide(run, role);
        if (render) await Promise.all(render.map((kind) => this.job(run, token, kind, role)));
        Object.assign(run.project, patch);
        const step: Step = {
          id: uid(),
          index: run.steps.length,
          stage: state,
          role,
          summary,
          decision,
          assets: [],
          started: Date.now() / 1000,
          finished: Date.now() / 1000,
          undone: false,
          fallback: false,
          changes: Object.keys(patch).sort(),
        };
        run.steps.push(step);
        run._snap.push({ before, after: clone(run.project) });
        this.agent(run, role, "done", summary);
        this.ev("run.step", run, { action: "add", step_id: step.id, run: this.pub(run) });
      }
      this.setState(run, "awaiting_approval");
    } catch (e) {
      if (e instanceof Cancelled) return;
      run.error = (e as Error).message;
      this.setState(run, "failed");
    }
  }

  private async job(run: SimRun, token: number, kind: string, role: RoleId) {
    const job: Job = { id: uid(), kind, run_id: run.id, role, status: "running", progress: 0, message: "", error: null };
    this.jobs.push(job);
    const ticks = 8;
    for (let t = 1; t <= ticks; t++) {
      await this.sleep(180 + Math.random() * 120, run, token);
      job.progress = t / ticks;
      job.message = `${kind} ${Math.round(job.progress * 100)}%`;
      this.ev("job.progress", run, { job: { ...job } });
    }
    job.status = "done";
    this.ev("job.done", run, { job: { ...job } });
  }

  private decide(run: SimRun, role: RoleId): { summary: string; decision: Record<string, any>; patch: Record<string, any> } {
    const text = (run.idea.text ?? "").toLowerCase();
    const genre = Object.keys(GENRES).find((g) => text.includes(g)) ?? "house";
    const g = GENRES[genre];
    const bpm = Number(text.match(/(\d{2,3})\s*bpm/)?.[1] ?? g.bpm);
    const brief = run.project.brief ?? { title: "Untitled", genre, bpm, key: g.key, target_lufs: g.lufs };
    switch (role) {
      case "reference":
        return { summary: "Reference profiled: dense low end, bright top", decision: {}, patch: { reference: { lufs_estimate: -10.2 } } };
      case "producer": {
        const words = text.split(/[^a-z]+/).filter((w) => w.length > 3 && w !== genre && w !== "with");
        const title = words.slice(0, 2).map((w) => w[0].toUpperCase() + w.slice(1)).join(" ") || "Untitled";
        const b = { title, genre, bpm, key: g.key, target_lufs: g.lufs, duration_s: run.idea.duration_s ?? 48 };
        return { summary: `${title}: ${genre} at ${bpm} BPM in ${g.key}`, decision: b, patch: { brief: b } };
      }
      case "composer":
        return { summary: `Generated ${brief.duration_s ?? 48}s of ${brief.genre}`, decision: { seed: 7 }, patch: { generation: { engine: "simulated" } } };
      case "arranger":
        return { summary: `Arranged ${g.sections.length} sections`, decision: { sections: g.sections }, patch: { arrangement: { sections: g.sections } } };
      case "sound_designer":
        return { summary: "Split to 4 stems, tape warmth on music bus", decision: { stems: 4 }, patch: { stems: ["drums", "bass", "vocals", "other"] } };
      case "mix_engineer":
        return { summary: "Balanced: drums -2 dB, bass mono below 120 Hz", decision: {}, patch: { mix: { master_gain_db: -1 } } };
      case "mastering":
        return {
          summary: `Mastered to ${brief.target_lufs} LUFS, plus a -14 LUFS streaming version`,
          decision: { target_lufs: brief.target_lufs, ceiling_dbtp: -1 },
          patch: { master: { target_lufs: brief.target_lufs, versions: ["master", "streaming"] } },
        };
      case "qa":
        return { summary: "Pass: loudness on target, peaks under ceiling", decision: { verdict: "pass" }, patch: { qa: { verdict: "pass" } } };
      default:
        return { summary: "Filed deliverables", decision: {}, patch: { catalog: { files: 2 } } };
    }
  }

  private requireState(run: SimRun, allowed: RunState[]) {
    if (!allowed.includes(run.state)) throw new Error(`not allowed while ${run.state}`);
  }

  private undo(run: SimRun, stepId?: string) {
    this.requireState(run, ["awaiting_approval"]);
    const active = run.steps.filter((s) => !s.undone);
    const target = stepId ? run.steps.find((s) => s.id === stepId && !s.undone) : active[active.length - 1];
    if (!target) throw new Error("nothing to undo");
    run.steps.forEach((s) => s.index >= target.index && (s.undone = true));
    run.project = clone(run._snap[target.index].before);
    this.ev("run.step", run, { action: "undo", step_id: target.id, run: this.pub(run) });
    return run;
  }

  private redo(run: SimRun) {
    this.requireState(run, ["awaiting_approval"]);
    const next = run.steps.find((s) => s.undone);
    if (!next) throw new Error("nothing to redo");
    next.undone = false;
    run.project = clone(run._snap[next.index].after);
    this.ev("run.step", run, { action: "redo", step_id: next.id, run: this.pub(run) });
    return run;
  }

  private resume(run: SimRun) {
    this.requireState(run, ["awaiting_approval"]);
    const first = run.steps.findIndex((s) => s.undone);
    if (first < 0) throw new Error("nothing to resume: every step is active");
    run.steps = run.steps.slice(0, first);
    run._snap = run._snap.slice(0, first);
    void this.drive(run, first);
    return run;
  }

  private approve(run: SimRun) {
    this.requireState(run, ["awaiting_approval"]);
    const token = ++run._token;
    void (async () => {
      try {
        this.setState(run, "cataloging");
        this.agent(run, "librarian", "working", "filing deliverables");
        await this.job(run, token, "catalog", "librarian");
        const before = clone(run.project);
        run.project.catalog = { files: 2, manifest: "simulated" };
        run.steps.push({
          id: uid(), index: run.steps.length, stage: "cataloging", role: "librarian", summary: "Filed 2 deliverables with manifest",
          decision: {}, assets: [], started: Date.now() / 1000, finished: Date.now() / 1000, undone: false, fallback: false, changes: ["catalog"],
        });
        run._snap.push({ before, after: clone(run.project) });
        this.agent(run, "librarian", "done", "Filed 2 deliverables");
        this.setState(run, "approved");
      } catch {
        /* cancelled */
      }
    })();
    return run;
  }

  private finish(run: SimRun, state: RunState, allowed: RunState[]) {
    this.requireState(run, allowed);
    run._token++;
    this.setState(run, state);
    return run;
  }

  private cancel(run: SimRun) {
    if (["approved", "rejected", "failed", "cancelled"].includes(run.state)) throw new Error(`not allowed while ${run.state}`);
    return this.finish(run, "cancelled", [run.state]);
  }
}
