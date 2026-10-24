# nodaw-agents

The NoDAW crew: nine production roles, the Do Your Thing orchestrator, a render job queue and the
control bus (REST, WebSocket JSON-RPC 2.0, and an MCP stdio server).

## Roles

| Role | Owns stage | Engine capabilities |
|---|---|---|
| Producer / Director | brief | analyze |
| Composer / Generator | generation | generate |
| Arranger | arrangement | arrange |
| Sound Designer | stems and character processing | split, plugin_insert |
| Mix Engineer | mix | mix, render, apply_recipe |
| Mastering Engineer | masters | master, analyze, render |
| Reference Analyst | reference or hum analysis | analyze |
| QA Critic | review | analyze |
| Librarian / Batch Processor | cataloging after approval | render |

System prompts, tool schemas (OpenAI function calling format) and decision schemas live in
`src/nodaw_agents/roles.py`. `GET /api/roles` returns them.

## Do Your Thing

```
idle -> [analyzing_reference] -> briefing -> generating -> arranging -> designing -> mixing
     -> mastering -> reviewing -> awaiting_approval -> cataloging -> approved
                                   |-> rejected        any live state -> failed | cancelled
```

- Each stage is a step with a project snapshot before and after. While awaiting approval: undo any step
  (it and every later step are marked undone and the project is restored), redo, resume production from
  the first undone step, approve or reject.
- Every LLM decision is validated against the role's decision schema and clamped to safe ranges.
  An unusable reply falls back to rule based defaults and the step is flagged `fallback`.
- Renders run through the job queue: bounded parallelism (`NODAW_RENDER_CONCURRENCY`), progress events,
  and a content keyed cache, so undo then resume re-renders instantly when nothing changed.
- Mastering renders the main master and, when its target is not -14 LUFS, a streaming version in parallel.

## Running

```bash
nodaw-agents serve                 # http://127.0.0.1:8720, dry run by default
nodaw-agents run "dark trap 140 bpm" --approve   # one shot in the terminal
nodaw-agents mcp                   # MCP stdio server, proxies to the running server
```

| Variable | Default | Meaning |
|---|---|---|
| `NODAW_DRY_RUN` | `1` | Mock engine, no DAW touched |
| `NODAW_LLM` | `mock` in dry run, else `ollama` | LLM backend |
| `NODAW_LLM_MODEL` | `qwen2.5:14b-instruct` | Any model pulled into Ollama |
| `NODAW_LLM_URL` | `http://127.0.0.1:11434/v1` | OpenAI compatible endpoint |
| `NODAW_ENGINES` | `{"muser": {}}` | JSON map of engine id to options when not in dry run |
| `NODAW_WORKDIR` | `~/.nodaw/runs` | Where every render lands |
| `NODAW_MOCK_LATENCY`, `NODAW_THINK_DELAY` | `1.6`, `0.6` | Dry run pacing, so the HUD has something to show |

## What is real and what is not

- The state machine, job queue, caching, undo, event stream, REST, WebSocket and MCP layers are complete
  and tested.
- Dry run audio is a synthesized loop and loudness is an RMS estimate, not BS.1770 and not true peak.
  QA marks true peak as unchecked for that reason.
- Real engine runs depend on the adapters in `packages/engines`, none of which were exercised against a
  running engine. The first real path to try is the-muser (generate, split, mix) plus AI DAW for mastering.
