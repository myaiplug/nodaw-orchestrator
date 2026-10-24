from nodaw_translator.fst import parse_fst, parse_fst_bytes
from nodaw_translator.testing.flpbuilder import balance, build_fst, opaque, soundgoodizer


def test_synthetic_native_preset():
    p = parse_fst_bytes(build_fst(soundgoodizer("D", 750)), "sg.fst")
    assert p.plugin.internal_name == "Soundgoodizer"
    assert p.plugin.decoded is True
    assert p.plugin.params["mode"].value == "D"
    assert p.mapping.confidence.value == "procedural"


def test_synthetic_balance():
    p = parse_fst_bytes(build_fst(balance(-64, 128)), "b.fst")
    assert p.plugin.params["pan"].value == -64


def test_undecoded_preset_keeps_raw_bytes():
    p = parse_fst_bytes(build_fst(opaque("Fruity Limiter")), "l.fst")
    assert p.plugin.decoded is False
    assert p.notes


def test_real_presets(assets):
    sg = parse_fst(assets / "fst" / "soundgoodizer.fst")
    assert sg.plugin.params["amount"].value == 600 and sg.plugin.params["mode"].value == "A"
    wrap = parse_fst(assets / "fst" / "fruity-wrapper.fst")
    assert wrap.plugin.kind.value == "vst"
    assert wrap.plugin.state_bytes and wrap.plugin.state_bytes > 0
