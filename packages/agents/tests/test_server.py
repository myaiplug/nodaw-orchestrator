import io
import json
import time

from fastapi.testclient import TestClient

from nodaw_agents.config import Settings
from nodaw_agents.mcp import handle
from nodaw_agents.roles import ROLES
from nodaw_agents.server import create_app


def client(tmp_path):
    st = Settings()
    st.dry_run, st.llm, st.workdir, st.mock_latency, st.think_delay = True, "mock", str(tmp_path), 0.0, 0.0
    return TestClient(create_app(st))


def wait_state(c, rid, state, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        run = c.get(f"/api/runs/{rid}").json()
        if run["state"] == state:
            return run
        time.sleep(0.05)
    raise AssertionError(f"run never reached {state}: {run['state']} {run['error']}")


def test_roles_are_complete():
    assert len(ROLES) == 9
    for r in ROLES.values():
        assert len(r.system_prompt) > 300 and r.tools
        for t in r.tools:
            fn = t["function"]
            assert t["type"] == "function" and fn["parameters"]["type"] == "object"
            assert set(fn["parameters"]["required"]) <= set(fn["parameters"]["properties"])
        assert set(r.decision_schema["required"]) <= set(r.decision_schema["properties"])


def test_rest_flow(tmp_path):
    with client(tmp_path) as c:
        assert c.get("/api/health").json()["dry_run"] is True
        assert len(c.get("/api/roles").json()) == 9
        assert c.get("/api/engines").json()["engines"][0]["available"]
        assert c.post("/api/runs", json={"text": ""}).status_code == 400
        rid = c.post("/api/runs", json={"text": "house 124 bpm"}).json()["id"]
        run = wait_state(c, rid, "awaiting_approval")
        master = run["project"]["master"]["assets"][0]["path"]
        rel = master.split(f"/{rid}/", 1)[1]
        assert c.get(f"/api/files/{rid}/{rel}").status_code == 200
        assert c.get(f"/api/files/{rid}/../../etc/passwd").status_code == 404
        assert c.post(f"/api/runs/{rid}/undo", json={}).json()["steps"][-1]["undone"] is True
        assert c.post(f"/api/runs/{rid}/redo").status_code == 200
        c.post(f"/api/runs/{rid}/approve")
        wait_state(c, rid, "approved")
        assert c.post(f"/api/runs/{rid}/approve").status_code == 409
        assert c.get("/api/runs/nope").status_code == 404


def test_upload_validation(tmp_path):
    with client(tmp_path) as c:
        assert c.post("/api/uploads", files={"file": ("x.exe", b"MZ")}).status_code == 400
        r = c.post("/api/uploads", files={"file": ("hum.webm", b"\x1aE\xdf\xa3")}).json()
        assert r["bytes"] == 4 and r["path"].endswith(".webm")


def test_websocket_jsonrpc_and_events(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"jsonrpc": "2.0", "id": 1, "method": "hello"})
        hello = ws.receive_json()
        assert hello["id"] == 1 and len(hello["result"]["roles"]) == 9
        ws.send_json({"jsonrpc": "2.0", "id": 2, "method": "nope"})
        assert ws.receive_json()["error"]["code"] == -32601
        ws.send_json({"jsonrpc": "2.0", "id": 3, "method": "run.start", "params": {"text": "trap"}})
        seen, result = set(), None
        for _ in range(400):
            msg = ws.receive_json()
            if msg.get("id") == 3:
                result = msg["result"]
            elif msg.get("method") == "event":
                seen.add(msg["params"]["type"])
                if msg["params"]["type"] == "run.state" and msg["params"]["data"]["state"] == "awaiting_approval":
                    break
        assert result and result["state"] in {"idle", "briefing"}
        assert {"run.state", "agent.status", "job.progress", "job.done", "run.step"} <= seen
        ws.send_json({"jsonrpc": "2.0", "id": 4, "method": "run.undo", "params": {}})
        while (msg := ws.receive_json()).get("id") != 4:
            pass
        assert msg["error"]["code"] == -32602


def test_mcp_proxy(tmp_path):
    with client(tmp_path) as c:
        assert handle(c, {"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
        init = handle(c, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        assert init["result"]["serverInfo"]["name"] == "nodaw-agents"
        names = [t["name"] for t in handle(c, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]]
        assert "do_your_thing" in names
        res = handle(c, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "do_your_thing", "arguments": {"text": "lofi"}}})
        rid = res["result"]["structuredContent"]["id"]
        wait_state(c, rid, "awaiting_approval")
        bad = handle(c, {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "approve", "arguments": {"run_id": "zzz"}}})
        assert bad["result"]["isError"]
