"""nodaw-agents serve | mcp | run "idea" (one shot dry run in the terminal)."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="nodaw-agents")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="start the agents server")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    m = sub.add_parser("mcp", help="MCP stdio server that proxies to a running agents server")
    m.add_argument("--url")
    r = sub.add_parser("run", help="run Do Your Thing once in dry run and print the step log")
    r.add_argument("idea")
    r.add_argument("--approve", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        from nodaw_agents.config import Settings
        from nodaw_agents.server import create_app

        st = Settings()
        st.host, st.port = args.host or st.host, args.port or st.port
        uvicorn.run(create_app(st), host=st.host, port=st.port, log_level="info")
        return 0
    if args.cmd == "mcp":
        from nodaw_agents.mcp import serve

        serve(args.url)
        return 0
    return asyncio.run(_once(args.idea, args.approve))


async def _once(idea: str, approve: bool) -> int:
    import tempfile

    from nodaw_engines.mock import MockEngine

    from nodaw_agents.llm import MockLLM
    from nodaw_agents.orchestrator import Idea, Orchestrator

    wd = tempfile.mkdtemp(prefix="nodaw-run-")
    orch = Orchestrator({"mock": MockEngine(workdir=wd, latency=0.05)}, MockLLM(), workdir=wd, dry_run=True)
    run = await orch.wait(orch.start(Idea(text=idea)).id)
    if approve and run.state.value == "awaiting_approval":
        run = await orch.wait(orch.approve(run.id).id)
    for st in run.steps:
        print(f"{st.index:>2} {st.role:<15} {st.summary}", file=sys.stderr)
    print(json.dumps({"state": run.state.value, "workdir": run.workdir, "error": run.error}))
    return 0 if run.state.value in {"awaiting_approval", "approved"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
