"use client";

import { AnimatePresence, MotionConfig, motion, useReducedMotion } from "framer-motion";
import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { signal } from "@/lib/signal";
import { StoreProvider, useStore } from "@/lib/store";
import { STATE_LABEL, TERMINAL, isLive } from "@/lib/types";
import AgentHud from "./AgentHud";
import Approval from "./Approval";
import DoYourThing, { type DoYourThingHandle } from "./DoYourThing";
import Palette, { type Command } from "./Palette";
import RecipeViewer, { type RecipeHandle } from "./RecipeViewer";
import Scramble from "./Scramble";
import Ticker from "./Ticker";
import TopBar, { StageRail } from "./TopBar";
import { Kbd, SimTag } from "./ui";

const Terrain = dynamic(() => import("./Terrain"), { ssr: false });

type Tab = "create" | "recipe" | "review";
const TABS: { id: Tab; label: string; key: string }[] = [
  { id: "create", label: "Do your thing", key: "1" },
  { id: "recipe", label: "Recipe", key: "2" },
  { id: "review", label: "Review", key: "3" },
];

const AUDIO = /\.(wav|mp3|flac|ogg|m4a|aiff?|webm)$/i;
const typing = (t: EventTarget | null) => t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName));

function useSignalSource() {
  return useSyncExternalStore(
    (fn) => signal.subscribe(fn),
    () => `${signal.source}|${signal.label}`,
    () => "agents|agent activity",
  ).split("|") as [string, string];
}

