"""Neutral recipe schema.

A recipe is the engine-agnostic description of what an FL Studio project or preset
contains and how each element maps onto open-source DSP. Every value states where it
came from (``decoded`` from the file, ``derived`` by a documented formula, ``default``
because the source format is opaque) so downstream tools never mistake a guess for a fact.

Units: gain in dB, frequency in Hz, time in ms, pan in -1..1 (L..R), mix in 0..1,
positions in PPQ ticks (see ``project.ppq``) unless a field says otherwise.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class Confidence(str, Enum):
    """How faithful a mapping is. Ordered from strongest to weakest."""

    EXACT = "exact"
    """Same math, parameters translated by formula (for example Fruity Balance to gain plus pan)."""
    APPROXIMATE = "approximate"
    """Same DSP family with decoded parameters translated heuristically."""
    PROCEDURAL = "procedural"
    """Character recreated with a documented recipe; the original algorithm is not public."""
    NAME_ONLY = "name_only"
    """Plugin identified by name; its parameters are opaque, so the target uses neutral defaults."""
    UNMAPPED = "unmapped"
    """No sensible open-source counterpart (or the plugin is unknown)."""


class ValueSource(str, Enum):
    DECODED = "decoded"
    DERIVED = "derived"
    DEFAULT = "default"


class Param(_Model):
    value: float | int | str | bool | None
    unit: str | None = None
    source: ValueSource = ValueSource.DECODED
    raw: float | int | str | None = Field(default=None, description="Untransformed FL value, when different.")


class PluginKind(str, Enum):
    NATIVE = "native"
    VST = "vst"
    UNKNOWN = "unknown"


class PluginRef(_Model):
    name: str | None = Field(default=None, description="Display name shown in FL (user-editable).")
    internal_name: str | None = Field(default=None, description="FL factory name, or 'Fruity Wrapper' for VST/AU.")
    kind: PluginKind = PluginKind.UNKNOWN
    vendor: str | None = None
    plugin_path: str | None = None
    decoded: bool = Field(default=False, description="True when PyFLP decoded the plugin's parameter blob.")
    params: dict[str, Param] = Field(default_factory=dict)
    state_bytes: int | None = Field(default=None, description="Size of the opaque state blob, if any.")


class DspStep(_Model):
    """One processor in a neutral DSP chain."""

    type: Literal[
        "gain", "pan", "eq", "filter", "compressor", "multiband_compressor", "limiter", "saturator",
        "exciter", "stereo_width", "reverb", "delay", "gate", "transient", "tremolo", "chorus",
        "time_fx", "utility",
    ]
    label: str | None = None
    params: dict[str, Param] = Field(default_factory=dict)
    note: str | None = None


class Target(_Model):
    """A concrete open-source plugin that can host the mapped behaviour."""

    engine: Literal["lv2", "soundcraft", "ardour_builtin", "airwindows", "dsp"]
    plugin: str
    uri: str | None = Field(default=None, description="LV2 URI. Check with `lv2ls` on the target machine.")
    params: dict[str, Param] = Field(default_factory=dict)
    note: str | None = None


class Mapping(_Model):
    fl_plugin: str | None
    family: str | None = None
    confidence: Confidence = Confidence.UNMAPPED
    chain: list[DspStep] = Field(default_factory=list, description="Neutral DSP recipe for this slot.")
    targets: list[Target] = Field(default_factory=list)
    caveats: list[str] = Field(default_factory=list)


class Slot(_Model):
    index: int
    plugin: PluginRef
    enabled: bool | None = None
    mix: float | None = Field(default=None, description="Dry/wet 0..1 when decoded.")
    mapping: Mapping


class Insert(_Model):
    index: int = Field(description="FL mixer index: 0 is Master, 1..N are inserts.")
    name: str
    enabled: bool | None = None
    gain_db: Param | None = None
    pan: Param | None = None
    stereo_separation: int | None = None
    polarity_reversed: bool | None = None
    routes_to: list[int] = Field(default_factory=list)
    slots: list[Slot] = Field(default_factory=list)


class Channel(_Model):
    index: int
    name: str | None
    kind: Literal["instrument", "sampler", "layer", "automation", "unknown"]
    plugin: PluginRef | None = None
    sample_path: str | None = None
    insert: int | None = Field(default=None, description="Mixer insert the channel is routed to.")
    gain_db: Param | None = None
    pan: Param | None = None
    enabled: bool | None = None


class Note(_Model):
    key: int = Field(description="MIDI note number (C5 in FL naming is MIDI 60).")
    name: str | None = None
    position: int
    length: int
    velocity: float = Field(ge=0, le=1)
    pan: float | None = None
    fine_pitch: int | None = None
    channel: int | None = Field(default=None, description="Channel rack index the note plays.")


class Pattern(_Model):
    index: int
    name: str | None
    length: int | None = None
    notes: list[Note] = Field(default_factory=list)


class PlaylistItem(_Model):
    kind: Literal["pattern", "channel"]
    ref: int | None
    position: int
    length: int
    muted: bool = False


class PlaylistTrack(_Model):
    index: int
    name: str | None
    items: list[PlaylistItem] = Field(default_factory=list)


class AutomationPoint(_Model):
    position: float | None
    value: float | None
    tension: float | None = None


class AutomationClip(_Model):
    channel: int
    name: str | None
    target: str | None = Field(
        default=None, description="Automated parameter. FL stores the link separately; null when not decoded."
    )
    points: list[AutomationPoint] = Field(default_factory=list)


class ProjectInfo(_Model):
    title: str | None = None
    artists: str | None = None
    genre: str | None = None
    tempo: float | None = None
    ppq: int | None = None
    time_signature: tuple[int, int] | None = None
    fl_version: str | None = None


class Source(_Model):
    format: Literal["flp", "fst", "synthetic"]
    filename: str | None = None
    sha256: str | None = None
    parser: str = "pyflp 2.2.1"


class Recipe(_Model):
    schema_version: str = SCHEMA_VERSION
    source: Source
    project: ProjectInfo = Field(default_factory=ProjectInfo)
    channels: list[Channel] = Field(default_factory=list)
    patterns: list[Pattern] = Field(default_factory=list)
    playlist: list[PlaylistTrack] = Field(default_factory=list)
    mixer: list[Insert] = Field(default_factory=list)
    automation: list[AutomationClip] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        slots = [s for i in self.mixer for s in i.slots]
        by_conf: dict[str, int] = {}
        for s in slots:
            by_conf[s.mapping.confidence.value] = by_conf.get(s.mapping.confidence.value, 0) + 1
        return {
            "title": self.project.title,
            "tempo": self.project.tempo,
            "channels": len(self.channels),
            "patterns": len(self.patterns),
            "notes": sum(len(p.notes) for p in self.patterns),
            "inserts_used": len(self.mixer),
            "plugin_slots": len(slots),
            "confidence": by_conf,
            "automation_clips": len(self.automation),
            "warnings": len(self.warnings),
        }


def json_schema() -> dict[str, Any]:
    schema = Recipe.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "urn:nodaw:schema:recipe:1.0"
    return schema
