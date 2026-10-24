"use client";

import { AnimatePresence, motion } from "framer-motion";
import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { signal } from "@/lib/signal";
import { useStore } from "@/lib/store";
import { isLive } from "@/lib/types";
import { Button, Kbd, SimTag } from "./ui";

const PROMPTS = ["dark trap, haunted choir, 140 bpm", "warm lofi with dusty rhodes", "peak time techno, rolling bass", "afrobeats sunset, log drums"];
const MAX_HUM_S = 30;

export interface DoYourThingHandle {
  focus: () => void;
  toggleHum: () => void;
  pickReference: () => void;
  submit: () => void;
}

const DoYourThing = forwardRef<DoYourThingHandle>(function DoYourThing(_, ref) {
  const { state, run, start, toast } = useStore();
  const [text, setText] = useState("");
  const [duration, setDuration] = useState(48);
  const [hum, setHum] = useState<Blob | null>(null);
  const [reference, setReference] = useState<File | null>(null);
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLTextAreaElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const rec = useRef<MediaRecorder | null>(null);
  const running = run ? isLive(run.state) : false;

  useEffect(() => {
    if (!recording) return;
    const t0 = performance.now();
    const id = setInterval(() => {
      const s = (performance.now() - t0) / 1000;
      setElapsed(s);
      if (s >= MAX_HUM_S) rec.current?.stop();
    }, 100);
    return () => clearInterval(id);
  }, [recording]);

  async function toggleHum() {
    if (recording) return rec.current?.stop();
    try {
      const stream = await signal.mic();
      const mime = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((m) => MediaRecorder.isTypeSupported(m));
      const r = new MediaRecorder(stream, mime ? { mimeType: mime } : undefined);
      const chunks: Blob[] = [];
      r.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      r.onstop = () => {
        setHum(new Blob(chunks, { type: r.mimeType }));
        setRecording(false);
        signal.stopMic();
      };
      rec.current = r;
      r.start(250);
      setElapsed(0);
      setRecording(true);
    } catch (e) {
      toast(`Microphone unavailable: ${(e as Error).message}`, "err");
    }
  }

  async function submit() {
    if (busy || running) return;
    if (!text.trim() && !hum && !reference) {
      input.current?.focus();
      return toast("Give the crew an idea: words, a hum or a reference", "err");
    }
    setBusy(true);
    await start({ text, hum, reference, duration_s: duration });
    setBusy(false);
  }

  useImperativeHandle(ref, () => ({ focus: () => input.current?.focus(), toggleHum: () => void toggleHum(), pickReference: () => file.current?.click(), submit: () => void submit() }));

  return (
    <div className="flex flex-col gap-5 p-5">
      <div>
        <div className="mb-2 flex items-center justify-between">
          <label htmlFor="idea" className="label">
            The idea
          </label>
          {state.mode === "simulated" ? <SimTag /> : null}
        </div>
        <textarea
          id="idea"
          ref={input}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
              e.preventDefault();
              void submit();
            }
          }}
          rows={3}
          placeholder="Describe a vibe, a genre, a tempo. Or hum it."
          className="w-full resize-none rounded-[4px] border border-white/10 bg-black/40 px-3.5 py-3 text-[15px] leading-relaxed text-ink placeholder:text-faint focus:border-cyan/50 focus:outline-none"
        />
        <div className="mt-2 flex flex-wrap gap-1.5">
          {PROMPTS.map((p) => (
            <button key={p} onClick={() => setText(p)} className="rounded-full border border-white/10 px-2.5 py-1 text-[11px] text-mute transition-colors hover:border-white/25 hover:text-ink">
              {p}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <button
          onClick={() => void toggleHum()}
          aria-pressed={recording}
          className={`relative flex h-16 flex-col items-start justify-center gap-1 overflow-hidden rounded-[4px] border px-3 text-left transition-colors ${recording ? "border-magenta/60 bg-magenta/10" : hum ? "border-cyan/40" : "border-white/10 hover:border-white/25"}`}
        >
          <span className="label">{recording ? "Recording" : hum ? "Hum captured" : "Hum it"}</span>
          <span className="font-mono text-[13px] text-ink">{recording ? `${elapsed.toFixed(1)}s / ${MAX_HUM_S}s` : hum ? `${(hum.size / 1024).toFixed(0)} KB` : "Mic"}</span>
          {recording ? <motion.span className="absolute right-3 top-3 h-2 w-2 rounded-full bg-magenta" animate={{ opacity: [1, 0.2, 1] }} transition={{ duration: 1, repeat: Infinity }} /> : null}
          <span className="absolute bottom-2 right-2">
            <Kbd>H</Kbd>
          </span>
        </button>
        <button
          onClick={() => file.current?.click()}
          className={`relative flex h-16 flex-col items-start justify-center gap-1 rounded-[4px] border px-3 text-left transition-colors ${reference ? "border-cyan/40" : "border-white/10 hover:border-white/25"}`}
        >
          <span className="label">Reference</span>
          <span className="w-full truncate pr-6 font-mono text-[13px] text-ink">{reference ? reference.name : "Upload audio"}</span>
          <span className="absolute bottom-2 right-2">
            <Kbd>F</Kbd>
          </span>
        </button>
        <input
          ref={file}
          type="file"
          accept="audio/*,.wav,.mp3,.flac,.ogg,.m4a,.aiff"
          className="hidden"
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) setReference(f);
            e.target.value = "";
          }}
        />
      </div>

      <AnimatePresence>
        {hum || reference ? (
          <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} className="flex flex-wrap gap-2">
            {hum ? (
              <button onClick={() => setHum(null)} className="rounded-full border border-white/10 px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-mute hover:text-blood">
                Hum ×
              </button>
            ) : null}
            {reference ? (
              <button onClick={() => setReference(null)} className="rounded-full border border-white/10 px-2.5 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-mute hover:text-blood">
                Reference ×
              </button>
            ) : null}
          </motion.div>
        ) : null}
      </AnimatePresence>

      <div>
        <div className="mb-2 flex items-center justify-between">
          <label htmlFor="duration" className="label">
            Length
          </label>
          <span className="font-mono text-[11px] text-ink">{duration}s</span>
        </div>
        <input id="duration" type="range" min={8} max={240} step={4} value={duration} onChange={(e) => setDuration(Number(e.target.value))} className="w-full accent-[#ff2e88]" />
      </div>

      <button
        onClick={() => void submit()}
        disabled={busy || running}
        className="group relative h-14 overflow-hidden rounded-[4px] bg-ink text-void transition-transform active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-40"
      >
        <span className="absolute inset-0 translate-y-full bg-gradient-to-r from-magenta via-violet to-cyan transition-transform duration-500 group-hover:translate-y-0" />
        <span className="relative flex items-center justify-center gap-3 font-mono text-[12px] font-semibold uppercase tracking-[0.3em] group-hover:text-void">
          {running ? "Crew at work" : busy ? "Starting" : "Do your thing"}
          <span className="hidden items-center gap-1 opacity-60 sm:flex">
            <Kbd>⌘</Kbd>
            <Kbd>↵</Kbd>
          </span>
        </span>
      </button>
      <p className="text-[11.5px] leading-relaxed text-faint">
        Brief, generate, arrange, process, mix and master, then the crew stops and waits for you. Every step can be undone.
      </p>
    </div>
  );
});

export default DoYourThing;
