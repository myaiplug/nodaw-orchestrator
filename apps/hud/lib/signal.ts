// The terrain's input. One shared 128 bin spectrum, written either by Web Audio (a dropped file, a played
// render or the mic) or, when nothing is playing, by a synthetic field shaped by agent activity.

export const BINS = 128;

export type SourceKind = "agents" | "file" | "mic";

interface Activity {
  /** 0..1 overall energy, rises while agents work. */
  energy: number;
  /** Role index 0..8 to light up, or -1. */
  focus: number;
  /** Render progress 0..1 of the current job. */
  progress: number;
  /** A short burst on each step, decays in the field. */
  pulse: number;
}

class Signal {
  spectrum = new Float32Array(BINS);
  source: SourceKind = "agents";
  label = "agent activity";
  activity: Activity = { energy: 0.12, focus: -1, progress: 0, pulse: 0 };

  private ctx: AudioContext | null = null;
  private analyser: AnalyserNode | null = null;
  private freq: Uint8Array<ArrayBuffer> | null = null;
  private media: HTMLAudioElement | null = null;
  private mediaNode: MediaElementAudioSourceNode | null = null;
  private micStream: MediaStream | null = null;
  private micNode: MediaStreamAudioSourceNode | null = null;
  private listeners = new Set<() => void>();
  private t = 0;

  subscribe(fn: () => void) {
    this.listeners.add(fn);
    return () => {
      this.listeners.delete(fn);
    };
  }

  private changed() {
    this.listeners.forEach((fn) => fn());
  }

  private ensure() {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.analyser = this.ctx.createAnalyser();
      this.analyser.fftSize = 2048;
      this.analyser.smoothingTimeConstant = 0.78;
      this.freq = new Uint8Array(new ArrayBuffer(this.analyser.frequencyBinCount));
    }
    if (this.ctx.state === "suspended") void this.ctx.resume();
    return { ctx: this.ctx, analyser: this.analyser! };
  }

  /** Play a file or URL through the analyser. Returns the element so the UI can show transport. */
  play(src: File | string, label: string): HTMLAudioElement {
    const { ctx, analyser } = this.ensure();
    this.stopMic();
    if (!this.media) {
      this.media = new Audio();
      this.media.crossOrigin = "anonymous";
      this.mediaNode = ctx.createMediaElementSource(this.media);
      this.mediaNode.connect(analyser);
      analyser.connect(ctx.destination);
      this.media.addEventListener("ended", () => this.release("file"));
    }
    if (this.media.src.startsWith("blob:")) URL.revokeObjectURL(this.media.src);
    this.media.src = typeof src === "string" ? src : URL.createObjectURL(src);
    void this.media.play();
    this.source = "file";
    this.label = label;
    this.changed();
    return this.media;
  }

  pause() {
    this.media?.pause();
    this.release("file");
  }

  async mic(): Promise<MediaStream> {
    const { ctx, analyser } = this.ensure();
    this.media?.pause();
    if (!this.micStream) {
      this.micStream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false } });
      this.micNode = ctx.createMediaStreamSource(this.micStream);
      this.micNode.connect(analyser); // never to the destination, no feedback
    }
    this.source = "mic";
    this.label = "microphone";
    this.changed();
    return this.micStream;
  }

  stopMic() {
    this.micNode?.disconnect();
    this.micStream?.getTracks().forEach((t) => t.stop());
    this.micNode = null;
    this.micStream = null;
    this.release("mic");
  }

  private release(kind: SourceKind) {
    if (this.source !== kind) return;
    this.source = "agents";
    this.label = "agent activity";
    this.changed();
  }

  /** Advance one frame. Called by the terrain's render loop. */
  tick(dt: number) {
    this.t += dt;
    const s = this.spectrum;
    if (this.source !== "agents" && this.analyser && this.freq) {
      this.analyser.getByteFrequencyData(this.freq);
      const n = this.freq.length;
      // Log frequency mapping: 30 Hz to Nyquist over 128 bins.
      const nyq = this.ctx!.sampleRate / 2;
      for (let i = 0; i < BINS; i++) {
        const f0 = 30 * Math.pow(nyq / 30, i / BINS);
        const f1 = 30 * Math.pow(nyq / 30, (i + 1) / BINS);
        const a = Math.min(n - 1, Math.floor((f0 / nyq) * n));
        const b = Math.min(n, Math.max(a + 1, Math.ceil((f1 / nyq) * n)));
        let m = 0;
        for (let k = a; k < b; k++) m = Math.max(m, this.freq[k]);
        s[i] = m / 255;
      }
      return;
    }
    const { energy, focus, progress } = this.activity;
    this.activity.pulse *= Math.pow(0.08, dt);
    const pulse = this.activity.pulse;
    const t = this.t;
    for (let i = 0; i < BINS; i++) {
      const x = i / BINS;
      const tilt = 0.55 * Math.exp(-x * 2.6);
      const ripple = 0.5 + 0.5 * Math.sin(x * 23 + t * 1.3) * Math.sin(x * 7.1 - t * 0.7);
      const grain = 0.5 + 0.5 * Math.sin(i * 12.9898 + Math.floor(t * 9) * 78.233);
      // Ambient floor keeps the landscape legible at rest, activity lifts it from there.
      const e = 0.12 + energy * 0.8;
      let v = 0.05 + tilt * (0.3 + e) + ripple * 0.2 * (0.35 + e) + grain * 0.03 * e;
      if (focus >= 0) {
        const c = 0.08 + (focus / 8) * 0.8;
        const w = 0.035 + 0.02 * Math.sin(t * 2);
        v += (0.45 + 0.35 * Math.sin(t * 5.3)) * energy * Math.exp(-((x - c) ** 2) / (2 * w * w));
      }
      if (progress > 0 && progress < 1) v += 0.35 * Math.exp(-((x - progress) ** 2) / 0.0012);
      v += pulse * 0.6 * Math.exp(-x * 1.2);
      s[i] = Math.min(1, v);
    }
  }
}

export const signal = new Signal();
