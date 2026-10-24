"""Minimal FLP writer for tests and demo fixtures.

Writes only the events this project reads, in the order FL Studio 20 writes them
(verified by dumping PyFLP's "FL 20.8.4.flp" fixture). This is not a general FLP writer:
FL Studio itself may refuse files produced here. PyFLP parses them, which is the point.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path

WORD, DWORD, TEXT = 64, 128, 192

# Event ids (PyFLP 2.2.1 enums)
FL_VERSION = TEXT + 7
TEMPO = DWORD + 28
TITLE = TEXT + 2
GENRE = TEXT + 14
ARTISTS = TEXT + 15
PATTERN_NEW = WORD + 1
PATTERN_NAME = TEXT + 1
PATTERN_NOTES = 224
CHANNEL_NEW = WORD
CHANNEL_TYPE = 21
CHANNEL_ROUTED_TO = 22
PLUGIN_INTERNAL_NAME = TEXT + 9
PLUGIN_NAME = TEXT + 11
PLUGIN_DATA = 213
INSERT_NAME = TEXT + 12
INSERT_FLAGS = 236
INSERT_OUTPUT = DWORD + 19
SLOT_INDEX = WORD + 34
MIXER_PARAMS = 225
DISPLAY_GROUP_NAME = 231
CHANNEL_GROUP_NUM = DWORD + 17

FLAG_ENABLED = 1 << 3
FLAG_EFFECTS = 1 << 2
FLAG_POLARITY = 1


def _varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _utf16(s: str) -> bytes:
    return s.encode("utf-16-le") + b"\x00\x00"


@dataclass
class NoteSpec:
    key: int
    position: int
    length: int
    velocity: int = 100
    channel: int = 0
    pan: int = 64

    def pack(self) -> bytes:
        # position, flags, rack_channel, length, key, group, fine_pitch, _u1, release,
        # midi_channel, pan, velocity, mod_x, mod_y
        return struct.pack(
            "<IHHIHHBBBBBBBB",
            self.position, 0x4000, self.channel, self.length, self.key, 0,
            120, 0, 64, 0, self.pan, self.velocity, 128, 128,
        )


@dataclass
class PluginSpec:
    internal_name: str
    data: bytes | None = None
    display_name: str | None = None


@dataclass
class InsertSpec:
    name: str | None = None
    enabled: bool = True
    polarity: bool = False
    volume: int = 12800
    pan: int = 0
    slots: dict[int, PluginSpec] = field(default_factory=dict)
    slot_mix: dict[int, int] = field(default_factory=dict)
    slot_enabled: dict[int, bool] = field(default_factory=dict)


@dataclass
class ChannelSpec:
    name: str
    kind: int = 0  # 0 sampler, 2 native instrument
    internal_name: str | None = None
    insert: int = 0


@dataclass
class FLPBuilder:
    title: str = "Synthetic"
    tempo: float = 120.0
    version: str = "20.8.4.2576"
    ppq: int = 96
    genre: str | None = None
    artists: str | None = None
    channels: list[ChannelSpec] = field(default_factory=list)
    patterns: list[tuple[str, list[NoteSpec]]] = field(default_factory=list)
    inserts: list[InsertSpec] = field(default_factory=list)

    def _ev(self, eid: int, value: int | bytes | str) -> bytes:
        if eid < WORD:
            return bytes([eid]) + struct.pack("<B", int(value) & 0xFF)
        if eid < DWORD:
            return bytes([eid]) + struct.pack("<H", int(value) & 0xFFFF)
        if eid < TEXT:
            return bytes([eid]) + struct.pack("<i", int(value)) if int(value) < 0 else bytes([eid]) + struct.pack("<I", int(value))
        payload = value if isinstance(value, bytes) else _utf16(str(value))
        return bytes([eid]) + _varint(len(payload)) + payload

    def build(self) -> bytes:
        ev = bytearray()
        ev += bytes([FL_VERSION]) + _varint(len(self.version) + 1) + self.version.encode("ascii") + b"\x00"
        ev += self._ev(TEMPO, int(round(self.tempo * 1000)))
        ev += self._ev(TITLE, self.title)
        if self.genre:
            ev += self._ev(GENRE, self.genre)
        if self.artists:
            ev += self._ev(ARTISTS, self.artists)

        for i, (name, notes) in enumerate(self.patterns, start=1):
            ev += self._ev(PATTERN_NEW, i)
            ev += self._ev(PATTERN_NAME, name)
            if notes:
                ev += self._ev(PATTERN_NOTES, b"".join(n.pack() for n in notes))

        ev += self._ev(DISPLAY_GROUP_NAME, "Unsorted")
        for i, ch in enumerate(self.channels):
            ev += self._ev(CHANNEL_NEW, i)
            ev += self._ev(CHANNEL_TYPE, ch.kind)
            ev += self._ev(CHANNEL_GROUP_NUM, 0)
            if ch.internal_name is not None:
                ev += self._ev(PLUGIN_INTERNAL_NAME, ch.internal_name)
            ev += self._ev(PLUGIN_NAME, ch.name)
            ev += self._ev(CHANNEL_ROUTED_TO, ch.insert)

        params = bytearray()
        for i, ins in enumerate(self.inserts):
            if ins.name:
                ev += self._ev(INSERT_NAME, ins.name)
            flags = (FLAG_ENABLED if ins.enabled else 0) | FLAG_EFFECTS | (FLAG_POLARITY if ins.polarity else 0)
            ev += self._ev(INSERT_FLAGS, struct.pack("<III", 0, flags, 0))
            for s in range(10):
                plug = ins.slots.get(s)
                if plug is not None:
                    ev += self._ev(PLUGIN_INTERNAL_NAME, plug.internal_name)
                    if plug.display_name:
                        ev += self._ev(PLUGIN_NAME, plug.display_name)
                    if plug.data is not None:
                        ev += self._ev(PLUGIN_DATA, plug.data)
                ev += self._ev(SLOT_INDEX, s)
                params += struct.pack("<4sBBHi", b"\x00" * 4, 0, 0, (i << 6) | s, int(ins.slot_enabled.get(s, True)))
                params += struct.pack("<4sBBHi", b"\x00" * 4, 1, 0, (i << 6) | s, ins.slot_mix.get(s, 12800))
            ev += self._ev(INSERT_OUTPUT, -1 if i == 0 else 0)
            params += struct.pack("<4sBBHi", b"\x00" * 4, 192, 0, i << 6, ins.volume)
            params += struct.pack("<4sBBHi", b"\x00" * 4, 193, 0, i << 6, ins.pan)
        if params:
            ev += self._ev(MIXER_PARAMS, bytes(params))

        header = b"FLhd" + struct.pack("<IHHH", 6, 0, len(self.channels), self.ppq)
        return header + b"FLdt" + struct.pack("<I", len(ev)) + bytes(ev)

    def write(self, path: str | Path) -> Path:
        p = Path(path)
        p.write_bytes(self.build())
        return p


def build_fst(plugin: PluginSpec, version: str = "20.8.4.2576") -> bytes:
    """A plugin-state preset (.fst, format 0x30) in the layout FL writes for native effects."""
    b = FLPBuilder(version=version)
    ev = bytearray()
    ev += bytes([FL_VERSION]) + _varint(len(version) + 1) + version.encode("ascii") + b"\x00"
    ev += b._ev(PLUGIN_INTERNAL_NAME, plugin.internal_name)
    if plugin.data is not None:
        ev += b._ev(PLUGIN_DATA, plugin.data)
    header = b"FLhd" + struct.pack("<IHHH", 6, 0x30, 1, 96)
    return header + b"FLdt" + struct.pack("<I", len(ev)) + bytes(ev)


# Plugin payloads, packed to the PyFLP 2.2.1 structs.


def soundgoodizer(mode: str = "A", amount: int = 600) -> PluginSpec:
    return PluginSpec("Soundgoodizer", struct.pack("<II", "ABCD".index(mode), amount))


def soft_clipper(threshold: int = 100, post: int = 128) -> PluginSpec:
    return PluginSpec("Fruity Soft Clipper", struct.pack("<II", threshold, post))


def balance(pan: int = 0, volume: int = 256) -> PluginSpec:
    return PluginSpec("Fruity Balance", struct.pack("<iI", pan, volume))


def stereo_enhancer(separation: int = 0, pan: int = 0, volume: int = 256) -> PluginSpec:
    return PluginSpec("Fruity Stereo Enhancer", struct.pack("<iIiiII", pan, volume, separation, 0, 1, 0))


def opaque(internal_name: str) -> PluginSpec:
    """A native plugin PyFLP does not decode (Fruity Limiter, Parametric EQ 2, ...)."""
    return PluginSpec(internal_name, b"\x00" * 16)


def demo_project() -> FLPBuilder:
    """A small trap beat used by the HUD demo and the end-to-end tests."""
    kick = [NoteSpec(60, p * 96, 48, 110, 0) for p in (0, 2, 3, 6, 8, 10, 11, 14)]
    snare = [NoteSpec(60, p * 96, 48, 100, 1) for p in (4, 12)]
    hats = [NoteSpec(60, p * 48, 24, 70 + (p % 4) * 10, 2) for p in range(32)]
    bass = [NoteSpec(k, p * 192, 180, 105, 3) for k, p in ((36, 0), (36, 2), (39, 4), (34, 6))]
    lead = [NoteSpec(k, p * 96, 90, 96, 4) for p, k in enumerate((72, 75, 79, 77, 75, 72, 70, 72))]
    return FLPBuilder(
        title="NoDAW Demo",
        tempo=142.0,
        genre="Trap",
        artists="NoDAW Labs",
        channels=[
            ChannelSpec("808 Kick", 0, None, 1),
            ChannelSpec("Snare", 0, None, 2),
            ChannelSpec("Hats", 0, None, 3),
            ChannelSpec("Sub Bass", 2, "3x Osc", 4),
            ChannelSpec("Lead", 2, "Sytrus", 5),
            ChannelSpec("Vox Chop", 0, None, 6),
        ],
        patterns=[("Drums", kick + snare + hats), ("Bass", bass), ("Lead", lead)],
        inserts=[
            InsertSpec("Master", slots={0: opaque("Fruity Parametric EQ 2"), 1: soundgoodizer("C", 420), 2: opaque("Fruity Limiter")}),
            InsertSpec("Kick", volume=12000, slots={0: soft_clipper(90, 120), 1: opaque("Fruity Parametric EQ 2")}),
            InsertSpec("Snare", volume=11000, pan=-400, slots={0: opaque("Fruity Compressor"), 1: opaque("Fruity Reeverb 2")}),
            InsertSpec("Hats", volume=9800, pan=900, slots={0: stereo_enhancer(-40), 1: opaque("Fruity Delay 3")}, slot_mix={1: 3800}),
            InsertSpec("Bass", volume=12400, slots={0: opaque("Fruity Parametric EQ 2"), 1: soundgoodizer("A", 300), 2: balance(0, 230)}),
            InsertSpec("Lead", volume=10500, pan=-1200, slots={0: opaque("Fruity Chorus"), 1: opaque("Fruity Delay 3"), 2: opaque("Fruity Reeverb 2")}),
            InsertSpec("Vox Chop", volume=10000, enabled=False, slots={0: opaque("Gross Beat")}),
        ],
    )


if __name__ == "__main__":  # pragma: no cover
    import sys

    out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo.flp")
    demo_project().write(out)
    print(out)
