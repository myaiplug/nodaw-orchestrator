"use client";

import { AnimatePresence, motion } from "framer-motion";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { translatorUrl } from "@/lib/config";
import { useStore } from "@/lib/store";
import { Button, CONFIDENCE, Confidence } from "./ui";

interface Param {
  value: unknown;
  unit?: string;
  source?: string;
}
interface Slot {
  index: number;
  plugin: { name?: string; internal_name?: string; kind?: string; vendor?: string; decoded?: boolean; params?: Record<string, Param> };
  enabled?: boolean;
  mix?: number;
  mapping: {
    fl_plugin: string | null;
    family?: string;
    confidence: string;
    chain: { type: string; label?: string; params?: Record<string, Param>; note?: string }[];
    targets: { engine: string; plugin: string; uri?: string }[];
    caveats: string[];
  };
}
interface Insert {
  index: number;
  name: string;
  enabled?: boolean;
  gain_db?: Param;
  pan?: Param;
  routes_to?: number[];
  slots: Slot[];
}
interface Translation {
  recipe: { project: { title?: string; tempo?: number; fl_version?: string }; source: { filename?: string }; mixer: Insert[]; warnings: string[] };
  summary: { title?: string; tempo?: number; channels: number; patterns: number; notes: number; inserts_used: number; plugin_slots: number; confidence: Record<string, number> };
}

const fmt = (p?: Param) => (p == null ? "" : `${typeof p.value === "number" ? +p.value.toFixed(2) : String(p.value)}${p.unit ? ` ${p.unit}` : ""}`);
const ORDER = ["exact", "approximate", "procedural", "name_only", "unmapped"];

export interface RecipeHandle {
  load: (f: File) => void;
  pick: () => void;
  demo: () => void;
}

