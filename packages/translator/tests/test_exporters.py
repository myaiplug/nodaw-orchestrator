import json

from nodaw_translator.exporters import to_ardour, to_dsp_chain, to_soundcraft
from tests.test_mapping import SOUNDCRAFT_PLUGINS

OSC_PATHS = {"/set_surface", "/strip/name", "/strip/gain", "/strip/pan_stereo_position", "/strip/mute", "/master/gain", "/save_state"}
SC_COMMANDS = {"event.tempo", "track.new", "mix.volume", "mix.pan", "mix.mute", "mix.insert", "mix.insert_bypass"}


def test_soundcraft(demo_recipe):
    out = to_soundcraft(demo_recipe)
    cmds = out["commands"]
    assert cmds[0] == {"command": "event.tempo", "params": {"bpm": 142.0}}
    assert {c["command"] for c in cmds} <= SC_COMMANDS
    assert sum(c["command"] == "track.new" for c in cmds) == 6
    inserts = [c for c in cmds if c["command"] == "mix.insert"]
    assert inserts and all(c["params"]["plugin"] in SOUNDCRAFT_PLUGINS for c in inserts)
    assert all(0 <= c["params"]["slot"] <= 9 for c in inserts)
    assert any(c["command"] == "mix.mute" and c["params"]["tracks"] == ["Vox Chop"] for c in cmds)
    lines = [json.loads(line) for line in out["ndjson"].splitlines()]
    assert lines[0]["method"] == "engine.execute" and lines[0]["id"] == 1
    assert len(lines) == len(cmds)
    assert any("Gross Beat" in s for s in out["skipped"])


def test_soundcraft_volume_range(demo_recipe):
    for c in to_soundcraft(demo_recipe)["commands"]:
        if c["command"] == "mix.volume":
            assert -144 <= c["params"]["db"] <= 12
        if c["command"] == "mix.pan":
            assert -1 <= c["params"]["pan"] <= 1


def test_ardour(demo_recipe):
    out = to_ardour(demo_recipe)
    msgs = out["osc"]["messages"]
    assert out["osc"]["port"] == 3819
    assert {m["path"] for m in msgs} <= OSC_PATHS
    assert msgs[-1]["path"] == "/save_state"
    for m in msgs:
        if m["path"] == "/strip/pan_stereo_position":
            assert 0 <= m["args"][1] <= 1
    lua = out["lua"]
    assert "new_plugin" in lua and "Session:master_out()" in lua
    assert '"Hats"' in lua and "urn:ardour:a-eq" in lua
    assert lua.count("(") == lua.count(")")
    assert "\u2014" not in lua


def test_dsp_chain(demo_recipe):
    out = to_dsp_chain(demo_recipe)
    assert out["format"] == "nodaw.dsp-chain" and out["tempo"] == 142.0
    master = out["strips"][0]
    assert [s["fl_plugin"] for s in master["chain"]][1] == "Soundgoodizer"
    assert master["chain"][1]["confidence"] == "procedural"
    json.dumps(out)
