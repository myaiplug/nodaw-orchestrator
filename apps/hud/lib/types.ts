// Wire types shared with packages/agents (orchestrator.py, jobs.py, events.py).

export type RunState =
  | "idle"
  | "analyzing_reference"
  | "briefing"
  | "generating"
  | "arranging"
  | "designing"
  | "mixing"
  | "mastering"
  | "reviewing"
  | "awaiting_approval"
  | "cataloging"
  | "approved"
  | "rejected"
  | "failed"
  | "cancelled";

export type RoleId =
  | "producer"
  | "composer"
  | "arranger"
  | "sound_designer"
  | "mix_engineer"
  | "mastering"
  | "reference"
  | "qa"
  | "librarian";

export interface Asset {
  label?: string;
  path?: string;
  kind?: string;
  engine?: string;
  meta?: Record<string, unknown>;
  [k: string]: unknown;
}

export interface Step {
  id: string;
  index: number;
  stage: string;
  role: RoleId;
  summary: string;
  decision: Record<string, unknown>;
  assets: Asset[];
  started: number;
  finished: number | null;
  undone: boolean;
  fallback: boolean;
  changes: string[];
}

export interface Idea {
  text: string | null;
  hum_path: string | null;
  reference_path: string | null;
  duration_s: number | null;
}

export interface Run {
  id: string;
  idea: Idea;
  state: RunState;
  project: Record<string, any>;
  steps: Step[];
  error: string | null;
  workdir: string;
  created: number;
  updated: number;
}

export interface Job {
  id: string;
  kind: string;
  run_id: string | null;
  role: RoleId | null;
  status: "queued" | "running" | "done" | "error" | "cached";
  progress: number;
  message: string;
  error: string | null;
}

export interface AgentEvent {
  type: string;
  run_id: string | null;
  ts: number;
  data: Record<string, any>;
}

export type AgentStatus = "idle" | "thinking" | "working" | "done" | "error";

export interface AgentView {
  status: AgentStatus;
  message: string;
  progress: number | null;
  updated: number;
}

export const ROLE_ORDER: { id: RoleId; code: string; title: string }[] = [
  { id: "producer", code: "PRD", title: "Producer / Director" },
  { id: "reference", code: "REF", title: "Reference Analyst" },
  { id: "composer", code: "CMP", title: "Composer / Generator" },
  { id: "arranger", code: "ARR", title: "Arranger" },
  { id: "sound_designer", code: "SND", title: "Sound Designer" },
  { id: "mix_engineer", code: "MIX", title: "Mix Engineer" },
  { id: "mastering", code: "MST", title: "Mastering Engineer" },
  { id: "qa", code: "QA", title: "QA Critic" },
  { id: "librarian", code: "LIB", title: "Librarian / Batch" },
];

export const STAGE_RAIL: { state: RunState; label: string }[] = [
  { state: "briefing", label: "Brief" },
  { state: "generating", label: "Generate" },
  { state: "arranging", label: "Arrange" },
  { state: "designing", label: "Process" },
  { state: "mixing", label: "Mix" },
  { state: "mastering", label: "Master" },
  { state: "reviewing", label: "Review" },
  { state: "awaiting_approval", label: "Approve" },
];

export const STATE_LABEL: Record<RunState, string> = {
  idle: "Standby",
  analyzing_reference: "Listening",
  briefing: "Briefing",
  generating: "Generating",
  arranging: "Arranging",
  designing: "Processing",
  mixing: "Mixing",
  mastering: "Mastering",
  reviewing: "Reviewing",
  awaiting_approval: "Your call",
  cataloging: "Cataloging",
  approved: "Approved",
  rejected: "Rejected",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const TERMINAL: RunState[] = ["approved", "rejected", "failed", "cancelled"];
export const isLive = (s: RunState) => s !== "idle" && s !== "awaiting_approval" && !TERMINAL.includes(s);
