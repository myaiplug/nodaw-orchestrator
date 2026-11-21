# Architecture

NoDAW Orchestrator is a local first production line: an FL Studio project or a plain idea goes in, a crew of
agents drives open source engines through one adapter contract, and the HUD shows every step with undo,
redo and an approval gate. Nothing leaves the machine unless you configure a remote host yourself.

```mermaid
flowchart LR
  subgraph Inputs
    FLP[".flp project"]
    FST[".fst preset"]
    IDEA["Idea, hum or reference"]
  end

  subgraph Translator["packages/translator  (GPL-3.0, :8710)"]
    PYFLP["PyFLP 2.2.1 event parser"]
    RECIPE["Neutral recipe<br/>channels, patterns, notes,<br/>playlist, automation, mixer"]
    MAP["Mapping table<br/>plugin_map.yaml<br/>exact / approximate / procedural /<br/>name_only / unmapped"]
    EXP["Exporters<br/>Ardour Lua + OSC<br/>SoundCraft batch<br/>DSP chain"]
    PYFLP --> RECIPE --> MAP --> EXP
  end

  subgraph Agents["packages/agents  (MIT, :8720)"]
    ORCH["Do Your Thing orchestrator<br/>state machine, undo, redo"]
    ROLES["9 roles<br/>PRD REF CMP ARR SND MIX MST QA LIB"]
    LLM["LLM: MockLLM or local Ollama"]
    JOBS["Job queue<br/>bounded parallel renders<br/>content keyed cache"]
    ORCH --> ROLES --> LLM
    ROLES --> JOBS
  end

  subgraph Bus["Control bus"]
    WS["WebSocket JSON-RPC 2.0<br/>ws://127.0.0.1:8720/ws"]
    REST["REST /api/*"]
    MCP["MCP stdio server<br/>nodaw-agents mcp"]
  end

  subgraph Engines["packages/engines  (MIT): EngineAdapter"]
    SC["SoundCraft<br/>TCP NDJSON :7979"]
    AIDAW["AI DAW<br/>MCP"]
    ARD["Ardour 8<br/>OSC UDP :3819, Lua, ardour8-export"]
    LMMS["LMMS<br/>render CLI"]
    MUSER["the-muser<br/>HTTP :8765"]
    MOCK["MockEngine<br/>dry run"]
  end

  HUD["apps/hud  (MIT, :3000)<br/>Next 15, r3f terrain,<br/>agent HUD, recipe viewer"]

  FLP --> PYFLP
  FST --> PYFLP
  IDEA --> HUD
  HUD <--> WS
  HUD -- "upload .flp" --> REST
  REST -.-> Translator
  EXT["Claude Desktop, Cursor,<br/>AI DAW agent"] <--> MCP
  MCP --> REST
  WS <--> ORCH
  EXP -- "exports" --> JOBS
  JOBS --> SC & AIDAW & ARD & LMMS & MUSER & MOCK
```

## Components

### Parsers: `packages/translator`

- `parser.py` reads a PyFLP `Project` through a `safe()` wrapper, so one broken property becomes a warning in
  the recipe instead of a crash. `fst.py` does the same for presets and dumps raw bytes when the layout is
  unknown.
- `model.py` is the neutral recipe (pydantic). Its JSON Schema ships in `schema/recipe.schema.json`.
- `mapping.py` plus `data/plugin_map.yaml` map every FL plugin slot to target engines with a confidence level
  and named parameter transforms (`scale`, `ratio_db`, `pan`, `enum`, `bool`, `copy`). Procedures such as the
  Soundgoodizer recipe live in code and are labelled `procedural`.
- `exporters/` render the recipe for Ardour (Lua session script plus an OSC message list), SoundCraft
  (command batch, NDJSON, CLI args) and an engine neutral DSP chain.
- Interfaces: CLI `nodaw-translate`, HTTP API on 8710.

### Engines: `packages/engines`

Every engine sits behind `EngineAdapter` (`base.py`):

| Method | Purpose |
|---|---|
| `health()` | Never raises. Reports available, version, detail. |
| `execute(command, params)` | Raw engine command, for agents that know the engine. |
| `apply(exports)` | Consume translator exports for this engine's key. |
| `render(req)` / `generate(req)` / `split(source)` / `mix(settings)` | Long work, with a progress callback from 0.0 to 1.0. |
| `supports(capability)` | `generate, arrange, mix, plugin_insert, master, render, split, analyze, apply_recipe, transport` |

