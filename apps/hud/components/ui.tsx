"use client";

import { motion } from "framer-motion";
import type { ButtonHTMLAttributes, ReactNode } from "react";

export function Panel({ title, meta, children, className = "" }: { title: string; meta?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`glass corner flex min-h-0 flex-col ${className}`} aria-label={title}>
      <header className="flex items-center justify-between border-b border-line px-4 py-2.5">
        <h2 className="label !text-ink/80">{title}</h2>
        {meta ? <div className="label">{meta}</div> : null}
      </header>
      {children}
    </section>
  );
}

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex h-5 min-w-5 items-center justify-center rounded-[3px] border border-white/15 bg-white/[0.04] px-1 font-mono text-[10px] text-mute">
      {children}
    </kbd>
  );
}

type Tone = "ghost" | "solid" | "danger" | "ok";

export function Button({ tone = "ghost", hint, children, className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { tone?: Tone; hint?: string }) {
  const tones: Record<Tone, string> = {
    ghost: "border-white/12 text-ink/85 hover:border-white/30 hover:bg-white/[0.04]",
    solid: "border-transparent bg-ink text-void hover:bg-white",
    danger: "border-blood/40 text-blood hover:bg-blood/10",
    ok: "border-acid/50 text-acid hover:bg-acid/10",
  };
  return (
    <button
      {...rest}
      className={`group inline-flex h-9 items-center justify-center gap-2 rounded-[4px] border px-3 font-mono text-[11px] uppercase tracking-[0.14em] transition-colors disabled:pointer-events-none disabled:opacity-30 ${tones[tone]} ${className}`}
    >
      {children}
      {hint ? <Kbd>{hint}</Kbd> : null}
    </button>
  );
}

export const CONFIDENCE: Record<string, { label: string; color: string; note: string }> = {
  exact: { label: "Exact", color: "#d7ff3a", note: "Same math, formula translated" },
  approximate: { label: "Approx", color: "#4df3ff", note: "Same DSP family, heuristic params" },
  procedural: { label: "Recipe", color: "#8b5cff", note: "Character rebuilt, algorithm not public" },
  name_only: { label: "Name only", color: "#ffb547", note: "Identified, params opaque" },
  unmapped: { label: "Unmapped", color: "#ff4d4d", note: "No open counterpart" },
};

export function Confidence({ value }: { value: string }) {
  const c = CONFIDENCE[value] ?? CONFIDENCE.unmapped;
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-[3px] border px-1.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.12em]"
      style={{ color: c.color, borderColor: `${c.color}55`, background: `${c.color}0f` }}
      title={c.note}
    >
      <span className="h-1 w-1 rounded-full" style={{ background: c.color }} />
      {c.label}
    </span>
  );
}

export function Bar({ value, color = "var(--color-cyan)" }: { value: number | null; color?: string }) {
  return (
    <div className="relative h-[2px] w-full overflow-hidden bg-white/[0.06]">
      {value === null ? (
        <motion.div
          className="absolute inset-y-0 w-1/3"
          style={{ background: `linear-gradient(90deg, transparent, ${color}, transparent)` }}
          animate={{ x: ["-100%", "300%"] }}
          transition={{ duration: 1.2, repeat: Infinity, ease: "easeInOut" }}
        />
      ) : (
        <motion.div className="absolute inset-y-0 left-0" style={{ background: color }} animate={{ width: `${Math.round(value * 100)}%` }} transition={{ duration: 0.25 }} />
      )}
    </div>
  );
}

export function SimTag() {
  return (
    <span className="inline-flex items-center gap-1 rounded-[3px] border border-amber/50 bg-amber/10 px-1.5 py-0.5 font-mono text-[9.5px] uppercase tracking-[0.14em] text-amber">
      Simulated
    </span>
  );
}
