"""Conversions from FL Studio raw values to engineering units.

Anchors come from PyFLP 2.2.1 docstrings (verified in source). Curves between anchors are
approximations and are always marked ``derived``.
"""

from __future__ import annotations

import math

from nodaw_translator.model import Param, ValueSource

# Mixer insert fader: 0 = -inf, 12800 = 0.0 dB (gain 1.00), 16000 = +5.6 dB (gain 1.90).
# FL documents the curve as logarithmic. A power law through both anchors reproduces them exactly.
INSERT_UNITY = 12800
INSERT_MAX = 16000
_INSERT_EXP = math.log(1.90) / math.log(INSERT_MAX / INSERT_UNITY)


def insert_volume_db(raw: int | None) -> Param | None:
    if raw is None:
        return None
    if raw <= 0:
        return Param(value=-144.0, unit="dB", source=ValueSource.DERIVED, raw=raw)
    gain = (raw / INSERT_UNITY) ** _INSERT_EXP
    return Param(value=round(20 * math.log10(gain), 2), unit="dB", source=ValueSource.DERIVED, raw=raw)


def insert_pan(raw: int | None) -> Param | None:
    """Insert pan is linear, -6400 (100% L) .. 6400 (100% R)."""
    if raw is None:
        return None
    return Param(value=round(max(-1.0, min(1.0, raw / 6400)), 4), source=ValueSource.DERIVED, raw=raw)


# Channel rack volume: 0..12800, default 10000, documented as nonlinear without a published curve.
CHANNEL_DEFAULT = 10000


def channel_volume(raw: int | None) -> Param | None:
    """Return a dB offset relative to the FL default (78%), using the insert-fader power law.

    FL does not publish the channel volume taper. Treating the default as 0 dB keeps a
    balanced FL project balanced after translation, which is what matters for a mix port.
    """
    if raw is None:
        return None
    if raw <= 0:
        return Param(value=-144.0, unit="dB", source=ValueSource.DERIVED, raw=raw)
    gain = (raw / CHANNEL_DEFAULT) ** _INSERT_EXP
    return Param(value=round(20 * math.log10(gain), 2), unit="dB", source=ValueSource.DERIVED, raw=raw)


def channel_pan(raw: int | None) -> Param | None:
    """Channel pan is 0 (L) .. 6400 (centre) .. 12800 (R)."""
    if raw is None:
        return None
    return Param(value=round(max(-1.0, min(1.0, (raw - 6400) / 6400)), 4), source=ValueSource.DERIVED, raw=raw)


def slot_mix(raw: int | None) -> float | None:
    """Slot dry/wet knob: 0 (dry) .. 12800 (fully wet, the FL default).

    Verified against the FL 20.8.4 PyFLP fixture, where every default slot stores 12800.
    """
    if raw is None:
        return None
    return round(max(0.0, min(1.0, raw / 12800)), 4)


NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")


def note_name(key: int) -> str:
    """FL naming: key 60 is C5 (FL octaves are one higher than scientific pitch)."""
    return f"{NOTE_NAMES[key % 12]}{key // 12}"


def key_from_name(name: str) -> int | None:
    for i, n in sorted(enumerate(NOTE_NAMES), key=lambda x: -len(x[1])):
        if name.startswith(n):
            try:
                return int(name[len(n):]) * 12 + i
            except ValueError:
                return None
    return None


def velocity(raw: int | None) -> float:
    """FL note velocity byte is 0..128 (100 default)."""
    if raw is None:
        return 100 / 128
    return round(max(0.0, min(1.0, raw / 128)), 4)