Agents ask for capabilities, not engines, so swapping SoundCraft for Ardour, or a real engine for the mock,
changes no agent code. `registry.build_engines()` builds adapters from `NODAW_ENGINES` JSON.

### Agents: `packages/agents`

- Nine roles with system prompts, tool schemas (OpenAI function calling format) and decision schemas.
- The orchestrator runs **Do Your Thing**: brief, reference, generate, arrange, sound design, mix, master, QA,
  then stops at `awaiting_approval`. Approve hands off to the Librarian. Every step is a snapshot, so undo and
  redo walk the run history.
- Dry run (`NODAW_DRY_RUN=1`, the default) swaps every engine for `MockEngine` and the LLM for `MockLLM`. A
  fresh checkout can run the full flow with nothing else installed.

### Control bus

- **WebSocket JSON-RPC 2.0** at `/ws`. Methods: `hello, roles.list, engines.health, run.start, run.get,
  run.list, run.undo, run.redo, run.resume, run.approve, run.reject, run.cancel, jobs.list`. Server events: `run.state`, `run.step`,
  `agent.status`, `job.*`, `run.log`.
- **REST** under `/api/*` for health, engines, runs and uploads.
- **MCP stdio** (`nodaw-agents mcp`) speaks MCP 2025-06-18 and proxies to the running server, so an MCP
  client and the HUD see the same runs.

### Frontend: `apps/hud`

Next 15 and React 19. A react-three-fiber terrain driven by live run energy, the agent HUD (nine role
cards with state), the recipe viewer (drop an `.flp`, inspect mappings and confidence per slot), an approval
panel with undo and redo, and a command palette (⌘K). If the agents server is not reachable it falls back to a
built in simulator and keeps probing `/api/health` every 5 seconds to reconnect. `?sim=1` forces the
simulator.

## Local first: speed

- **Job queue** with a semaphore (`NODAW_RENDER_CONCURRENCY`, default 2) so renders run in parallel without
  starving the machine.
- **Content keyed cache**: identical work (same engine, operation and inputs, hashed) returns the cached asset
  instead of rendering again. Job events report `cached`.
- **Loopback transports**: TCP NDJSON, UDP OSC and local HTTP. No cloud round trips.
- **Streaming UI**: the HUD renders WebSocket events as they arrive, no polling during a run.
- The translator parses in process with no network and caches nothing it cannot hash.

## Local first: privacy

- All services bind to `127.0.0.1` by default (`NODAW_HOST`). CORS allows only the local HUD origin.
- Adapters talk to loopback or local processes only, unless a remote host is configured explicitly.
- The default LLM is either the mock or a local Ollama. No hosted model is called.
- Projects, renders and run history live under `NODAW_WORKDIR` (default `~/.nodaw/runs`).
- PyFLP test assets and user projects are gitignored.

## Licensing boundary

The translator imports PyFLP (GPL-3.0) and is GPL-3.0-or-later. Engines, agents and HUD are MIT and talk to
the translator only through its CLI or HTTP API, never by importing it.

## What was not verified

Stated plainly:

- **No real engine was run.** SoundCraft, AI DAW, Ardour, LMMS and the-muser adapters were written from
  their source code, manuals or API docs. Every one is "Ran here: No" in `packages/engines/README.md`. Tests
  cover the adapters with fakes and the MockEngine only.
- **The Ardour Lua script** has never been executed in Ardour.
- **LV2 URIs** in the mapping table follow published naming but were not checked against installed plugins.
- **Soundgoodizer** is a procedural, by ear recipe. Mode and amount are decoded exactly, nothing else is
  claimed. All `name_only` plugins load neutral defaults.
- **Ollama mode** is implemented but was not exercised. Dry run with MockLLM is what the tests and
  screenshots use.
- **Loudness numbers** reported by the mock are synthetic. A real BS.1770 meter is on the roadmap.
- The HUD was verified with `next build`, typecheck and headless Chrome screenshots against the live
  translator and dry run agents server.
