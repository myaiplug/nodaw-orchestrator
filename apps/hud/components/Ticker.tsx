"use client";

import { useEffect, useRef } from "react";
import { useStore } from "@/lib/store";

const TONE = { info: "text-mute", ok: "text-cyan", warn: "text-amber", err: "text-blood" } as const;

export default function Ticker() {
  const { state } = useStore();
  const box = useRef<HTMLOListElement>(null);
  useEffect(() => {
    box.current?.scrollTo({ top: box.current.scrollHeight });
  }, [state.log.length]);
  return (
    <ol ref={box} className="scroll-thin h-full overflow-y-auto font-mono text-[10.5px] leading-[1.7]" aria-live="polite" aria-label="Event log">
      {state.log.slice(-40).map((l) => (
        <li key={l.id} className="flex gap-3 whitespace-nowrap">
          <span className="text-faint">{new Date(l.ts * 1000).toLocaleTimeString([], { hour12: false })}</span>
          <span className={`truncate ${TONE[l.tone]}`}>{l.text}</span>
        </li>
      ))}
    </ol>
  );
}
