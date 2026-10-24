import pytest

from nodaw_translator import units


def test_insert_volume_anchors():
    assert units.insert_volume_db(12800).value == 0.0
    assert units.insert_volume_db(16000).value == pytest.approx(5.58, abs=0.02)
    assert units.insert_volume_db(0).value == -144.0
    assert units.insert_volume_db(None) is None
    assert units.insert_volume_db(12000).source.value == "derived"


def test_volume_is_monotonic():
    vals = [units.insert_volume_db(v).value for v in range(500, 16001, 500)]
    assert vals == sorted(vals)


def test_pans():
    assert units.insert_pan(-6400).value == -1.0
    assert units.insert_pan(3200).value == 0.5
    assert units.channel_pan(6400).value == 0.0
    assert units.channel_pan(0).value == -1.0
    assert units.channel_pan(12800).value == 1.0


def test_channel_volume_default_is_unity():
    assert units.channel_volume(10000).value == 0.0
    assert units.channel_volume(12800).value > 0


def test_slot_mix():
    assert units.slot_mix(12800) == 1.0
    assert units.slot_mix(0) == 0.0
    assert units.slot_mix(6400) == 0.5


def test_note_names_round_trip():
    assert units.note_name(60) == "C5"
    assert units.note_name(61) == "C#5"
    for k in (0, 36, 60, 61, 127):
        assert units.key_from_name(units.note_name(k)) == k


def test_velocity():
    assert units.velocity(128) == 1.0
    assert units.velocity(None) == pytest.approx(100 / 128, abs=1e-3)
