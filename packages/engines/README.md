# nodaw-engines

One async interface (`EngineAdapter`) over every engine the orchestrator drives. Agents never call an engine
directly, they call `health`, `execute`, `apply`, `render`, `generate` and `split`.

| Adapter | Transport | Checked against | Ran here |
|---|---|---|---|
| `SoundCraftAdapter` | TCP NDJSON on 127.0.0.1:7979 (`SOUNDCRAFT_CONTROL_PORT`) | SoundCraft source at ef646cf: control server, `engine.execute`, `file.bounce_mix`, `soundcraft-cli` | No |
| `AiDawAdapter` | MCP streamable HTTP, URL from `<config>/com.aidaw.app/mcp-url` or `AIDAW_MCP_URL` | ai-daw v1.5.2 `src-tauri/src/mcp.rs` tool names and argument structs | No |
| `ArdourAdapter` | OSC over UDP 3819, Lua for plugin inserts, `ardour8-export` for bounces | Ardour manual and `session_utils/export.cc` | No |
| `LmmsAdapter` | `lmms render|rendertracks` subprocess | LMMS `src/core/main.cpp` usage text | No |
| `MuserAdapter` | HTTP to the-muser studio server on 8765 | `studio/server/app.py`, `engine.py`, `store.py` | No |
| `MockEngine` | In process, writes real WAV files | Self contained | Yes, in tests and dry runs |

"Ran here: No" means the integration follows the engine's source or docs but was not exercised against a
running instance. Return payload shapes are passed through untouched where they were not checked.

```python
from nodaw_engines import build_engines, RenderRequest
engines = build_engines({"soundcraft": {}, "muser": {}})
print(await engines["soundcraft"].health())
```

Tests use fake servers (TCP, HTTP, UDP) so they run with no engine installed: `pytest packages/engines`.

License: MIT.
