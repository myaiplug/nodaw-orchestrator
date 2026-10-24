# nodaw-translator

Reads FL Studio projects (`.flp`) and presets (`.fst`) with [PyFLP](https://github.com/demberto/PyFLP) 2.2.1
and emits a neutral, engine independent **recipe**: channels, patterns, notes, playlist, automation clips and
the full mixer (inserts, gain, pan, routing, plugin slots). Every plugin slot carries a mapping to open source
equivalents with an honest confidence level. Exporters turn the recipe into an Ardour session script, a
SoundCraft command batch, or an engine neutral DSP chain.

License: **GPL-3.0-or-later** (see the licensing note at the end).

## Install

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -e "packages/translator[api,dev]"
```

## CLI

```bash
nodaw-translate project.flp -o recipe.json             # recipe JSON, summary on stderr
nodaw-translate project.flp -o recipe.json \
  --ardour out/ardour --soundcraft out/sc.json --dsp out/chain.json
nodaw-translate fst preset.fst -o preset.json          # decode one preset, or dump raw bytes when opaque
nodaw-translate schema -o recipe.schema.json           # JSON Schema of the recipe model
nodaw-translate lv2-check recipe.json                  # which mapped LV2 URIs are installed (needs lv2ls)
nodaw-translate demo-flp fixtures/demo.flp             # write the synthetic demo project used by the HUD
```

`--mapping my_map.yaml` swaps in a custom mapping table.

## HTTP API (port 8710)

`nodaw-translator-api` starts FastAPI on `127.0.0.1:8710`. CORS origins come from `NODAW_CORS`
(default `http://localhost:3000,http://127.0.0.1:3000`). Upload limit 64 MB.

| Method | Path | Returns |
|---|---|---|
| GET | `/api/health` | `{ok, service, version}` |
| POST | `/api/translate` (multipart `file`, `.flp`) | `{recipe, summary, exports: {dsp_chain, soundcraft, ardour}}` |
| POST | `/api/fst` (multipart `file`, `.fst`) | decoded preset or raw dump |
| GET | `/api/mappings` | the active mapping table |
| GET | `/api/schema` | recipe JSON Schema |

## Confidence levels

| Level | Meaning |
|---|---|
| `exact` | Same math. Parameters translated by formula. |
| `approximate` | Same DSP family. Parameters are decoded from the file and translated heuristically. |
| `procedural` | Character recreated by a documented recipe. The original algorithm is not public. |
| `name_only` | Plugin identified by name. PyFLP cannot decode its parameters, so targets load neutral defaults. |
| `unmapped` | No sensible open source counterpart. |

## Mapping table

Source of truth: [`src/nodaw_translator/data/plugin_map.yaml`](src/nodaw_translator/data/plugin_map.yaml).
Read it as "what to load instead", never as "what FL does internally".

| FL plugin | Family | Confidence | Params decoded by PyFLP | Target engines |
|---|---|---|---|---|
| Soundgoodizer | multiband_compressor | procedural | yes (mode, amount) | lv2, soundcraft, airwindows |
| Fruity Limiter | limiter | name_only | no | lv2, soundcraft |
| Fruity Compressor | compressor | name_only | no | ardour_builtin, lv2, soundcraft |
| Fruity Multiband Compressor | multiband_compressor | name_only | no | lv2 |
| Maximus | multiband_compressor | name_only | no | lv2, soundcraft |
| Fruity Squeeze | saturator | name_only | no | lv2, soundcraft |
| Transient Processor | transient | name_only | no | lv2 |
| Fruity Parametric EQ 2 | eq | name_only | no | ardour_builtin, lv2, soundcraft |
| Fruity Parametric EQ | eq | name_only | no | ardour_builtin, soundcraft |
| Fruity 7 Band EQ | eq | name_only | no | lv2, soundcraft |
| Fruity Filter | filter | name_only | no | lv2, soundcraft |
| Fruity Reeverb 2 | reverb | name_only | no | ardour_builtin, lv2, soundcraft, airwindows |
| Fruity Reeverb | reverb | name_only | no | lv2, soundcraft |
| Fruity Convolver | reverb | name_only | no | lv2 |
| Fruity Delay 3 | delay | name_only | no | ardour_builtin, lv2, soundcraft |
| Fruity Delay 2 | delay | name_only | no | ardour_builtin, soundcraft |
| Gross Beat | time_fx | unmapped | no | lv2 (suggestion only) |
| Fruity Chorus, Flanger, Phaser | chorus | name_only | no | lv2, soundcraft |
| Fruity Soft Clipper | saturator | approximate | yes | lv2, soundcraft, airwindows |
| Fruity Fast Dist | saturator | approximate | yes | lv2, soundcraft |
| Fruity Blood Overdrive | saturator | approximate | yes | lv2, soundcraft, airwindows |
| Fruity WaveShaper | saturator | name_only | no | soundcraft |
| Fruity Stereo Enhancer | stereo_width | approximate | yes | lv2 |
| Fruity Stereo Shaper | stereo_width | name_only | no | lv2 |
| Fruity Balance | utility | approximate | yes | soundcraft |
| Fruity Center | utility | exact | yes | soundcraft, airwindows |
| Fruity Send | utility | approximate | yes | routing only |
| Fruity Notebook 2 | utility | exact | yes | metadata only |
| Fruity dB Meter | utility | exact | no | none needed |

VST plugins inside Fruity Wrapper are identified by name, vendor and path. Their state blobs are plugin
private and are reported by size only.

## What is verified and what is approximate

**Verified** (checked against source, and exercised by tests):

- Event stream parsing through PyFLP 2.2.1, including the real PyFLP test project `FL 20.8.4.flp` and its
  `.fst` presets (fetched by `scripts/fetch_fixtures.sh`, run in `tests/test_real_fixture.py`).
- The list of native plugins PyFLP decodes: BooBass, FruitKick, Plucked, Fruity Balance, Fruity Blood
  Overdrive, Fruity Center, Fruity Fast Dist, Fruity Notebook 2, Fruity Send, Fruity Soft Clipper, Fruity
  Stereo Enhancer, Soundgoodizer, and the VST wrapper header (read from `pyflp/plugin.py`).
- Mixer gain, pan and routing extraction, patterns, notes, playlist items and automation clip points.
- Unit conversions in `units.py` follow PyFLP's documented raw ranges. Conversions that depend on curves
  PyFLP does not document are marked `source: derived` in the recipe.
- SoundCraft command names and parameter ids, read from the SoundCraft source at commit `ef646cf`.
- Ardour OSC paths, read from the Ardour 8 manual.

**Approximate or unverified**:

- **Soundgoodizer.** Mode (A to D) and Amount are decoded exactly. The multiband recipe built from them is a
  by-ear starting point: three bands, thresholds and ratios scaled by amount, a per-mode tilt, then a ceiling.
  Image-Line does not publish the per-mode internals and this package does not claim to reproduce them.
- **All `name_only` plugins.** Targets load with neutral defaults because PyFLP cannot decode the parameters.
  The Mix agent or the user dials them in.
- **Gross Beat** is unmapped. Its time and volume envelopes are not decoded.
- **The Ardour Lua script** was written against the Ardour 8 Lua bindings reference and has never been run
  in Ardour. **LV2 URIs** follow each project's published naming. Run `nodaw-translate lv2-check` on the
  target machine.
- Automation clips are extracted as points. Writing them back into a target engine is not implemented yet.

## Tests

```bash
bash scripts/fetch_fixtures.sh        # optional, enables the 2 real fixture tests
cd packages/translator && pytest -q   # 48 passed with fixtures, 46 passed and 2 skipped without
```

Synthetic projects are built byte by byte with `nodaw_translator.testing.flpbuilder`, so most tests need no
FL Studio files at all.

## Licensing note

This package imports PyFLP, which is licensed **GPL-3.0**. A program that imports a GPL library is treated as
a derivative work, so nodaw-translator is distributed as **GPL-3.0-or-later**. The rest of the monorepo
(engines, agents, HUD) talks to the translator only over its HTTP API or CLI, which keeps those packages
separate programs under MIT. If you embed this package in your own Python process, your code becomes subject
to the GPL as well. PyFLP's test assets are GPL-3.0 too and are fetched on demand, never committed.

FL Studio, Soundgoodizer, Maximus and Gross Beat are trademarks of Image-Line. This project is not affiliated
with Image-Line.
