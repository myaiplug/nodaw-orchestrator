"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useState } from "react";
import { fileUrl } from "@/lib/config";
import { signal } from "@/lib/signal";
import { useStore } from "@/lib/store";
import { ROLE_ORDER, STATE_LABEL, isLive } from "@/lib/types";
import { Button, SimTag } from "./ui";

const CODE = Object.fromEntries(ROLE_ORDER.map((r) => [r.id, r]));

export default function Approval() {
  const { run, act, state } = useStore();
  const [playing, setPlaying] = useState<string | null>(null);

  useEffect(() => signal.subscribe(() => signal.source !== "file" && setPlaying(null)), []);

  if (!run) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-10 text-center">
        <div className="label">Nothing to review</div>
        <p className="max-w-[280px] text-[13px] text-mute">Start a run. When the crew finishes mastering, it stops here and waits for your call.</p>
      </div>
    );
  }

  const awaiting = run.state === "awaiting_approval";
  const active = run.steps.filter((s) => !s.undone);
  const canRedo = awaiting && run.steps.some((s) => s.undone);
  const masters: { label?: string; path?: string; meta?: Record<string, any> }[] = run.project.master?.assets ?? [];
  const qa = run.project.qa;
  const sim = state.mode === "simulated";

  function play(label: string, path?: string) {
    if (playing === label) {
      signal.pause();
      return setPlaying(null);
    }
    const url = fileUrl(run!.id, path);
    if (!url) return;
    signal.play(url, `${run!.project.brief?.title ?? "render"} ${label}`);
    setPlaying(label);
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="border-b border-line px-5 py-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="truncate text-[20px] font-light tracking-tight">{run.project.brief?.title ?? run.idea.text ?? "Untitled run"}</div>
            <div className="mt-1 font-mono text-[10.5px] uppercase tracking-[0.14em] text-mute">
              {run.project.brief ? `${run.project.brief.genre} · ${run.project.brief.bpm} BPM · ${run.project.brief.key}` : run.id}
            </div>
          </div>
          <div className="flex shrink-0 flex-col items-end gap-1.5">
            <span className={`font-mono text-[10px] uppercase tracking-[0.16em] ${run.state === "approved" ? "text-acid" : run.state === "failed" || run.state === "rejected" ? "text-blood" : awaiting ? "text-magenta" : "text-cyan"}`}>
              {STATE_LABEL[run.state]}
            </span>
            {sim ? <SimTag /> : null}
          </div>
        </div>
        {run.error ? <p className="mt-3 rounded-[3px] border border-blood/30 bg-blood/5 px-3 py-2 font-mono text-[11px] text-blood">{run.error}</p> : null}
        {masters.length ? (
          <div className="mt-4 flex flex-wrap gap-2">
            {masters.map((m) => {
              const label = m.label ?? "master";
              const url = sim ? null : fileUrl(run.id, m.path);
              return (
                <button
                  key={label}
                  disabled={!url}
                  onClick={() => play(label, m.path)}
                  className={`flex items-center gap-2.5 rounded-[4px] border px-3 py-2 text-left transition-colors disabled:opacity-40 ${playing === label ? "border-magenta/60 bg-magenta/10" : "border-white/10 hover:border-white/25"}`}
                  title={url ? "Play through the terrain" : "No audio in simulated mode"}
                >
                  <span className="flex h-5 w-5 items-center justify-center rounded-full border border-white/20 text-[8px]">{playing === label ? "❚❚" : "▶"}</span>
                  <span>
                    <span className="block font-mono text-[10px] uppercase tracking-[0.14em] text-ink">{label}</span>
                    <span className="block font-mono text-[10px] text-mute">{m.meta?.target_lufs != null ? `${m.meta.target_lufs} LUFS` : ""}</span>
                  </span>
                </button>
              );
            })}
            {qa ? (
              <span className={`ml-auto self-center font-mono text-[10px] uppercase tracking-[0.14em] ${qa.verdict === "pass" ? "text-acid" : "text-amber"}`}>QA {qa.verdict}</span>
            ) : null}
          </div>
        ) : null}
      </div>

      <ol className="scroll-thin min-h-0 flex-1 overflow-y-auto py-2" aria-label="Step log">
        <AnimatePresence initial={false}>
          {run.steps.map((s) => {
            const r = CODE[s.role];
            return (
              <motion.li
                key={s.id}
                layout
                initial={{ opacity: 0, x: 8 }}
                animate={{ opacity: s.undone ? 0.38 : 1, x: 0 }}
                exit={{ opacity: 0 }}
                className="group relative flex gap-3 px-5 py-2.5"
                data-undone={s.undone}
              >
                <div className="flex w-9 flex-col items-center">
                  <span className={`font-mono text-[10px] ${s.undone ? "text-faint" : "text-cyan"}`}>{String(s.index + 1).padStart(2, "0")}</span>
                  <span className="mt-1 w-px flex-1 bg-white/10" />
                </div>
                <div className="min-w-0 flex-1 pb-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[10px] tracking-[0.12em] text-magenta">{r?.code}</span>
                    <span className="truncate text-[12px] text-mute">{r?.title}</span>
                    {s.fallback ? <span className="rounded-[3px] border border-amber/40 px-1 font-mono text-[9px] uppercase text-amber" title="The LLM reply was unusable, rule based defaults were used">fallback</span> : null}
                    {s.undone ? <span className="font-mono text-[9px] uppercase tracking-[0.14em] text-faint">undone</span> : null}
                  </div>
                  <p className={`mt-0.5 text-[13px] leading-snug ${s.undone ? "text-ink/60 line-through decoration-white/20" : "text-ink"}`}>{s.summary}</p>
                  {s.changes.length ? (
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {s.changes.map((c) => (
                        <span key={c} className="rounded-[2px] bg-white/[0.05] px-1.5 py-px font-mono text-[9.5px] text-mute">
                          {c}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
                {awaiting && !s.undone ? (
                  <button
                    onClick={() => void act("undo", { step_id: s.id })}
                    className="self-start rounded-[3px] border border-white/10 px-2 py-1 font-mono text-[9.5px] uppercase tracking-[0.12em] text-mute opacity-0 transition-opacity hover:text-ink focus:opacity-100 group-hover:opacity-100"
                  >
                    Undo from here
                  </button>
                ) : null}
              </motion.li>
            );
          })}
        </AnimatePresence>
        {isLive(run.state) ? (
          <li className="flex items-center gap-3 px-5 py-3">
            <motion.span className="ml-3.5 h-1.5 w-1.5 rounded-full bg-magenta" animate={{ opacity: [1, 0.2, 1] }} transition={{ duration: 1, repeat: Infinity }} />
            <span className="font-mono text-[10.5px] uppercase tracking-[0.14em] text-mute">{STATE_LABEL[run.state]}</span>
          </li>
        ) : null}
        {run.state === "approved" && run.project.catalog?.files ? (
          <li className="mx-5 mt-2 rounded-[4px] border border-acid/30 bg-acid/5 px-3 py-2.5">
            <div className="label !text-acid">Deliverables</div>
            <ul className="mt-1.5 space-y-0.5 font-mono text-[10.5px] text-ink/80">
              {(Array.isArray(run.project.catalog.files) ? run.project.catalog.files : []).map((f: string) => (
                <li key={f} className="truncate" title={f}>
                  {f.split(/[\\/]/).pop()}
                </li>
              ))}
            </ul>
          </li>
        ) : null}
      </ol>

      <div className="grid grid-cols-3 gap-2 border-t border-line p-4 sm:grid-cols-5">
        <Button onClick={() => void act("undo")} disabled={!awaiting || !active.length} hint="U">
          Undo
        </Button>
        <Button onClick={() => void act("redo")} disabled={!canRedo} hint="⇧U">
          Redo
        </Button>
        <Button onClick={() => void act("resume")} disabled={!canRedo} hint="R">
          Resume
        </Button>
        <Button tone="danger" onClick={() => void act("reject")} disabled={!awaiting} hint="X">
          Reject
        </Button>
        <Button tone="ok" onClick={() => void act("approve")} disabled={!awaiting || canRedo} hint="A" className="col-span-2 sm:col-span-1">
          Approve
        </Button>
      </div>
    </div>
  );
}
