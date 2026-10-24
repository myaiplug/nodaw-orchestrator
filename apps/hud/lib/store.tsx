"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useReducer, useRef, type ReactNode } from "react";
import { AgentClient, type Hello, type Mode } from "./client";
import { signal } from "./signal";
import { ROLE_ORDER, isLive, type AgentEvent, type AgentView, type Job, type RoleId, type Run } from "./types";

export interface LogLine {
  id: number;
  ts: number;
  tone: "info" | "ok" | "warn" | "err";
  text: string;
}

interface State {
  mode: Mode;
  modeReason?: string;
  hello?: Hello;
  runs: Record<string, Run>;
  currentId: string | null;
  agents: Record<RoleId, AgentView>;
  jobs: Record<string, Job>;
  log: LogLine[];
  toast: { id: number; text: string; tone: "ok" | "err" } | null;
}

type Action =
  | { t: "mode"; mode: Mode; reason?: string; hello?: Hello }
  | { t: "event"; e: AgentEvent }
  | { t: "run"; run: Run; focus?: boolean }
  | { t: "focus"; id: string }
  | { t: "toast"; text: string; tone: "ok" | "err" };

const idleAgents = () =>
  Object.fromEntries(ROLE_ORDER.map((r) => [r.id, { status: "idle", message: "", progress: null, updated: 0 }])) as Record<RoleId, AgentView>;

const initial: State = { mode: "connecting", runs: {}, currentId: null, agents: idleAgents(), jobs: {}, log: [], toast: null };

let seq = 0;
const line = (s: State, tone: LogLine["tone"], text: string, ts = Date.now() / 1000): LogLine[] =>
  [...s.log, { id: ++seq, ts, tone, text }].slice(-120);

function reduce(s: State, a: Action): State {
  switch (a.t) {
    case "mode": {
      const text = a.mode === "live" ? "Connected to agents server" : a.mode === "simulated" ? `Simulated mode: ${a.reason ?? "no server"}` : "Connecting";
      const reset = a.mode !== s.mode && a.mode !== "connecting";
      return {
        ...s,
        mode: a.mode,
        modeReason: a.reason,
        hello: a.hello ?? s.hello,
        runs: reset ? Object.fromEntries((a.hello?.runs ?? []).map((r: Run) => [r.id, r])) : s.runs,
        currentId: reset ? (a.hello?.runs?.at(-1)?.id ?? null) : s.currentId,
        agents: reset ? idleAgents() : s.agents,
        log: line(s, a.mode === "simulated" ? "warn" : "info", text),
      };
    }
    case "run":
      return { ...s, runs: { ...s.runs, [a.run.id]: a.run }, currentId: a.focus || !s.currentId ? a.run.id : s.currentId };
    case "focus":
      return { ...s, currentId: a.id };
    case "toast":
      return { ...s, toast: { id: ++seq, text: a.text, tone: a.tone } };
    case "event": {
      const { type, data, ts, run_id } = a.e;
      const mine = !run_id || !s.currentId || run_id === s.currentId;
      if (type === "run.state" || type === "run.step") {
        const run = data.run as Run;
        const fresh = !s.runs[run.id];
        let agents = s.agents;
        if (fresh && run.state === "idle") agents = idleAgents();
        const msg =
          type === "run.state"
            ? `${run.id.slice(0, 6)} state ${data.state}${run.error ? `: ${run.error}` : ""}`
            : `${run.id.slice(0, 6)} step ${data.action}`;
        const tone = run.state === "failed" ? "err" : run.state === "approved" ? "ok" : "info";
        return {
          ...s,
          runs: { ...s.runs, [run.id]: run },
          currentId: fresh ? run.id : s.currentId,
          agents,
          log: line(s, tone, msg, ts),
        };
      }
      if (type === "agent.status") {
        if (!mine) return s;
        const role = data.role as RoleId;
        const prev = s.agents[role] ?? { progress: null };
        const view: AgentView = { status: data.status, message: data.message ?? "", progress: data.status === "thinking" ? null : prev.progress, updated: ts };
        const log = data.status === "thinking" ? s.log : line(s, data.status === "done" ? "ok" : "info", `${data.title}: ${data.message}`, ts);
        return { ...s, agents: { ...s.agents, [role]: view }, log };
      }
      if (type.startsWith("job.")) {
        const job = data.job as Job;
        const jobs = { ...s.jobs, [job.id]: job };
        if (!mine || !job.role) return { ...s, jobs };
        const prev = s.agents[job.role];
        const status = type === "job.error" ? "error" : prev.status;
        const agents = { ...s.agents, [job.role]: { ...prev, status, progress: job.progress, updated: ts } };
        const log =
          type === "job.error"
            ? line(s, "err", `${job.kind} failed: ${job.error}`, ts)
            : type === "job.done"
              ? line(s, "ok", `${job.kind} ${data.cached ? "cache hit" : "rendered"}`, ts)
              : s.log;
        return { ...s, jobs, agents, log };
      }
      if (type === "run.log") return { ...s, log: line(s, data.level === "error" ? "err" : data.level === "warning" ? "warn" : "info", data.message, ts) };
      return s;
    }
  }
}

