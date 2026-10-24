import asyncio
import json
import socket
import struct
import wave

import httpx
import pytest

from nodaw_engines import Capability, EngineError, GenerateRequest, RenderRequest, build_engines
from nodaw_engines.aidaw import AiDawAdapter, discover_url
from nodaw_engines.lmms import LmmsAdapter
from nodaw_engines.mcp_http import McpError, McpHttpClient
from nodaw_engines.mock import MockEngine, analyze, read_wav
from nodaw_engines.muser import MuserAdapter
from nodaw_engines.osc import OscSender, encode
from nodaw_engines.soundcraft import SoundCraftAdapter


# ---------- mock engine ----------

async def test_mock_full_chain(tmp_path):
    eng = MockEngine(workdir=str(tmp_path), latency=0.01, max_seconds=2)
    events = []
    gen = await eng.generate(GenerateRequest(prompt="dark trap", bpm=140, key="F minor", seed=7), lambda f, m: events.append((f, m)))
    assert gen.duration_s == 2 and events[-1][0] == 1.0
    with wave.open(gen.path) as w:
        assert w.getnframes() == 2 * 22050
    stems = await eng.split(gen.path)
    assert [s.label for s in stems] == ["drums", "bass", "other", "vocals"]
    master = await eng.render(RenderRequest(output=str(tmp_path / "m.wav"), master=True, target_lufs=-12, ceiling_dbtp=-1))
    stats = analyze(read_wav(master.path))
    assert stats["peak_dbfs"] <= -0.99
    assert eng.supports(Capability.MASTER)


async def test_mock_failure_injection(tmp_path):
    eng = MockEngine(workdir=str(tmp_path), latency=0.0, fail_on={"render"})
    with pytest.raises(EngineError):
        await eng.render(RenderRequest(output=str(tmp_path / "x.wav")))


def test_registry_dry_run_builds_only_mock():
    engines = build_engines({"soundcraft": {}, "ardour": {}}, dry_run=True)
    assert list(engines) == ["mock"]
    real = build_engines({"soundcraft": {"port": 1}, "lmms": {"exe": "/nope"}, "bogus": {}, "ardour": False})
    assert set(real) == {"soundcraft", "lmms"}


# ---------- OSC ----------

def test_osc_encoding_matches_spec():
    # OSC 1.0: address and type tags are null terminated and padded to 4 bytes, args big endian.
    pkt = encode("/strip/gain", [1, -6.0])
    assert pkt == b"/strip/gain\x00" + b",if\x00" + struct.pack(">i", 1) + struct.pack(">f", -6.0)
    assert encode("/a", ["ab", True]) == b"/a\x00\x00" + b",sT\x00" + b"ab\x00\x00"


def test_osc_sender_reaches_udp_socket():
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.bind(("127.0.0.1", 0))
    rx.settimeout(1)
    tx = OscSender("127.0.0.1", rx.getsockname()[1])
    tx.send("/transport_play")
    assert rx.recv(64) == b"/transport_play\x00" + b",\x00\x00\x00"
    tx.close()
    rx.close()


# ---------- SoundCraft over a fake control server ----------

async def test_soundcraft_ndjson_protocol(tmp_path):
    seen = []

    async def handle(reader, writer):
        while line := await reader.readline():
            req = json.loads(line)
            seen.append(req)
            if req["params"].get("command") == "bad.cmd":
                reply = {"id": req["id"], "error": "unknown command"}
            else:
                reply = {"id": req["id"], "result": {"ok": True}}
            writer.write((json.dumps(reply) + "\n").encode())
            await writer.drain()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    sc = SoundCraftAdapter(port=port, cli="/opt/soundcraft-cli")
    assert (await sc.health()).available
    await sc.apply({"commands": [{"command": "mixer.set_strip_gain", "params": {"strip": "Kick", "gain_db": -3}}]})
    asset = await sc.render(RenderRequest(output=str(tmp_path / "b.wav"), start_s=0, end_s=8))
    assert asset.path.endswith("b.wav")
    with pytest.raises(EngineError, match="unknown command"):
        await sc.execute("bad.cmd")
    methods = [r["method"] for r in seen]
    assert methods == ["session.inspect", "engine.execute", "engine.execute", "engine.execute"]
    bounce = seen[2]["params"]
    assert bounce["command"] == "file.bounce_mix" and bounce["params"]["end"] == {"seconds": 8} and bounce["params"]["bit_depth"] == "24"
    argv = sc.headless_args({"commands": [{"command": "x.y", "params": {"a": 1}}]}, "out.wav")
    assert argv == ["/opt/soundcraft-cli", "run", "--demo", "--cmd", 'x.y={"a":1}', "--bounce", "out.wav"]
    await sc.close()
    server.close()


