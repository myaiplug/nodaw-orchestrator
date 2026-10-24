"""Agents server: REST for simple clients, WebSocket JSON-RPC 2.0 as the control bus for the HUD.

WebSocket protocol (ws://127.0.0.1:8720/ws):
  client -> server  {"jsonrpc":"2.0","id":1,"method":"run.start","params":{"text":"dark trap"}}
  server -> client  {"jsonrpc":"2.0","id":1,"result":{...run...}}
  server -> client  {"jsonrpc":"2.0","method":"event","params":{"type":"agent.status",...}}
Methods: hello, roles.list, engines.health, run.start, run.get, run.list, run.undo, run.redo,
run.resume, run.approve, run.reject, run.cancel, jobs.list.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from nodaw_engines import build_engines
from nodaw_engines.mock import MockEngine

from nodaw_agents import __version__
from nodaw_agents.config import Settings
from nodaw_agents.events import EventBus
from nodaw_agents.jobs import JobQueue
from nodaw_agents.llm import LLM, build_llm
from nodaw_agents.orchestrator import Idea, Orchestrator, RunError
from nodaw_agents.roles import ROLES
from nodaw_agents.state import IllegalTransition

MAX_UPLOAD = 200 * 1024 * 1024
AUDIO_EXT = {".wav", ".mp3", ".flac", ".ogg", ".webm", ".m4a", ".aiff", ".aif"}


class UndoBody(BaseModel):
    step_id: str | None = None


class RejectBody(BaseModel):
    reason: str = ""


def create_app(settings: Settings | None = None, orchestrator: Orchestrator | None = None, llm: LLM | None = None) -> FastAPI:
    settings = settings or Settings()
    if orchestrator is None:
        bus = EventBus()
        if settings.dry_run:
            engines = {"mock": MockEngine(workdir=str(Path(settings.workdir).expanduser() / "_engine"), latency=settings.mock_latency)}
        else:
            engines = build_engines(settings.engines)
        orchestrator = Orchestrator(engines, llm or build_llm(settings.llm_kind), bus, JobQueue(bus, settings.concurrency),
                                    settings.workdir, settings.think_delay if settings.llm_kind == "mock" else 0.0, settings.dry_run)
    orch = orchestrator
    uploads = Path(settings.workdir).expanduser() / "_uploads"

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        for e in orch.engines.values():
            await e.close()

    app = FastAPI(title="NoDAW agents", version=__version__, lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors, allow_methods=["*"], allow_headers=["*"])
    app.state.orchestrator = orch

    def run_or_404(rid: str):
        try:
            return orch.get(rid)
        except RunError as exc:
            raise HTTPException(404, str(exc)) from exc

    def act(fn, *args):
        try:
            return fn(*args).public()
        except (RunError, IllegalTransition) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "version": __version__, "dry_run": orch.dry_run, "llm": orch.llm.name,
                "engines": list(orch.engines)}

    @app.get("/api/roles")
    async def roles() -> list[dict[str, Any]]:
        return [r.public() for r in ROLES.values()]

    @app.get("/api/engines")
    async def engines_health() -> dict[str, Any]:
        healths = await asyncio.gather(*(e.health() for e in orch.engines.values()))
        return {"engines": [h.model_dump() for h in healths], "llm": await orch.llm.health()}

    @app.post("/api/uploads")
    async def upload(file: UploadFile = File(...)) -> dict[str, Any]:
        ext = Path(file.filename or "").suffix.lower()
        if ext not in AUDIO_EXT:
            raise HTTPException(400, f"unsupported audio type {ext or '(none)'}")
        data = await file.read(MAX_UPLOAD + 1)
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, "file too large")
        uploads.mkdir(parents=True, exist_ok=True)
        dst = uploads / f"{uuid.uuid4().hex[:8]}{ext}"
        dst.write_bytes(data)
        return {"path": str(dst), "bytes": len(data)}

    @app.post("/api/runs")
    async def start(idea: Idea) -> dict[str, Any]:
        try:
            return orch.start(idea).public()
        except RunError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.get("/api/runs")
    async def runs() -> list[dict[str, Any]]:
        return [r.public() for r in sorted(orch.runs.values(), key=lambda r: -r.created)]

    @app.get("/api/runs/{rid}")
    async def get_run(rid: str) -> dict[str, Any]:
        return run_or_404(rid).public()

    @app.post("/api/runs/{rid}/undo")
    async def undo(rid: str, body: UndoBody | None = None) -> dict[str, Any]:
        run_or_404(rid)
        return act(orch.undo, rid, body.step_id if body else None)

    for name in ("redo", "resume", "approve", "cancel"):
        def make(n: str):
            async def endpoint(rid: str) -> dict[str, Any]:
                run_or_404(rid)
                return act(getattr(orch, n), rid)
            return endpoint
        app.post(f"/api/runs/{{rid}}/{name}", name=name)(make(name))

    @app.post("/api/runs/{rid}/reject")
    async def reject(rid: str, body: RejectBody | None = None) -> dict[str, Any]:
        run_or_404(rid)
        return act(orch.reject, rid, body.reason if body else "")

    @app.get("/api/jobs")
    async def jobs() -> list[dict[str, Any]]:
        return [j.model_dump() for j in orch.jobs.jobs.values()]

    @app.get("/api/files/{rid}/{path:path}")
    async def files(rid: str, path: str):
        run = run_or_404(rid)
        root = Path(run.workdir).resolve()
        target = (root / path).resolve()
        if root not in target.parents or not target.is_file():
            raise HTTPException(404, "not found")
        return FileResponse(target)

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        queue = orch.bus.subscribe()
        send_lock = asyncio.Lock()

        async def send(msg: dict[str, Any]) -> None:
            async with send_lock:
                await socket.send_json(msg)

        async def pump() -> None:
            while True:
                ev = await queue.get()
                await send({"jsonrpc": "2.0", "method": "event", "params": ev.model_dump()})

        pumper = asyncio.create_task(pump())
        try:
            while True:
                msg = await socket.receive_json()
                await send(await rpc(orch, msg))
        except WebSocketDisconnect:
            pass
        finally:
            pumper.cancel()
            orch.bus.unsubscribe(queue)

    return app


async def rpc(orch: Orchestrator, msg: Any) -> dict[str, Any]:
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or "method" not in msg:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    mid, method, p = msg.get("id"), msg["method"], msg.get("params") or {}
    try:
        if method == "hello":
            result: Any = {"version": __version__, "dry_run": orch.dry_run, "llm": orch.llm.name, "engines": list(orch.engines),
                           "roles": [{"id": r.id, "title": r.title} for r in ROLES.values()],
                           "runs": [r.public() for r in orch.runs.values()]}
        elif method == "roles.list":
            result = [r.public() for r in ROLES.values()]
        elif method == "engines.health":
            result = [(await e.health()).model_dump() for e in orch.engines.values()]
        elif method == "run.start":
            result = orch.start(Idea(**p)).public()
        elif method == "run.get":
            result = orch.get(p["run_id"]).public()
        elif method == "run.list":
            result = [r.public() for r in orch.runs.values()]
        elif method == "run.undo":
            result = orch.undo(p["run_id"], p.get("step_id")).public()
        elif method == "run.reject":
            result = orch.reject(p["run_id"], p.get("reason", "")).public()
        elif method in {"run.redo", "run.resume", "run.approve", "run.cancel"}:
            result = getattr(orch, method.split(".")[1])(p["run_id"]).public()
        elif method == "jobs.list":
            result = [j.model_dump() for j in orch.jobs.jobs.values()]
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}
    except (KeyError, TypeError, ValidationError) as exc:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"invalid params: {exc}"}}
    except (RunError, IllegalTransition) as exc:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": str(exc)}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}
