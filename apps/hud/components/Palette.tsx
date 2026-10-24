"use client";

import { AnimatePresence, motion } from "framer-motion";
import { useEffect, useMemo, useRef, useState } from "react";
import { Kbd } from "./ui";

export interface Command {
  id: string;
  label: string;
  group: string;
  hint?: string;
  disabled?: boolean;
  run: () => void;
}

function score(q: string, s: string): number {
  if (!q) return 1;
  const t = s.toLowerCase();
  if (t.includes(q)) return 2 - t.indexOf(q) / 100;
  let i = 0;
  for (const ch of t) if (ch === q[i]) i++;
  return i === q.length ? 0.5 : 0;
}

export default function Palette({ open, onClose, commands }: { open: boolean; onClose: () => void; commands: Command[] }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  const items = useMemo(
    () =>
      commands
        .filter((c) => !c.disabled)
        .map((c) => ({ c, s: score(q.trim().toLowerCase(), `${c.group} ${c.label}`) }))
        .filter((x) => x.s > 0)
        .sort((a, b) => b.s - a.s)
        .map((x) => x.c),
    [commands, q],
  );

  useEffect(() => {
    if (open) {
      setQ("");
      setI(0);
      requestAnimationFrame(() => input.current?.focus());
    }
  }, [open]);

  useEffect(() => setI(0), [q]);

  function exec(c?: Command) {
    if (!c) return;
    onClose();
    c.run();
  }

  return (
    <AnimatePresence>
      {open ? (
        <motion.div className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 px-4 pt-[14vh] backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onMouseDown={onClose}>
          <motion.div
            role="dialog"
            aria-modal
            aria-label="Command palette"
            className="glass corner w-full max-w-[560px]"
            initial={{ y: -12, scale: 0.98 }}
            animate={{ y: 0, scale: 1 }}
            exit={{ y: -8, opacity: 0 }}
            transition={{ type: "spring", stiffness: 420, damping: 34 }}
            onMouseDown={(e) => e.stopPropagation()}
          >
            <div className="flex items-center gap-3 border-b border-line px-4">
              <span className="font-mono text-[12px] text-magenta">&gt;</span>
              <input
                ref={input}
                value={q}
                onChange={(e) => setQ(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowDown") {
                    e.preventDefault();
                    setI((v) => Math.min(items.length - 1, v + 1));
                  } else if (e.key === "ArrowUp") {
                    e.preventDefault();
                    setI((v) => Math.max(0, v - 1));
                  } else if (e.key === "Enter") {
                    e.preventDefault();
                    exec(items[i]);
                  } else if (e.key === "Escape") {
                    onClose();
                  }
                }}
                placeholder="Type a command"
                className="h-12 flex-1 bg-transparent font-mono text-[13px] text-ink placeholder:text-faint focus:outline-none"
                aria-controls="palette-list"
                aria-activedescendant={items[i] ? `cmd-${items[i].id}` : undefined}
              />
              <Kbd>esc</Kbd>
            </div>
            <ul id="palette-list" role="listbox" className="scroll-thin max-h-[52vh] overflow-y-auto py-1.5">
              {items.length === 0 ? <li className="px-4 py-6 text-center font-mono text-[11px] text-faint">No command matches</li> : null}
              {items.map((c, k) => (
                <li
                  key={c.id}
                  id={`cmd-${c.id}`}
                  role="option"
                  aria-selected={k === i}
                  onMouseEnter={() => setI(k)}
                  onClick={() => exec(c)}
                  className={`mx-1.5 flex cursor-pointer items-center justify-between rounded-[3px] px-3 py-2.5 ${k === i ? "bg-white/[0.07]" : ""}`}
                >
                  <span className="flex items-center gap-3">
                    <span className="w-16 font-mono text-[9.5px] uppercase tracking-[0.14em] text-faint">{c.group}</span>
                    <span className="text-[13px] text-ink">{c.label}</span>
                  </span>
                  {c.hint ? <Kbd>{c.hint}</Kbd> : null}
                </li>
              ))}
            </ul>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
