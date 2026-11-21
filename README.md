# NoDAW Orchestrator

A local, private music production orchestrator by NoDAW Labs. It reads FL Studio projects, translates their mix
into open source engines, and runs a crew of nine agents from idea to approved master, all on your machine.

![HUD](screenshots/01-home-mesh.png)

| Package | What it does | Port | License |
|---|---|---|---|
| [`packages/translator`](packages/translator) | `.flp` and `.fst` to a neutral recipe, plugin mapping table, Ardour, SoundCraft and DSP chain exporters | 8710 | GPL-3.0-or-later |
| [`packages/engines`](packages/engines) | One `EngineAdapter` over SoundCraft, AI DAW, Ardour, LMMS, the-muser and a mock | n/a | MIT |
| [`packages/agents`](packages/agents) | Nine roles, the Do Your Thing orchestrator, job queue, WebSocket JSON-RPC and MCP | 8720 | MIT |
| [`apps/hud`](apps/hud) | Next.js HUD: live terrain, agent board, recipe viewer, approvals, undo and redo | 3000 | MIT |

Read [ARCHITECTURE.md](ARCHITECTURE.md) for the diagram and design, and [NEXT_STEPS.md](NEXT_STEPS.md) for the
roadmap. The agents server starts in **dry run** by default: a mock engine and a mock LLM, so a fresh checkout
runs end to end with nothing else installed.

## Requirements

- Python 3.11 or newer
- Node 20 or newer, with pnpm (`npm i -g pnpm`) or npm

## Quickstart: Mac and Linux

```bash
git clone https://github.com/myaiplug/nodaw-orchestrator.git
cd nodaw-orchestrator
./scripts/dev.sh            # first run creates .venv, installs packages, then starts all three services
```

Open http://localhost:3000. Ctrl+C stops everything. `./scripts/dev.sh --prod` serves a production build.

## Quickstart: Windows PowerShell

```powershell
git clone https://github.com/myaiplug/nodaw-orchestrator.git
cd nodaw-orchestrator
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1     # add -Prod for a production build
```

Open http://localhost:3000. Ctrl+C stops everything.

## Manual setup

```bash
python3 -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -e "packages/translator[api,dev]" -e "packages/engines[dev]" -e "packages/agents[dev]"
(cd apps/hud && pnpm install)

nodaw-translator-api                                       # :8710
NODAW_DRY_RUN=1 nodaw-agents serve                         # :8720   (PowerShell: $env:NODAW_DRY_RUN="1")
(cd apps/hud && pnpm dev)                                  # :3000
```

## Try it

- **Translate a project:** `nodaw-translate fixtures/demo.flp -o recipe.json --ardour out/ardour --soundcraft out/sc.json`
- **In the HUD:** press `2`, drop `fixtures/demo.flp`, click a plugin slot to see its mapping and confidence.
- **Do Your Thing:** press `1`, type an idea, `Ctrl+Enter`. Watch the crew, then approve, reject, or undo.
- **Terminal only:** `nodaw-agents run "dusty lofi beat, 84 bpm" --approve`
- **From an MCP client:** register `nodaw-agents mcp` as a stdio server while the agents server runs.

HUD keys: `⌘K` or `Ctrl+K` palette, `1` `2` `3` tabs, `U` undo, `Shift+U` redo, `R` run, `A` approve, `X`
reject. `?sim=1` forces the built in simulator.

## Tests

```bash
source .venv/bin/activate
bash scripts/fetch_fixtures.sh                 # optional: PyFLP's real FL 20.8 test project (GPL, gitignored)
(cd packages/translator && pytest -q)
(cd packages/engines && pytest -q)
(cd packages/agents && pytest -q)
(cd apps/hud && pnpm typecheck && pnpm build)
(cd apps/hud && node scripts/screenshots.mjs ../../screenshots)   # needs Chrome and the three services
```

## Configuration

| Variable | Default | Used by |
|---|---|---|
| `NODAW_HOST` | `127.0.0.1` | translator, agents |
| `NODAW_TRANSLATOR_PORT` / `NODAW_AGENTS_PORT` | `8710` / `8720` | translator / agents |
| `NODAW_DRY_RUN` | `1` | agents: mock engine and mock LLM |
| `NODAW_LLM` | mock in dry run, else `ollama` | agents |
| `NODAW_ENGINES` | `{"muser": {}}` | agents, real engines as JSON, for example `{"soundcraft": {}, "ardour": {}}` |
| `NODAW_RENDER_CONCURRENCY` | `2` | agents job queue |
| `NODAW_WORKDIR` | `~/.nodaw/runs` | agents |
| `NODAW_CORS` | `http://localhost:3000,http://127.0.0.1:3000` | translator, agents |
| `NEXT_PUBLIC_AGENTS_URL` / `NEXT_PUBLIC_TRANSLATOR_URL` | same host, ports 8720 / 8710 | HUD |

## Status

This is a working prototype. The translator, agents, job queue, control bus and HUD run and are tested. The
real engine adapters were written from source and docs and have **not** been run against live engines yet.
See "What was not verified" in [ARCHITECTURE.md](ARCHITECTURE.md).

## License

Translator: GPL-3.0-or-later, because it imports PyFLP (GPL-3.0). Everything else: MIT. The MIT packages talk
to the translator only over its CLI and HTTP API. FL Studio and its plugin names are trademarks of Image-Line.
This project is not affiliated with Image-Line.

## Web demo

The HUD deploys to Vercel as a standalone demo (simulator mode).

```bash
cd apps/hud
pnpm install
pnpm build
# vercel --prod   (or connect the GitHub repo)
```

`apps/hud/vercel.json` is included. When local Python services are running, the HUD reconnects automatically.

## Desktop (Windows EXE)

```bash
cd desktop
npm install
npm run build:win
```

Produces a styled NSIS installer matching the Chromatic Nihilism / cyber-HUD aesthetic. See `desktop/README.md` for assets and packaging notes.
