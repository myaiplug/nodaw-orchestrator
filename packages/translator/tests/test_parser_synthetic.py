"""Parse synthetic projects written by testing.flpbuilder, end to end through PyFLP."""

import pytest

from nodaw_translator.model import Confidence
from nodaw_translator.parser import extract_mixer, parse_flp_bytes, Warnings
from nodaw_translator.testing.flpbuilder import (
    ChannelSpec, FLPBuilder, InsertSpec, NoteSpec, opaque, soft_clipper, soundgoodizer,
)


def test_project_info(demo_recipe):
    p = demo_recipe.project
    assert (p.title, p.tempo, p.genre, p.artists) == ("NoDAW Demo", 142.0, "Trap", "NoDAW Labs")
    assert p.fl_version == "20.8.4.2576"
    assert demo_recipe.warnings == []


def test_channels(demo_recipe):
    chans = demo_recipe.channels
    assert [c.name for c in chans] == ["808 Kick", "Snare", "Hats", "Sub Bass", "Lead", "Vox Chop"]
    assert [c.insert for c in chans] == [1, 2, 3, 4, 5, 6]
    assert chans[3].kind == "instrument" and chans[3].plugin.internal_name == "3x Osc"
    assert chans[0].kind == "sampler"


def test_patterns_and_notes(demo_recipe):
    pats = {p.name: p for p in demo_recipe.patterns}
    assert len(pats["Drums"].notes) == 42
    bass = pats["Bass"].notes
    assert [n.key for n in bass] == [36, 36, 39, 34]
    assert bass[0].name == "C3" and bass[0].length == 180 and bass[0].channel == 3
    assert 0 < bass[0].velocity <= 1


def test_mixer_strips(demo_recipe):
    mix = {i.index: i for i in demo_recipe.mixer}
    assert mix[0].name == "Master" and mix[0].gain_db.value == 0.0
    assert mix[1].name == "Kick" and mix[1].gain_db.value < 0
    assert mix[3].pan.value == pytest.approx(900 / 6400, abs=1e-3)
    assert mix[5].pan.value < 0
    assert mix[6].enabled is False


def test_slot_order_and_decoding(demo_recipe):
    master = demo_recipe.mixer[0]
    assert [s.plugin.internal_name for s in master.slots] == ["Fruity Parametric EQ 2", "Soundgoodizer", "Fruity Limiter"]
    sg = master.slots[1]
    assert sg.plugin.params["mode"].value == "C" and sg.plugin.params["amount"].value == 420
    assert sg.mapping.confidence == Confidence.PROCEDURAL
    kick_clip = demo_recipe.mixer[1].slots[0]
    assert kick_clip.plugin.params["threshold"].value == 90
    assert kick_clip.mapping.confidence == Confidence.APPROXIMATE
    delay = demo_recipe.mixer[3].slots[1]
    assert delay.mix == pytest.approx(3800 / 12800, abs=1e-3)


def test_empty_slots_are_skipped():
    data = FLPBuilder(inserts=[InsertSpec("Master", slots={4: soundgoodizer("B", 100)})]).build()
    r = parse_flp_bytes(data, "x.flp")
    assert [s.index for s in r.mixer[0].slots] == [4]
    assert r.mixer[0].slots[0].plugin.params["mode"].value == "B"


def test_unused_inserts_are_dropped():
    inserts = [InsertSpec("Master")] + [InsertSpec() for _ in range(5)] + [InsertSpec("Named")]
    r = parse_flp_bytes(FLPBuilder(inserts=inserts).build(), "x.flp")
    assert [i.index for i in r.mixer] == [0, 6]


def test_slot_disabled():
    ins = InsertSpec("Master", slots={0: soft_clipper()}, slot_enabled={0: False})
    r = parse_flp_bytes(FLPBuilder(inserts=[ins]).build(), "x.flp")
    assert r.mixer[0].slots[0].enabled is False


def test_ten_slots_round_trip():
    slots = {i: opaque("Fruity Limiter") for i in range(10)}
    r = parse_flp_bytes(FLPBuilder(inserts=[InsertSpec("Master", slots=slots)]).build(), "x.flp")
    assert [s.index for s in r.mixer[0].slots] == list(range(10))


def test_tempo_precision_and_utf16_titles():
    b = FLPBuilder(title="Señorita ✦", tempo=69.42, channels=[ChannelSpec("Kick")], patterns=[("P", [NoteSpec(60, 0, 96)])])
    r = parse_flp_bytes(b.build(), "x.flp")
    assert r.project.title == "Señorita ✦"
    assert r.project.tempo == 69.42
    assert r.patterns[0].notes[0].name == "C5"


def test_garbage_raises():
    with pytest.raises(Exception):
        parse_flp_bytes(b"not an flp", "x.flp")


def test_broken_attributes_become_warnings():
    class Boom:
        def __getattr__(self, name):
            raise RuntimeError("corrupt")

    from nodaw_translator.mapping import default_table

    w = Warnings()
    out = extract_mixer(Boom(), w, routed=set(), table=default_table(), tempo=120.0)
    assert out == []
    assert w and "RuntimeError" in w[0]


def test_bipolar_knobs_are_signed():
    from nodaw_translator.testing.flpbuilder import stereo_enhancer

    r = parse_flp_bytes(FLPBuilder(inserts=[InsertSpec("Master", slots={0: stereo_enhancer(-40, pan=-12)})]).build(), "x.flp")
    params = r.mixer[0].slots[0].plugin.params
    assert params["stereo_separation"].value == -40
    assert params["pan"].value == -12