const RecipeViewer = forwardRef<RecipeHandle>(function RecipeViewer(_, ref) {
  const { toast } = useStore();
  const [data, setData] = useState<Translation | null>(null);
  const [origin, setOrigin] = useState<"translator" | "bundled" | null>(null);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  // Resolved after mount so the server render and the first client render agree.
  const [endpoint, setEndpoint] = useState("");
  useEffect(() => setEndpoint(translatorUrl()), []);
  const input = useRef<HTMLInputElement>(null);

  async function load(f: File) {
    if (!f.name.toLowerCase().endsWith(".flp")) return toast("Drop an FL Studio .flp project", "err");
    setLoading(true);
    try {
      const form = new FormData();
      form.append("file", f, f.name);
      const res = await fetch(`${translatorUrl()}/api/translate`, { method: "POST", body: form });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(body.detail ?? `translator returned ${res.status}`);
      setData(body);
      setOrigin("translator");
      setOpen(null);
    } catch (e) {
      const msg = (e as Error).message;
      toast(msg.includes("fetch") ? `Translator not reachable at ${translatorUrl()}. Start it or load the bundled demo.` : msg, "err");
    } finally {
      setLoading(false);
    }
  }

  async function demo() {
    const res = await fetch("/demo-recipe.json");
    setData(await res.json());
    setOrigin("bundled");
    setOpen(null);
  }

  useImperativeHandle(ref, () => ({ load: (f) => void load(f), pick: () => input.current?.click(), demo: () => void demo() }));

  const total = data ? Object.values(data.summary.confidence).reduce((a, b) => a + b, 0) : 0;

  return (
    <div
      className="flex min-h-0 flex-1 flex-col"
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        e.stopPropagation();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) void load(f);
      }}
    >
      <input ref={input} type="file" accept=".flp" className="hidden" onChange={(e) => (e.target.files?.[0] ? void load(e.target.files[0]) : null, (e.target.value = ""))} />
      {!data ? (
        <div className={`m-5 flex flex-1 flex-col items-center justify-center gap-5 rounded-[4px] border border-dashed p-8 text-center transition-colors ${over ? "border-cyan/60 bg-cyan/5" : "border-white/12"}`}>
          <div className="chroma font-mono text-[28px] font-light tracking-[0.2em]">.FLP</div>
          <p className="max-w-[300px] text-[13px] leading-relaxed text-mute">
            Drop an FL Studio project to read its mixer: every insert, every plugin, and how faithfully each maps to open source.
          </p>
          <div className="flex gap-2">
            <Button tone="solid" onClick={() => input.current?.click()} disabled={loading}>
              {loading ? "Reading" : "Choose file"}
            </Button>
            <Button onClick={() => void demo()}>Bundled demo</Button>
          </div>
          <p className="font-mono text-[10px] tracking-[0.1em] text-faint">Translator API {endpoint || "resolving"}</p>
        </div>
      ) : (
        <div className="scroll-thin flex min-h-0 flex-1 flex-col overflow-y-auto">
          <div className="border-b border-line px-5 py-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="text-[20px] font-light tracking-tight">{data.summary.title ?? data.recipe.source.filename ?? "Untitled"}</div>
                <div className="mt-1 font-mono text-[10.5px] uppercase tracking-[0.14em] text-mute">
                  {data.summary.tempo ? `${data.summary.tempo} BPM · ` : ""}
                  {data.summary.channels} ch · {data.summary.inserts_used} inserts · {data.summary.plugin_slots} plugins · {data.summary.notes} notes
                </div>
              </div>
              <div className="flex shrink-0 flex-col items-end gap-1.5">
                <span className={`font-mono text-[9.5px] uppercase tracking-[0.14em] ${origin === "bundled" ? "text-amber" : "text-cyan"}`}>
                  {origin === "bundled" ? "Bundled demo output" : "Live translator"}
                </span>
                <button onClick={() => input.current?.click()} className="font-mono text-[10px] uppercase tracking-[0.14em] text-mute hover:text-ink">
                  Open another
                </button>
              </div>
            </div>
            <div className="mt-4 flex h-1.5 overflow-hidden rounded-full bg-white/5" aria-label="Mapping confidence distribution">
              {ORDER.filter((k) => data.summary.confidence[k]).map((k) => (
                <motion.div key={k} initial={{ width: 0 }} animate={{ width: `${(data.summary.confidence[k] / total) * 100}%` }} style={{ background: CONFIDENCE[k].color }} title={`${CONFIDENCE[k].label}: ${data.summary.confidence[k]}`} />
              ))}
            </div>
            <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1">
              {ORDER.filter((k) => data.summary.confidence[k]).map((k) => (
                <span key={k} className="flex items-center gap-1.5 font-mono text-[10px] text-mute">
                  <span className="h-1.5 w-1.5 rounded-full" style={{ background: CONFIDENCE[k].color }} />
                  {CONFIDENCE[k].label} {data.summary.confidence[k]}
                </span>
              ))}
            </div>
          </div>

          <ol className="divide-y divide-line">
            {data.recipe.mixer.map((ins) => (
              <li key={ins.index} className="px-5 py-3.5">
                <div className="flex items-baseline justify-between gap-3">
                  <div className="flex items-baseline gap-3">
                    <span className="font-mono text-[10px] text-faint">{ins.index === 0 ? "MST" : `I${String(ins.index).padStart(2, "0")}`}</span>
                    <span className="text-[14px]">{ins.name}</span>
                    {ins.routes_to?.length ? <span className="font-mono text-[10px] text-faint">→ {ins.routes_to.join(", ")}</span> : null}
                  </div>
                  <span className="font-mono text-[10.5px] text-mute">
                    {fmt(ins.gain_db)}
                    {ins.pan && Number(ins.pan.value) !== 0 ? ` · pan ${fmt(ins.pan)}` : ""}
                  </span>
                </div>
                {ins.slots.length ? (
                  <ul className="mt-2.5 space-y-1">
                    {ins.slots.map((s) => {
                      const key = `${ins.index}:${s.index}`;
                      const isOpen = open === key;
                      const top = s.mapping.targets[0];
                      return (
                        <li key={key}>
                          <button
                            onClick={() => setOpen(isOpen ? null : key)}
                            aria-expanded={isOpen}
                            className={`flex w-full items-center gap-3 rounded-[3px] border px-2.5 py-2 text-left transition-colors ${isOpen ? "border-white/20 bg-white/[0.04]" : "border-transparent hover:border-white/10 hover:bg-white/[0.02]"}`}
                          >
                            <span className="w-4 font-mono text-[10px] text-faint">{s.index + 1}</span>
                            <span className="min-w-0 flex-1">
                              <span className="block truncate text-[12.5px] text-ink">{s.plugin.name ?? s.plugin.internal_name ?? "Unknown plugin"}</span>
                              <span className="block truncate font-mono text-[10px] text-faint">
                                {s.mapping.family ?? "unknown"}
                                {top ? ` → ${top.plugin}` : ""}
                              </span>
                            </span>
                            <Confidence value={s.mapping.confidence} />
                          </button>
                          <AnimatePresence initial={false}>
                            {isOpen ? (
                              <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden">
                                <div className="ml-7 space-y-3 border-l border-white/10 py-3 pl-4 text-[12px]">
                                  {s.mapping.chain.length ? (
                                    <div>
                                      <div className="label mb-1.5">Neutral chain</div>
                                      {s.mapping.chain.map((c, i) => (
                                        <div key={i} className="mb-1">
                                          <span className="text-ink">{c.label ?? c.type}</span>
                                          {c.params ? (
                                            <span className="ml-2 font-mono text-[10.5px] text-mute">
                                              {Object.entries(c.params)
                                                .map(([k, v]) => `${k} ${fmt(v)}`)
                                                .join(" · ")}
                                            </span>
                                          ) : null}
                                        </div>
                                      ))}
                                    </div>
                                  ) : null}
                                  {s.mapping.targets.length ? (
                                    <div>
                                      <div className="label mb-1.5">Targets</div>
                                      <div className="flex flex-wrap gap-1.5">
                                        {s.mapping.targets.map((t, i) => (
                                          <span key={i} className="rounded-[3px] border border-white/10 px-1.5 py-0.5 font-mono text-[10px] text-ink/80" title={t.uri}>
                                            {t.engine}: {t.plugin}
                                          </span>
                                        ))}
                                      </div>
                                    </div>
                                  ) : null}
                                  {s.mapping.caveats.length ? (
                                    <div>
                                      <div className="label mb-1.5">Caveats</div>
                                      <ul className="space-y-1 text-[11.5px] leading-snug text-amber/85">
                                        {s.mapping.caveats.map((c, i) => (
                                          <li key={i}>{c}</li>
                                        ))}
                                      </ul>
                                    </div>
                                  ) : null}
                                  <div className="font-mono text-[10px] text-faint">
                                    params {s.plugin.decoded ? "decoded" : "opaque"} · mix {s.mix ?? "n/a"} · {s.enabled === false ? "bypassed" : "on"}
                                  </div>
                                </div>
                              </motion.div>
                            ) : null}
                          </AnimatePresence>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <p className="mt-1.5 font-mono text-[10px] text-faint">No plugins</p>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
});

export default RecipeViewer;