async def test_soundcraft_unreachable_reports_not_raises():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    h = await SoundCraftAdapter(port=port, cli=None).health()
    assert not h.available and "cannot reach" in h.detail


# ---------- MCP client and AI DAW over a fake transport ----------

def _mcp_transport(log):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        log.append((body.get("method"), request.headers.get("mcp-session-id"), body.get("params")))
        if "id" not in body:
            return httpx.Response(202)
        m = body["method"]
        if m == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"serverInfo": {"name": "aidaw"}}}, headers={"Mcp-Session-Id": "s1"})
        if m == "tools/list":
            data = {"jsonrpc": "2.0", "id": body["id"], "result": {"tools": [{"name": "export_wav"}]}}
            return httpx.Response(200, text=f"event: message\ndata: {json.dumps(data)}\n\n", headers={"content-type": "text/event-stream"})
        name = body["params"]["name"]
        if name == "boom":
            res = {"isError": True, "content": [{"type": "text", "text": "track not found"}]}
        else:
            res = {"content": [{"type": "text", "text": json.dumps({"tool": name, "args": body["params"]["arguments"]})}]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": res})
    return httpx.MockTransport(handler)


async def test_mcp_client_session_and_sse():
    log = []
    c = McpHttpClient("http://127.0.0.1:1/mcp", client=httpx.AsyncClient(transport=_mcp_transport(log)))
    assert [t["name"] for t in await c.list_tools()] == ["export_wav"]
    assert (await c.call_tool("set_tempo", {"bpm": 140}))["args"] == {"bpm": 140}
    with pytest.raises(McpError, match="track not found"):
        await c.call_tool("boom")
    assert [m for m, _, _ in log][:3] == ["initialize", "notifications/initialized", "tools/list"]
    assert all(sid == "s1" for _, sid, _ in log[1:])


async def test_aidaw_render_and_split(tmp_path, monkeypatch):
    log = []
    a = AiDawAdapter(url="http://127.0.0.1:1/mcp")
    a._mcp = McpHttpClient(a.url, client=httpx.AsyncClient(transport=_mcp_transport(log)))
    await a.render(RenderRequest(output=str(tmp_path / "m.wav"), master=True, target_lufs=-10))
    await a.split("3")
    calls = [(p["name"], p["arguments"]) for m, _, p in log if m == "tools/call"]
    assert calls[0][0] == "master_project" and calls[0][1]["target_lufs"] == -10
    assert calls[1] == ("separate_stems", {"track": 3})


def test_aidaw_discovery(tmp_path, monkeypatch):
    monkeypatch.delenv("AIDAW_MCP_URL", raising=False)
    monkeypatch.setattr("nodaw_engines.aidaw.config_dir", lambda: tmp_path)
    assert discover_url() is None
    (tmp_path / "mcp-url").write_text("http://127.0.0.1:5123/mcp\n")
    assert discover_url() == "http://127.0.0.1:5123/mcp"


# ---------- the-muser over a fake HTTP server ----------

async def test_muser_generate_polls_job():
    polls = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/generate":
            assert json.loads(req.content)["duration_s"] == 240
            return httpx.Response(200, json={"job_id": "j1", "status": "queued"})
        if req.url.path == "/api/jobs/j1":
            polls["n"] += 1
            if polls["n"] < 3:
                return httpx.Response(200, json={"job_id": "j1", "status": "running", "message": "sampling"})
            return httpx.Response(200, json={"job_id": "j1", "status": "done", "result": {"track": {"id": "t1", "path": "/x.wav", "url": "/files/x.wav", "title": "x"}, "engine": "demo-synth"}})
        return httpx.Response(404)

    m = MuserAdapter(url="http://muser", poll_s=0, client=httpx.AsyncClient(base_url="http://muser", transport=httpx.MockTransport(handler)))
    msgs = []
    asset = await m.generate(GenerateRequest(prompt="lofi", duration_s=999), lambda f, msg: msgs.append(msg))
    assert asset.path == "/x.wav" and asset.meta["engine"] == "demo-synth" and "sampling" in msgs


# ---------- LMMS argv ----------

def test_lmms_argv():
    a = LmmsAdapter(exe="/usr/bin/lmms", project="song.mmpz")
    argv = a.argv("song.mmpz", RenderRequest(output="out.flac", sample_rate=48000, bit_depth=32))
    assert argv == ["/usr/bin/lmms", "render", "song.mmpz", "-o", "out.flac", "-f", "flac", "-s", "48000", "-a"]
    with pytest.raises(EngineError):
        a.argv("song.mmpz", RenderRequest(output="out.aiff"))
