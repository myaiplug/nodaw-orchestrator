# Next steps

Ordered by value. Each item names what "done" means.

## 1. Run every adapter against a real engine

- **SoundCraft:** start the engine, run `health`, `apply` a translator batch on `fixtures/demo.flp`, then
  `file.bounce_mix`. Done when the bounce exists and every command round trips `edit.undo`.
- **Ardour 8:** enable OSC on 3819, paste `out/ardour/session.lua` into Window > Scripting, confirm tracks and
  plugins appear, then bounce with `ardour8-export`. Fix Lua binding names that differ from the reference.
- **AI DAW:** point `AIDAW_MCP_URL` at a running app, check tool names and response shapes against v1.5.2 or
  newer, then capture real payloads as test fixtures.
- **LMMS** and **the-muser:** one render each, record the output shapes, replace pass through with typed
  models.
- Flip each row in `packages/engines/README.md` from "Ran here: No" to the version it was tested on.

## 2. Mix mapping per engine

- Map `name_only` plugins to real parameters once their `.fst` layouts are studied. Start with Fruity Limiter
  and Parametric EQ 2 using `nodaw-translate fst` raw dumps from presets saved at known settings.
- Write automation clips back into Ardour (Lua automation lists) and SoundCraft.
- Run `nodaw-translate lv2-check` on a Linux box with the LV2 targets installed and fix any URI that differs.
- Calibrate fader and pan curves against FL by rendering test tones and nulling.

## 3. Loudness and analysis

- Replace mock loudness with a real ITU-R BS.1770-4 meter (integrated LUFS, true peak, LRA) via `pyloudnorm`
  or `ffmpeg ebur128`, and make the Mastering and QA roles gate on it.
- Add spectral balance and stereo correlation checks to the QA Critic, using the reference track when given.

## 4. Agents with a real model

- Exercise Ollama mode end to end (`NODAW_DRY_RUN=0 NODAW_LLM=ollama`) with a small local model and tune the
  decision schemas until every role returns valid JSON on the first try.
- Persist runs to disk so undo history survives restarts.

## 5. HUD

- Audio preview per step (stream renders from the workdir), A/B against the previous step.
- Waveform and loudness strip on the approval panel.
- Engine health panel with one click reconnect.

## 6. Packaging

- One command installers: a Windows `.ps1` bootstrap and a Homebrew style script.
- CI: pytest, typecheck and `next build` on push. Screenshot diff on the HUD.
