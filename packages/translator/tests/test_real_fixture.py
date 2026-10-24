"""Checks against PyFLP's own FL 20.8.4 test project. Skipped unless fixtures are fetched."""


def test_fl20_fixture(assets):
    from nodaw_translator.parser import parse_flp

    r = parse_flp(assets / "FL 20.8.4.flp")
    assert r.project.fl_version.startswith("20.8.4")
    assert len(r.channels) == 19
    assert sum(len(p.notes) for p in r.patterns) == 48
    plug = next(i for i in r.mixer if i.name == "Plugin Test")
    names = [s.plugin.internal_name if s.plugin.kind.value == "native" else s.plugin.name for s in plug.slots]
    assert names[:6] == [
        "Fruity Balance", "Fruity Fast Dist", "Fruity Send", "Fruity Soft Clipper", "Fruity Stereo Enhancer", "Soundgoodizer",
    ]
    assert plug.slots[5].mapping.confidence.value == "procedural"