function Shell() {
  const store = useStore();
  const { state, run, act, toast, reconnect } = store;
  const systemReduced = useReducedMotion() ?? false;
  const [reducedOverride, setReducedOverride] = useState<boolean | null>(null);
  const reduced = reducedOverride ?? systemReduced;
  const [tab, setTab] = useState<Tab>("create");
  const [palette, setPalette] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [source, sourceLabel] = useSignalSource();
  const idea = useRef<DoYourThingHandle>(null);
  const recipe = useRef<RecipeHandle>(null);
  const lastState = useRef<string | null>(null);

  // Follow the run: show the log once it starts, and land on review when the crew waits for a decision.
  useEffect(() => {
    if (!run) return;
    const key = `${run.id}:${run.state}`;
    if (lastState.current === key) return;
    const fresh = !lastState.current?.startsWith(run.id);
    lastState.current = key;
    if ((fresh && !TERMINAL.includes(run.state)) || run.state === "awaiting_approval") setTab("review");
  }, [run]);

  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get("tab");
    if (p === "recipe" || p === "review" || p === "create") setTab(p);
  }, []);

  const toggleMic = useCallback(async () => {
    if (signal.source === "mic") return signal.stopMic();
    try {
      await signal.mic();
    } catch (e) {
      toast(`Microphone unavailable: ${(e as Error).message}`, "err");
    }
  }, [toast]);

  const openFile = useCallback(
    (f: File) => {
      if (f.name.toLowerCase().endsWith(".flp")) {
        setTab("recipe");
        recipe.current?.load(f);
      } else if (AUDIO.test(f.name) || f.type.startsWith("audio/")) {
        signal.play(f, f.name);
      } else toast("Drop audio to drive the terrain, or an .flp to read its mixer", "err");
    },
    [toast],
  );

  useEffect(() => {
    let depth = 0;
    const enter = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes("Files")) return;
      depth++;
      setDragging(true);
    };
    const leave = () => {
      depth = Math.max(0, depth - 1);
      if (!depth) setDragging(false);
    };
    const over = (e: DragEvent) => e.preventDefault();
    const drop = (e: DragEvent) => {
      e.preventDefault();
      depth = 0;
      setDragging(false);
      const f = e.dataTransfer?.files[0];
      if (f) openFile(f);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, [openFile]);

  const awaiting = run?.state === "awaiting_approval";
  const commands = useMemo<Command[]>(
    () => [
      { id: "new", group: "Create", label: "Do your thing", hint: "⌘↵", run: () => (setTab("create"), setTimeout(() => idea.current?.submit(), 0)) },
      { id: "idea", group: "Create", label: "Write an idea", hint: "/", run: () => (setTab("create"), setTimeout(() => idea.current?.focus(), 0)) },
      { id: "hum", group: "Create", label: "Record a hum", hint: "H", run: () => (setTab("create"), setTimeout(() => idea.current?.toggleHum(), 0)) },
      { id: "ref", group: "Create", label: "Upload a reference", hint: "F", run: () => (setTab("create"), setTimeout(() => idea.current?.pickReference(), 0)) },
      { id: "flp", group: "Recipe", label: "Open an .flp project", hint: "O", run: () => (setTab("recipe"), setTimeout(() => recipe.current?.pick(), 0)) },
      { id: "demo", group: "Recipe", label: "Load the bundled demo recipe", run: () => (setTab("recipe"), setTimeout(() => recipe.current?.demo(), 0)) },
      { id: "undo", group: "Review", label: "Undo last step", hint: "U", disabled: !awaiting, run: () => void act("undo") },
      { id: "redo", group: "Review", label: "Redo", hint: "⇧U", disabled: !awaiting, run: () => void act("redo") },
      { id: "resume", group: "Review", label: "Resume from the first undone step", hint: "R", disabled: !awaiting, run: () => void act("resume") },
      { id: "approve", group: "Review", label: "Approve and catalog", hint: "A", disabled: !awaiting, run: () => void act("approve") },
      { id: "reject", group: "Review", label: "Reject", hint: "X", disabled: !awaiting, run: () => void act("reject") },
      { id: "cancel", group: "Run", label: "Cancel the running job", disabled: !run || !isLive(run.state), run: () => void act("cancel") },
      { id: "mic", group: "Terrain", label: source === "mic" ? "Stop the microphone" : "Drive the terrain with the microphone", hint: "M", run: () => void toggleMic() },
      { id: "motion", group: "View", label: reduced ? "Enable motion" : "Reduce motion", run: () => setReducedOverride(!reduced) },
      ...TABS.map((t) => ({ id: `tab-${t.id}`, group: "View", label: `Go to ${t.label}`, hint: t.key, run: () => setTab(t.id) })),
      { id: "reconnect", group: "Server", label: "Reconnect to the agents server", run: () => reconnect() },
      { id: "sim", group: "Server", label: "Switch to simulated mode", run: () => reconnect(true) },
    ],
    [awaiting, run, act, source, toggleMic, reduced, reconnect],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === "k") {
        e.preventDefault();
        return setPalette((v) => !v);
      }
      if (palette) return;
      if (mod && e.key === "Enter") {
        e.preventDefault();
        setTab("create");
        return setTimeout(() => idea.current?.submit(), 0);
      }
      if (mod || e.altKey || typing(e.target)) return;
      const k = e.key.toLowerCase();
      const tabKey = TABS.find((t) => t.key === e.key);
      if (tabKey) return setTab(tabKey.id);
      const map: Record<string, () => void> = {
        "/": () => (setTab("create"), setTimeout(() => idea.current?.focus(), 0)),
        h: () => (setTab("create"), setTimeout(() => idea.current?.toggleHum(), 0)),
        f: () => (setTab("create"), setTimeout(() => idea.current?.pickReference(), 0)),
        o: () => (setTab("recipe"), setTimeout(() => recipe.current?.pick(), 0)),
        m: () => void toggleMic(),
      };
      if (awaiting) {
        map.u = () => void act(e.shiftKey ? "redo" : "undo");
        map.r = () => void act("resume");
        map.a = () => void act("approve");
        map.x = () => void act("reject");
      }
      const fn = map[k];
      if (fn) {
        e.preventDefault();
        fn();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [palette, awaiting, act, toggleMic]);

  const heroText = run ? STATE_LABEL[run.state] : "Do your thing";
  const panelWidth = tab === "recipe" ? "lg:w-[600px]" : tab === "review" ? "lg:w-[520px]" : "lg:w-[440px]";

  return (
    <MotionConfig reducedMotion={reduced ? "always" : "never"}>
      <Terrain reduced={reduced} />
      <div className="vignette pointer-events-none fixed inset-0 -z-0" />
      <div className="noise pointer-events-none fixed inset-0 -z-0" />

      <div className="relative z-10 flex min-h-dvh flex-col lg:h-dvh">
        <TopBar onPalette={() => setPalette(true)} />
        {state.mode === "simulated" ? (
          <div className="relative z-20 flex items-center justify-center gap-3 border-b border-amber/20 bg-amber/[0.07] px-4 py-1.5 font-mono text-[10.5px] tracking-[0.06em] text-amber">
            <SimTag />
            <span className="truncate">Simulated crew: the agents server is not connected ({state.modeReason}). No audio is rendered.</span>
            <button onClick={() => reconnect()} className="underline decoration-amber/40 underline-offset-2 hover:text-ink">
              Retry
            </button>
          </div>
        ) : null}

        <main className="flex min-h-0 flex-1 flex-col gap-4 p-4 lg:flex-row lg:p-5">
          <div className="order-3 lg:order-1 lg:w-[320px] lg:shrink-0">
            <AgentHud />
          </div>

          <div className="@container order-1 flex min-h-[46vh] min-w-0 flex-1 flex-col justify-end gap-5 lg:order-2 lg:min-h-0">
            <div className="md:hidden">
              <StageRail />
            </div>
            <div>
              <div className="label mb-3 flex items-center gap-3">
                <span className="h-px w-8 bg-magenta" />
                {run ? `Run ${run.id.slice(0, 6)}` : "NoDAW Labs · local and private"}
              </div>
              <h1 className="chroma text-[clamp(40px,min(14cqw,7.4vw),124px)] break-words font-extralight uppercase leading-[0.88] tracking-[-0.03em]">
                <Scramble text={heroText} reduced={reduced} />
              </h1>
              <p className="mt-4 max-w-[560px] text-[15px] leading-relaxed text-ink/70">
                {run?.idea.text ? <>&ldquo;{run.idea.text}&rdquo;</> : run ? "From a hum or a reference." : "Nine agents turn a sentence, a hum or a reference into a mastered track, then wait for your approval. Nothing leaves this machine."}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <div className="flex items-center gap-2 rounded-full border border-white/10 bg-black/30 px-3 py-1.5 backdrop-blur">
                <span className={`h-1.5 w-1.5 rounded-full ${source === "agents" ? "bg-violet" : source === "mic" ? "bg-magenta" : "bg-cyan"}`} />
                <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-mute">Terrain</span>
                <span className="max-w-[220px] truncate font-mono text-[10.5px] text-ink">{sourceLabel}</span>
              </div>
              <button onClick={() => void toggleMic()} className={`flex items-center gap-2 rounded-full border px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] transition-colors ${source === "mic" ? "border-magenta/60 text-magenta" : "border-white/10 text-mute hover:text-ink"}`}>
                Mic <Kbd>M</Kbd>
              </button>
              {source === "file" ? (
                <button onClick={() => signal.pause()} className="rounded-full border border-white/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-[0.14em] text-mute hover:text-ink">
                  Stop audio
                </button>
              ) : (
                <span className="hidden font-mono text-[10px] tracking-[0.08em] text-faint sm:inline">Drop audio anywhere to drive the terrain</span>
              )}
            </div>
            <div className="glass hidden h-[112px] px-4 py-2.5 lg:block">
              <Ticker />
            </div>
          </div>

          <motion.div layout transition={{ type: "spring", stiffness: 260, damping: 32 }} className={`order-2 flex min-h-[560px] flex-col lg:order-3 lg:min-h-0 lg:shrink-0 ${panelWidth}`}>
            <section className="glass corner flex min-h-0 flex-1 flex-col">
              <nav className="flex border-b border-line" role="tablist" aria-label="Workspace">
                {TABS.map((t) => (
                  <button
                    key={t.id}
                    role="tab"
                    aria-selected={tab === t.id}
                    onClick={() => setTab(t.id)}
                    className={`relative flex flex-1 items-center justify-center gap-2 py-3 font-mono text-[10.5px] uppercase tracking-[0.16em] transition-colors ${tab === t.id ? "text-ink" : "text-faint hover:text-mute"}`}
                  >
                    {t.label}
                    <span className="hidden opacity-60 sm:inline">
                      <Kbd>{t.key}</Kbd>
                    </span>
                    {tab === t.id ? <motion.span layoutId="tab-line" className="absolute inset-x-3 -bottom-px h-px bg-gradient-to-r from-magenta to-cyan" /> : null}
                    {t.id === "review" && awaiting ? <span className="absolute right-3 top-2.5 h-1.5 w-1.5 rounded-full bg-magenta" /> : null}
                  </button>
                ))}
              </nav>
              <div className="flex min-h-0 flex-1 flex-col" role="tabpanel">
                <div className={tab === "create" ? "scroll-thin min-h-0 flex-1 overflow-y-auto" : "hidden"}>
                  <DoYourThing ref={idea} />
                </div>
                <div className={tab === "recipe" ? "flex min-h-0 flex-1 flex-col" : "hidden"}>
                  <RecipeViewer ref={recipe} />
                </div>
                <div className={tab === "review" ? "flex min-h-0 flex-1 flex-col" : "hidden"}>
                  <Approval />
                </div>
              </div>
            </section>
          </motion.div>
        </main>
      </div>

      <AnimatePresence>
        {dragging ? (
          <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="pointer-events-none fixed inset-3 z-40 flex items-center justify-center rounded-[6px] border border-dashed border-cyan/50 bg-void/50 backdrop-blur-sm">
            <div className="text-center">
              <div className="chroma text-[42px] font-extralight uppercase tracking-tight">Drop it</div>
              <div className="label mt-2">Audio drives the terrain · .flp opens the recipe</div>
            </div>
          </motion.div>
        ) : null}
      </AnimatePresence>

      <AnimatePresence>
        {state.toast ? <Toast key={state.toast.id} text={state.toast.text} tone={state.toast.tone} /> : null}
      </AnimatePresence>

      <Palette open={palette} onClose={() => setPalette(false)} commands={commands} />
    </MotionConfig>
  );
}

function Toast({ text, tone }: { text: string; tone: "ok" | "err" }) {
  const [show, setShow] = useState(true);
  useEffect(() => {
    const id = setTimeout(() => setShow(false), 4200);
    return () => clearTimeout(id);
  }, []);
  if (!show) return null;
  return (
    <div className="pointer-events-none fixed inset-x-0 bottom-5 z-50 flex justify-center px-4">
      <motion.div
        role="status"
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: 12 }}
        className={`glass pointer-events-auto max-w-[90vw] px-4 py-2.5 font-mono text-[11.5px] ${tone === "err" ? "text-blood" : "text-cyan"}`}
      >
        {text}
      </motion.div>
    </div>
  );
}

export default function Studio() {
  return (
    <StoreProvider>
      <Shell />
    </StoreProvider>
  );
}
