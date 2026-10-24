"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useStore } from "@/lib/store";
import { ROLE_ORDER, STATE_LABEL, type AgentStatus } from "@/lib/types";
import { Bar, Panel, SimTag } from "./ui";

const TONE: Record<AgentStatus, { color: string; label: string }> = {
  idle: { color: "#4a4a55", label: "idle" },
  thinking: { color: "#8b5cff", label: "thinking" },
  working: { color: "#ff2e88", label: "working" },
  done: { color: "#4df3ff", label: "done" },
  error: { color: "#ff4d4d", label: "error" },
};

export default function AgentHud() {
  const { state, run } = useStore();
  const done = ROLE_ORDER.filter((r) => state.agents[r.id].status === "done").length;
  return (
    <Panel
      title="Crew"
      meta={
        <span className="flex items-center gap-2">
          {state.mode === "simulated" ? <SimTag /> : null}
          {run ? STATE_LABEL[run.state] : "Standby"} · {done}/9 done
        </span>
      }
    >
      <ul className="scroll-thin min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {ROLE_ORDER.map((r, i) => {
          const a = state.agents[r.id];
          const t = TONE[a.status];
          const busy = a.status === "thinking" || a.status === "working";
          return (
            <li key={r.id} className={`relative px-4 py-3 transition-colors ${busy ? "bg-white/[0.03]" : ""}`} data-role={r.id} data-status={a.status}>
              {busy ? <motion.span layoutId="crew-focus" className="absolute inset-y-0 left-0 w-px bg-magenta" /> : null}
              <div className="flex items-center gap-3">
                <span className="w-5 font-mono text-[10px] text-faint">{String(i + 1).padStart(2, "0")}</span>
                <span className="w-8 font-mono text-[10px] tracking-[0.12em]" style={{ color: t.color }}>
                  {r.code}
                </span>
                <span className={`flex-1 truncate text-[13px] ${a.status === "idle" ? "text-ink/45" : "text-ink"}`}>{r.title}</span>
                <span className="flex items-center gap-1.5 font-mono text-[9.5px] uppercase tracking-[0.14em]" style={{ color: t.color }}>
                  <motion.span
                    className="h-1.5 w-1.5 rounded-full"
                    style={{ background: t.color }}
                    animate={busy ? { opacity: [1, 0.25, 1] } : { opacity: 1 }}
                    transition={{ duration: 0.9, repeat: busy ? Infinity : 0 }}
                  />
                  {t.label}
                </span>
              </div>
              <AnimatePresence initial={false}>
                {a.status !== "idle" ? (
                  <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden pl-16">
                    <p className="mt-1.5 line-clamp-2 text-[12px] leading-snug text-mute">{a.message}</p>
                    {busy ? (
                      <div className="mt-2">
                        <Bar value={a.status === "working" ? a.progress : null} color={t.color} />
                      </div>
                    ) : null}
                  </motion.div>
                ) : null}
              </AnimatePresence>
            </li>
          );
        })}
      </ul>
    </Panel>
  );
}
