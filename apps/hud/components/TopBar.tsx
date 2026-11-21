"use client";

import { motion } from "framer-motion";
import { useStore } from "@/lib/store";
import { STAGE_RAIL, TERMINAL } from "@/lib/types";
import { Kbd } from "./ui";

export function StageRail() {
  const { run } = useStore();
  const at = run ? STAGE_RAIL.findIndex((s) => s.state === run.state) : -1;
  const done = run && (TERMINAL.includes(run.state) || run.state === "cataloging");
  return (
    <ol className="flex items-center gap-1" aria-label="Orchestrator stages">
      {STAGE_RAIL.map((s, i) => {
        const past = done || (at >= 0 && i < at);
        const now = i === at;
        return (
          <li key={s.state} className="flex items-center gap-1">
            <span className={`flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.14em] ${now ? "text-ink" : past ? "text-ink/55" : "text-faint"}`}>
              <span className="relative flex h-1.5 w-1.5">
                {now ? <motion.span className="absolute inset-0 rounded-full bg-magenta" animate={{ scale: [1, 2.4], opacity: [0.8, 0] }} transition={{ duration: 1.4, repeat: Infinity }} /> : null}
                <span className={`relative h-1.5 w-1.5 rounded-full ${now ? "bg-magenta" : past ? "bg-cyan" : "bg-white/15"}`} />
              </span>
              <span className="hidden xl:inline">{s.label}</span>
            </span>
            {i < STAGE_RAIL.length - 1 ? <span className={`h-px w-3 xl:w-5 ${past ? "bg-cyan/50" : "bg-white/10"}`} /> : null}
          </li>
        );
      })}
    </ol>
  );
}

export default function TopBar({ onPalette }: { onPalette: () => void }) {
  const { state, reconnect } = useStore();
  const { mode, hello, modeReason } = state;
  const pill =
    mode === "live"
      ? { text: hello?.dry_run ? "Live · dry run" : "Live", cls: "border-cyan/40 text-cyan", dot: "bg-cyan" }
      : mode === "simulated"
        ? { text: "Simulated", cls: "border-amber/50 text-amber bg-amber/10", dot: "bg-amber" }
        : { text: "Connecting", cls: "border-white/15 text-mute", dot: "bg-mute" };
  return (
    <header className="relative z-20 flex h-14 items-center justify-between gap-4 border-b border-line bg-void/40 px-4 backdrop-blur-md md:px-6">
      <div className="flex items-center gap-3">
        <span className="chroma font-mono text-[13px] font-semibold tracking-[0.3em]">NODAW</span>
        <span className="hidden font-mono text-[10px] tracking-[0.3em] text-faint sm:inline">/ ORCHESTRATOR</span>
      </div>
      <div className="hidden md:block">
        <StageRail />
      </div>
      <div className="flex items-center gap-2">
        <button
          onClick={() => reconnect()}
          title={mode === "simulated" ? `${modeReason ?? ""}. Click to retry the agents server.` : hello ? `LLM ${hello.llm}, engines ${hello.engines.join(", ")}` : ""}
          className={`inline-flex h-7 items-center gap-2 rounded-full border px-3 font-mono text-[10px] uppercase tracking-[0.16em] ${pill.cls}`}
        >
          <span className={`h-1.5 w-1.5 rounded-full ${pill.dot}`} />
          {pill.text}
        </button>
        <button onClick={onPalette} className="hidden h-7 items-center gap-1.5 rounded-full border border-white/12 px-2.5 text-mute hover:text-ink sm:inline-flex" aria-label="Open command palette">
          <Kbd>⌘</Kbd>
          <Kbd>K</Kbd>
        </button>
      </div>
    </header>
  );
}
