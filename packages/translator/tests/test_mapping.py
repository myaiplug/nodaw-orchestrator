from pathlib import Path

import pytest

from nodaw_translator.mapping import MappingTable, apply_transform, default_table, soundgoodizer_recipe
from nodaw_translator.model import Confidence, Param, PluginKind, PluginRef, Target, ValueSource

SOUNDCRAFT_PLUGINS = {
    "eq_1band", "eq_7band", "compressor", "expander_gate", "de_esser", "maximizer", "channel_strip",
    "room_reverb", "plate_reverb", "mod_delay", "chorus", "flanger", "phaser", "saturator", "lofi",
    "rectifier", "pitch_shifter", "time_shift", "gain", "trim", "invert", "dc_offset_removal",
    "signal_generator", "dither", "subtractive_synth", "drum_synth", "sampler",
}


def native(name: str, **params) -> PluginRef:
    return PluginRef(
        internal_name=name,
        kind=PluginKind.NATIVE,
        decoded=bool(params),
        params={k: Param(value=v, source=ValueSource.DECODED) for k, v in params.items()},
    )


def test_table_loads_and_is_consistent():
    t = default_table()
    assert len(t.plugins) >= 25
    for pid, entry in t.plugins.items():
        Confidence(entry["confidence"])
        for target in entry.get("targets", []):
            Target(engine=target["engine"], plugin=target["plugin"], uri=target.get("uri"))
            if target["engine"] == "soundcraft":
                assert target["plugin"] in SOUNDCRAFT_PLUGINS, (pid, target["plugin"])
        mapped = t.map(native(entry["match"][0]))
        assert mapped.caveats or mapped.confidence == Confidence.EXACT, pid
    for vst in t.vst:
        assert vst["use"] in t.plugins


def test_soundgoodizer_is_procedural_never_exact():
    m = default_table().map(native("Soundgoodizer", mode="C", amount=420))
    assert m.confidence == Confidence.PROCEDURAL
    assert m.chain[0].type == "multiband_compressor"
    assert m.chain[-1].type == "limiter"
    assert any("not published" in c for c in m.caveats)
    sc = next(t for t in m.targets if t.engine == "soundcraft")
    assert set(sc.params) >= {"threshold", "ratio", "attack", "release"}
    assert all(p.source == ValueSource.DERIVED for p in m.chain[0].params.values())


def test_soundgoodizer_amount_scales_intensity():
    _, low, _ = soundgoodizer_recipe("A", 100)
    _, high, _ = soundgoodizer_recipe("A", 1000)
    assert high["threshold"].value < low["threshold"].value
    assert high["ratio"].value > low["ratio"].value


def test_soundgoodizer_missing_values_are_reported():
    _, _, notes = soundgoodizer_recipe(None, None)
    assert len(notes) == 2


def test_name_only_when_undecoded():
    m = default_table().map(native("Fruity Limiter"))
    assert m.confidence == Confidence.NAME_ONLY
    assert m.targets


def test_decoded_params_transform():
    m = default_table().map(native("Fruity Balance", pan=128, volume=128))
    assert m.confidence == Confidence.APPROXIMATE
    sc = next(t for t in m.targets if t.engine == "soundcraft")
    assert sc.params["gain"].value == pytest.approx(-6.02, abs=0.01)


def test_unknown_and_vst():
    t = default_table()
    assert t.map(native("Totally New Plugin")).confidence == Confidence.UNMAPPED
    ott = t.map(PluginRef(name="OTT", internal_name="Fruity Wrapper", kind=PluginKind.VST))
    assert ott.confidence == Confidence.NAME_ONLY
    assert ott.family == "multiband_compressor"
    unknown = t.map(PluginRef(name="Mystery Synth", vendor="Nobody", kind=PluginKind.VST))
    assert unknown.confidence == Confidence.UNMAPPED
    assert "Mystery Synth" in unknown.caveats[0]


def test_case_and_punctuation_insensitive():
    t = default_table()
    assert t.lookup(native("fruity  parametric-eq 2"))[0] == "fruity_parametric_eq_2"


def test_delay_follows_tempo():
    m = default_table().map(native("Fruity Delay 3"), tempo=120.0)
    times = [s.params["time"] for s in m.chain if "time" in s.params]
    assert times and times[0].value == 375.0 and times[0].source == ValueSource.DERIVED
    m2 = default_table().map(native("Fruity Delay 3"), tempo=60.0)
    assert [s.params["time"].value for s in m2.chain if "time" in s.params][0] == 750.0


def test_transforms():
    assert apply_transform("ratio_db", 256, {"ref": 256}) == 0.0
    assert apply_transform("pan", -64, {"ref": 128}) == -0.5
    assert apply_transform("scale", 10, {"k": 0.5, "offset": 1}) == 6.0
    assert apply_transform("enum", "B", {"values": {"A": 1, "B": 2}}) == 2
    with pytest.raises(ValueError):
        apply_transform("nope", 1)
    with pytest.raises(TypeError):
        apply_transform("scale", "x")


def test_custom_table(tmp_path: Path):
    p = tmp_path / "map.yaml"
    p.write_text(
        "version: 1\nplugins:\n  - id: x\n    match: [My Fx]\n    family: utility\n    confidence: exact\n    chain: []\n    targets: []\n"
    )
    t = MappingTable.load(p)
    assert t.map(native("My Fx")).confidence == Confidence.EXACT


def test_duplicate_ids_rejected(tmp_path: Path):
    p = tmp_path / "map.yaml"
    p.write_text("plugins:\n  - {id: a, match: [A], confidence: exact}\n  - {id: a, match: [B], confidence: exact}\n")
    with pytest.raises(ValueError):
        MappingTable.load(p)