interface Api {
  state: State;
  run: Run | null;
  start: (idea: { text?: string; hum?: Blob | null; reference?: File | null; duration_s?: number }) => Promise<void>;
  act: (method: "undo" | "redo" | "resume" | "approve" | "reject" | "cancel", params?: Record<string, unknown>) => Promise<void>;
  focus: (id: string) => void;
  reconnect: (sim?: boolean) => void;
  toast: (text: string, tone?: "ok" | "err") => void;
}

const Ctx = createContext<Api | null>(null);

export function StoreProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(reduce, initial);
  const clientRef = useRef<AgentClient | null>(null);

  useEffect(() => {
    const client = new AgentClient();
    clientRef.current = client;
    const offE = client.onEvent((e) => {
      if (e.type === "run.step" && e.data.action === "add") signal.activity.pulse = 1;
      dispatch({ t: "event", e });
    });
    const offM = client.onMode((mode, info) => dispatch({ t: "mode", mode, ...info }));
    const forced = new URLSearchParams(window.location.search).has("sim");
    client.connect({ forceSimulated: forced });
    return () => {
      offE();
      offM();
      client.dispose();
    };
  }, []);

  const run = state.currentId ? (state.runs[state.currentId] ?? null) : null;

  // Feed the terrain's synthetic field from what the crew is doing.
  useEffect(() => {
    const working = ROLE_ORDER.findIndex((r) => ["thinking", "working"].includes(state.agents[r.id].status));
    const live = run ? isLive(run.state) : false;
    const job = Object.values(state.jobs).filter((j) => j.run_id === run?.id && j.status === "running").at(-1);
    signal.activity.energy = live ? 0.62 : run?.state === "awaiting_approval" ? 0.3 : 0.14;
    signal.activity.focus = live ? working : -1;
    signal.activity.progress = job?.progress ?? 0;
  }, [state.agents, state.jobs, run]);

  const toast = useCallback((text: string, tone: "ok" | "err" = "ok") => dispatch({ t: "toast", text, tone }), []);

  const start = useCallback<Api["start"]>(
    async ({ text, hum, reference, duration_s }) => {
      const c = clientRef.current!;
      try {
        const hum_path = hum ? await c.upload(hum, `hum.${hum.type.includes("ogg") ? "ogg" : hum.type.includes("mp4") ? "m4a" : "webm"}`) : undefined;
        const reference_path = reference ? await c.upload(reference, reference.name) : undefined;
        const r = await c.call<Run>("run.start", { text: text?.trim() || undefined, hum_path, reference_path, duration_s });
        dispatch({ t: "run", run: r, focus: true });
      } catch (e) {
        toast((e as Error).message, "err");
      }
    },
    [toast],
  );

  const act = useCallback<Api["act"]>(
    async (method, params = {}) => {
      const id = state.currentId;
      if (!id) return toast("No run selected", "err");
      try {
        const r = await clientRef.current!.call<Run>(`run.${method}`, { run_id: id, ...params });
        dispatch({ t: "run", run: r });
      } catch (e) {
        toast((e as Error).message, "err");
      }
    },
    [state.currentId, toast],
  );

  const api = useMemo<Api>(
    () => ({
      state,
      run,
      start,
      act,
      toast,
      focus: (id) => dispatch({ t: "focus", id }),
      reconnect: (sim) => clientRef.current?.connect({ forceSimulated: sim }),
    }),
    [state, run, start, act, toast],
  );

  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}

export function useStore(): Api {
  const v = useContext(Ctx);
  if (!v) throw new Error("useStore outside StoreProvider");
  return v;
}
