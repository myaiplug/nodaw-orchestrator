# @nodaw/hud

The NoDAW control surface. Next 15, React 19, react-three-fiber, framer-motion, GSAP and Tailwind 4.

- **Terrain:** a shader mesh whose height follows live run energy.
- **Agents:** nine role cards with state, the Do Your Thing prompt, a step timeline.
- **Recipe viewer:** drop an `.flp`, inspect every mixer slot with its mapping, confidence and caveats.
- **Approval:** approve, reject, undo and redo, mirrored on the keyboard.
- **Command palette:** `⌘K` or `Ctrl+K`.

It talks to the agents server over WebSocket JSON-RPC (`NEXT_PUBLIC_AGENTS_URL`, default port 8720) and to the
translator over HTTP (`NEXT_PUBLIC_TRANSLATOR_URL`, default port 8710). If the agents server is unreachable it
runs a built in simulator and probes every 5 seconds to reconnect. `?sim=1` forces the simulator.

```bash
pnpm install
pnpm dev            # http://localhost:3000
pnpm typecheck
pnpm build && pnpm start
node scripts/screenshots.mjs ../../screenshots   # headless Chrome, needs the services running
```

License: MIT.
