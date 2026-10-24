// Control bus client. Live mode speaks JSON-RPC 2.0 over the agents WebSocket; when the server is not
// reachable the HUD switches to the in-browser simulator, which emits the same event shapes and is
// labelled SIMULATED everywhere it shows.

import { agentsUrl, agentsWs } from "./config";
import { Simulator } from "./simulator";
import type { AgentEvent } from "./types";

export type Mode = "connecting" | "live" | "simulated";

export interface Hello {
  version: string;
  dry_run: boolean;
  llm: string;
  engines: string[];
  runs: any[];
}

type Listener = (e: AgentEvent) => void;
type ModeListener = (m: Mode, info: { reason?: string; hello?: Hello }) => void;

export class AgentClient {
  mode: Mode = "connecting";
  private ws: WebSocket | null = null;
  private sim: Simulator | null = null;
  private seq = 0;
  private pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
  private listeners = new Set<Listener>();
  private modeListeners = new Set<ModeListener>();
  private disposed = false;
  private forced = false;
  private probe: ReturnType<typeof setInterval> | null = null;

  onEvent(fn: Listener) {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  }

  onMode(fn: ModeListener) {
    this.modeListeners.add(fn);
    return () => {
      this.modeListeners.delete(fn);
    };
  }

  private setMode(m: Mode, info: { reason?: string; hello?: Hello } = {}) {
    this.mode = m;
    this.modeListeners.forEach((fn) => fn(m, info));
  }

  private emit(e: AgentEvent) {
    this.listeners.forEach((fn) => fn(e));
  }

  connect(opts: { forceSimulated?: boolean; timeoutMs?: number } = {}) {
    this.closeSocket();
    this.stopProbe();
    this.forced = !!opts.forceSimulated;
    if (opts.forceSimulated) return this.simulate("forced by ?sim=1");
    this.setMode("connecting");
    let ws: WebSocket;
    try {
      ws = new WebSocket(agentsWs());
    } catch {
      return this.simulate(`cannot open ${agentsWs()}`);
    }
    this.ws = ws;
    const timer = setTimeout(() => {
      if (this.mode === "connecting") {
        ws.close();
        this.simulate(`no answer from ${agentsWs()}`);
      }
    }, opts.timeoutMs ?? 2500);
    ws.onopen = async () => {
      clearTimeout(timer);
      try {
        const hello = (await this.call("hello")) as Hello;
        this.sim = null;
        this.setMode("live", { hello });
      } catch (e) {
        this.simulate(`handshake failed: ${(e as Error).message}`);
      }
    };
    ws.onmessage = (msg) => {
      let data: any;
      try {
        data = JSON.parse(msg.data);
      } catch {
        return;
      }
      if (data.method === "event") return this.emit(data.params as AgentEvent);
      const p = this.pending.get(data.id);
      if (!p) return;
      this.pending.delete(data.id);
      if (data.error) p.reject(new Error(data.error.message));
      else p.resolve(data.result);
    };
    ws.onclose = () => {
      clearTimeout(timer);
      this.pending.forEach((p) => p.reject(new Error("connection closed")));
      this.pending.clear();
      if (this.ws === ws && !this.disposed) this.simulate(`lost ${agentsWs()}`);
    };
  }

  private simulate(reason: string) {
    this.closeSocket();
    if (!this.sim) this.sim = new Simulator((e) => this.emit(e));
    this.setMode("simulated", { reason, hello: this.sim.hello() });
    if (!this.forced) this.startProbe();
  }

  /** While on the fallback, check for the real server and switch over if no simulated run has started yet. */
  private startProbe() {
    if (this.probe) return;
    this.probe = setInterval(async () => {
      if (this.disposed || this.mode !== "simulated" || (this.sim?.runCount ?? 0) > 0) return this.stopProbe();
      try {
        const res = await fetch(`${agentsUrl()}/api/health`, { cache: "no-store" });
        if (res.ok && this.mode === "simulated") this.connect();
      } catch {
        // Still offline, keep simulating.
      }
    }, 5000);
  }

  private stopProbe() {
    if (this.probe) clearInterval(this.probe);
    this.probe = null;
  }

  private closeSocket() {
    const ws = this.ws;
    this.ws = null;
    if (ws && ws.readyState <= WebSocket.OPEN) ws.close();
  }

  call<T = any>(method: string, params: Record<string, unknown> = {}): Promise<T> {
    if (this.mode === "simulated" && this.sim) return this.sim.call(method, params) as Promise<T>;
    const ws = this.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN) return Promise.reject(new Error("agents server not connected"));
    const id = ++this.seq;
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ jsonrpc: "2.0", id, method, params }));
    });
  }

  /** Upload a hum or reference. Returns a server side path the orchestrator can read. */
  async upload(file: Blob, name: string): Promise<string> {
    if (this.mode !== "live") return `simulated://${name}`;
    const form = new FormData();
    form.append("file", file, name);
    const res = await fetch(`${agentsUrl()}/api/uploads`, { method: "POST", body: form });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `upload failed (${res.status})`);
    return (await res.json()).path as string;
  }

  dispose() {
    this.disposed = true;
    this.stopProbe();
    this.closeSocket();
    this.sim?.dispose();
  }
}
