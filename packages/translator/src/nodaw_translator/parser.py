"""FL Studio .flp to recipe.

Two layers:
  * ``extract_*`` functions read a PyFLP ``Project`` (or any duck-typed stand-in, which is
    how the unit tests drive them) through ``safe()`` so one broken property never sinks
    the whole parse. Failures are recorded as warnings in the recipe.
  * ``build_recipe`` assembles the neutral schema and runs the mapping table.
"""

from __future__ import annotations

import hashlib
import inspect
from pathlib import Path
from typing import Any, Iterable

from nodaw_translator import compat as _compat  # noqa: F401
from nodaw_translator.mapping import MappingTable, default_table
from nodaw_translator.model import (
    AutomationClip,
    AutomationPoint,
    Channel,
    Insert,
    Note,
    Param,
    Pattern,
    PlaylistItem,
    PlaylistTrack,
    PluginKind,
    PluginRef,
    ProjectInfo,
    Recipe,
    Slot,
    Source,
    ValueSource,
)
from nodaw_translator.units import (
    channel_pan,
    channel_volume,
    insert_pan,
    insert_volume_db,
    key_from_name,
    note_name,
    slot_mix,
    velocity,
)

_MISSING = object()


class Warnings(list):
    def add(self, msg: str) -> None:
        if msg not in self:
            self.append(msg)


def safe(obj: Any, attr: str, warnings: Warnings | None = None, where: str = "", default: Any = None) -> Any:
    """getattr that turns PyFLP exceptions into warnings.

    PyFLP 2.2.1 raises on some valid files (for example ``Slot.enabled`` raises
    AttributeError because Insert passes a dict where an object is expected).
    """
    try:
        value = getattr(obj, attr, _MISSING)
    except Exception as exc:  # noqa: BLE001 (PyFLP raises a wide range of types)
        if warnings is not None:
            warnings.add(f"{where or type(obj).__name__}.{attr}: {type(exc).__name__}")
        return default
    return default if value is _MISSING else value


def safe_iter(obj: Any, warnings: Warnings, where: str) -> Iterable[Any]:
    try:
        return list(iter(obj))
    except Exception as exc:  # noqa: BLE001
        warnings.add(f"{where}: iteration failed ({type(exc).__name__})")
        return []


def _str(v: Any) -> str | None:
    if v is None:
        return None
    s = str(v).strip("\x00").strip()
    return s or None


# --------------------------------------------------------------------------- plugins

_SKIP_ATTRS = {
    "INTERNAL_NAME", "events", "plugin_path", "name", "vendor", "fourcc", "guid", "state",
    # Fruity Wrapper window and host flags, present on every plugin and irrelevant to sound.
    "compact", "demo_mode", "detached", "disabled", "directx", "generator", "height",
    "minimized", "multithreaded", "page", "smart_disable", "visible", "width",
}


def _is_data_descriptor(desc: Any) -> bool:
    if isinstance(desc, property):
        return True
    if inspect.isfunction(desc) or isinstance(desc, (staticmethod, classmethod, type)):
        return False
    return hasattr(type(desc), "__get__")


def _plugin_params(plugin: Any, warnings: Warnings, where: str) -> dict[str, Param]:
    """Read typed parameters from a decoded PyFLP native plugin model."""
    params: dict[str, Param] = {}
    for cls in type(plugin).__mro__:
        if cls.__module__ != "pyflp.plugin":
            continue
        for name, desc in vars(cls).items():
            if name.startswith("_") or name in _SKIP_ATTRS or name in params:
                continue
            if not _is_data_descriptor(desc):
                continue
            value = safe(plugin, name, warnings, where)
            if isinstance(value, int) and not isinstance(value, bool) and value >= 0x80000000:
                # PyFLP 2.2.1 reads every knob as Int32ul. FL stores bipolar knobs (pan, separation)
                # as two's complement, and no native knob range reaches 2**31, so reinterpret as signed.
                value -= 0x100000000
            if isinstance(value, (bool, int, float, str)):
                params[name] = Param(value=value, source=ValueSource.DECODED)
            elif value is not None and hasattr(value, "name") and isinstance(getattr(value, "name"), str):
                params[name] = Param(value=value.name, source=ValueSource.DECODED)
    return params


def extract_plugin(holder: Any, warnings: Warnings, where: str) -> PluginRef | None:
    internal = _str(safe(holder, "internal_name", warnings, where))
    name = _str(safe(holder, "name", warnings, where))
    plugin = safe(holder, "plugin", warnings, where)
    if internal is None and name is None and plugin is None:
        return None
    ref = PluginRef(name=name, internal_name=internal)
    if internal and internal.lower() == "fruity wrapper":
        ref.kind = PluginKind.VST
    elif internal:
        ref.kind = PluginKind.NATIVE
    if plugin is not None:
        cls = type(plugin).__name__
        if cls == "VSTPlugin":
            ref.kind = PluginKind.VST
            ref.name = _str(safe(plugin, "name", warnings, where)) or ref.name
            ref.vendor = _str(safe(plugin, "vendor", warnings, where))
            ref.plugin_path = _str(safe(plugin, "plugin_path", warnings, where))
            state = safe(plugin, "state", warnings, where)
            ref.state_bytes = len(state) if isinstance(state, (bytes, bytearray)) else None
        else:
            ref.params = _plugin_params(plugin, warnings, where)
            ref.decoded = bool(ref.params)
            if ref.internal_name is None:
                ref.internal_name = getattr(plugin, "INTERNAL_NAME", None)
    return ref


# --------------------------------------------------------------------------- mixer


def plugin_class(internal_name: str | None) -> type | None:
    """PyFLP model class for a native plugin internal name, if PyFLP decodes it."""
    if not internal_name:
        return None
    try:
        from pyflp.plugin import _PluginBase
    except ImportError:
        return None
    for cls in _PluginBase.__subclasses__():
        if getattr(cls, "INTERNAL_NAME", None) == internal_name:
            return cls
    return None


class _SlotView:
    """One mixer slot rebuilt from file order.

    In the FL event stream a slot's plugin events come first and its ``SlotID.Index``
    event closes it. PyFLP 2.2.1 splits on Index as an opener, which shifts every plugin
    one slot down and merges slots 0 and 1. We regroup the insert's events ourselves.
    """

    def __init__(self, index: int, tree: Any) -> None:
        self.index = index
        self._tree = tree

    def _text(self, eid: int) -> str | None:
        for e in self._tree:
            if int(e.id) == eid:
                return _str(e.value)
        return None

    @property
    def internal_name(self) -> str | None:
        return self._text(201)

    @property
    def name(self) -> str | None:
        return self._text(203)

    @property
    def plugin(self) -> Any:
        from pyflp.plugin import PluginID

        cls = plugin_class(self.internal_name)
        if cls is None or not any(int(e.id) == int(PluginID.Data) for e in self._tree):
            return None
        return cls(self._tree.subtree(lambda e: e.id in (PluginID.Data, PluginID.Wrapper)))


def file_order_slots(insert: Any) -> list[_SlotView] | None:
    """Regroup slots from an insert's raw events; ``None`` when not a PyFLP insert."""
    try:
        from pyflp._events import EventTree
        from pyflp.mixer import SlotID

        lst = list(insert.events.lst)
    except Exception:  # noqa: BLE001
        return None
    slots: list[_SlotView] = []
    group: list[Any] = []
    for ie in lst:
        if ie.e.id == SlotID.Index:
            if any(int(g.e.id) == 201 for g in group):
                raw = int(ie.e.value)
                slots.append(_SlotView(raw & 0xFF, EventTree(insert.events, group)))
            group = []
        elif int(ie.e.id) in (201, 203, 212, 213, 155, 128):
            group.append(ie)
        else:
            group = []
    return slots


def _slot_params(insert: Any, slot_index: int) -> tuple[int | None, int | None]:
    """(enabled, mix) raw values from the MixerParams event, read past PyFLP's Slot bug."""
    try:
        params = insert._kw.get("params")  # noqa: SLF001
        per_slot = params.slots.get(slot_index, {}) if hasattr(params, "slots") else {}
    except Exception:  # noqa: BLE001
        return None, None
    enabled = mix = None
    for key, item in per_slot.items():
        try:
            if int(key) == 0:
                enabled = int(item["msg"])
            elif int(key) == 1:
                mix = int(item["msg"])
        except Exception:  # noqa: BLE001
            continue
    return enabled, mix


def _routing_targets(insert: Any) -> list[int]:
    try:
        from pyflp.mixer import InsertID

        flags = list(insert.events.first(InsertID.Routing))
    except Exception:  # noqa: BLE001
        flags = safe(insert, "route_targets", default=None) or []
        return [int(x) for x in flags]
    return [i for i, f in enumerate(flags) if f]


def extract_mixer(project: Any, warnings: Warnings, routed: set[int], table: MappingTable, tempo: float | None) -> list[Insert]:
    mixer = safe(project, "mixer", warnings, "project")
    if mixer is None:
        return []
    out: list[Insert] = []
    for ins in safe_iter(mixer, warnings, "mixer"):
        iid = safe(ins, "iid", warnings, "insert")
        index = (iid + 1) if isinstance(iid, int) else len(out)
        where = f"insert[{index}]"
        name = _str(safe(ins, "name", warnings, where))
        slots: list[Slot] = []
        views = file_order_slots(ins)
        source = views if views is not None else safe_iter(ins, warnings, where)
        for pos, slot in enumerate(source):
            ref = extract_plugin(slot, warnings, f"{where}.slot[{pos}]")
            if ref is None:
                continue
            sidx = safe(slot, "index", warnings, f"{where}.slot", default=None)
            sidx = sidx if isinstance(sidx, int) and 0 <= sidx <= 9 else pos
            if views is not None:
                enabled_raw, mix_raw = _slot_params(ins, sidx)
            else:
                enabled_raw, mix_raw = safe(slot, "enabled_raw"), safe(slot, "mix_raw")
            slots.append(
                Slot(
                    index=sidx,
                    plugin=ref,
                    enabled=None if enabled_raw is None else bool(enabled_raw),
                    mix=slot_mix(mix_raw),
                    mapping=table.map(ref, tempo),
                )
            )
        volume = safe(ins, "volume", warnings, where)
        pan = safe(ins, "pan", warnings, where)
        used = (
            index == 0
            or bool(slots)
            or index in routed
            or (name is not None and not name.lower().startswith("insert"))
            or (volume is not None and volume != 12800)
            or (pan not in (None, 0))
        )
        if not used:
            continue
        out.append(
            Insert(
                index=index,
                name=name or ("Master" if index == 0 else f"Insert {index}"),
                enabled=safe(ins, "enabled", warnings, where),
                gain_db=insert_volume_db(volume),
                pan=insert_pan(pan),
                stereo_separation=safe(ins, "stereo_separation", warnings, where),
                polarity_reversed=safe(ins, "polarity_reversed", warnings, where),
                routes_to=[r for r in _routing_targets(ins) if r != index],
                slots=slots,
            )
        )
    return out


# --------------------------------------------------------------------------- channels


_KINDS = {"Instrument": "instrument", "Sampler": "sampler", "Layer": "layer", "Automation": "automation"}


def extract_channels(project: Any, warnings: Warnings) -> tuple[list[Channel], list[AutomationClip]]:
    rack = safe(project, "channels", warnings, "project")
    if rack is None:
        return [], []
    channels: list[Channel] = []
    clips: list[AutomationClip] = []
    for pos, ch in enumerate(safe_iter(rack, warnings, "channels")):
        iid = safe(ch, "iid", warnings, "channel")
        index = iid if isinstance(iid, int) else pos
        where = f"channel[{index}]"
        kind = _KINDS.get(type(ch).__name__, safe(ch, "kind", default=None) or "unknown")
        name = _str(safe(ch, "display_name", warnings, where)) or _str(safe(ch, "name", warnings, where))
        plugin = extract_plugin(ch, warnings, where) if kind == "instrument" else None
        sample = safe(ch, "sample_path", warnings, where) if kind == "sampler" else None
        insert = safe(ch, "insert", warnings, where)
        channels.append(
            Channel(
                index=index,
                name=name,
                kind=kind if kind in ("instrument", "sampler", "layer", "automation") else "unknown",
                plugin=plugin,
                sample_path=_str(sample),
                insert=insert if isinstance(insert, int) and insert >= 0 else None,
                gain_db=channel_volume(safe(ch, "volume", warnings, where)),
                pan=channel_pan(safe(ch, "pan", warnings, where)),
                enabled=safe(ch, "enabled", warnings, where),
            )
        )
        if kind == "automation":
            points = [
                AutomationPoint(
                    position=safe(p, "position", warnings, f"{where}.point"),
                    value=safe(p, "value", warnings, f"{where}.point"),
                    tension=safe(p, "tension", warnings, f"{where}.point"),
                )
                for p in safe_iter(ch, warnings, f"{where}.points")
            ]
            clips.append(AutomationClip(channel=index, name=name, points=points))
    return channels, clips


# --------------------------------------------------------------------------- patterns


def _note_key(note: Any) -> int | None:
    try:
        raw = note["key"]
        if isinstance(raw, int):
            return raw
    except Exception:  # noqa: BLE001
        pass
    key = safe(note, "key")
    if isinstance(key, int):
        return key
    if isinstance(key, str):
        return key_from_name(key)
    return None


def extract_patterns(project: Any, warnings: Warnings) -> list[Pattern]:
    patterns = safe(project, "patterns", warnings, "project")
    if patterns is None:
        return []
    out: list[Pattern] = []
    for pos, pat in enumerate(safe_iter(patterns, warnings, "patterns")):
        iid = safe(pat, "iid", warnings, "pattern")
        index = iid if isinstance(iid, int) else pos + 1
        where = f"pattern[{index}]"
        notes: list[Note] = []
        for n in safe_iter(safe(pat, "notes", warnings, where) or [], warnings, f"{where}.notes"):
            key = _note_key(n)
            if key is None:
                warnings.add(f"{where}: note without a readable key skipped")
                continue
            pan_raw = safe(n, "pan", warnings, where)
            notes.append(
                Note(
                    key=key,
                    name=note_name(key),
                    position=int(safe(n, "position", warnings, where) or 0),
                    length=int(safe(n, "length", warnings, where) or 0),
                    velocity=velocity(safe(n, "velocity", warnings, where)),
                    pan=None if pan_raw is None else round((pan_raw - 64) / 64, 4),
                    fine_pitch=safe(n, "fine_pitch", warnings, where),
                    channel=safe(n, "rack_channel", warnings, where),
                )
            )
        out.append(Pattern(index=index, name=_str(safe(pat, "name", warnings, where)), length=safe(pat, "length", warnings, where), notes=notes))
    return out


# --------------------------------------------------------------------------- playlist


def extract_playlist(project: Any, warnings: Warnings) -> tuple[list[PlaylistTrack], tuple[int, int] | None]:
    arrs = safe(project, "arrangements", warnings, "project")
    if arrs is None:
        return [], None
    ts = safe(arrs, "time_signature", warnings, "arrangements")
    sig = None
    if ts is not None:
        num, beat = safe(ts, "num", warnings, "time_signature"), safe(ts, "beat", warnings, "time_signature")
        if isinstance(num, int) and isinstance(beat, int) and num > 0 and beat > 0:
            sig = (num, beat)
    current = safe(arrs, "current", warnings, "arrangements")
    if current is None:
        return [], sig
    tracks: list[PlaylistTrack] = []
    for pos, tr in enumerate(safe_iter(safe(current, "tracks", warnings, "arrangement") or [], warnings, "tracks")):
        iid = safe(tr, "iid", warnings, "track")
        items: list[PlaylistItem] = []
        for it in safe_iter(tr, warnings, f"track[{pos}]"):
            cls = type(it).__name__
            if cls == "PatternPLItem" or hasattr(it, "pattern") and not hasattr(it, "channel"):
                ref_obj, kind = safe(it, "pattern", warnings, "plitem"), "pattern"
            else:
                ref_obj, kind = safe(it, "channel", warnings, "plitem"), "channel"
            ref = safe(ref_obj, "iid") if ref_obj is not None else None
            items.append(
                PlaylistItem(
                    kind=kind,
                    ref=ref if isinstance(ref, int) else None,
                    position=int(safe(it, "position", warnings, "plitem") or 0),
                    length=int(safe(it, "length", warnings, "plitem") or 0),
                    muted=bool(safe(it, "muted")),
                )
            )
        name = _str(safe(tr, "name", warnings, "track"))
        if items or name:
            tracks.append(PlaylistTrack(index=iid if isinstance(iid, int) else pos + 1, name=name, items=items))
    return tracks, sig


# --------------------------------------------------------------------------- top level


def build_recipe(
    project: Any,
    *,
    source: Source,
    table: MappingTable | None = None,
    extra_warnings: Iterable[str] = (),
) -> Recipe:
    table = table or default_table()
    warnings = Warnings(extra_warnings)
    tempo = safe(project, "tempo", warnings, "project")
    tempo = float(tempo) if isinstance(tempo, (int, float)) else None
    version = safe(project, "version", warnings, "project")
    channels, clips = extract_channels(project, warnings)
    routed = {c.insert for c in channels if c.insert is not None}
    mixer = extract_mixer(project, warnings, routed, table, tempo)
    patterns = extract_patterns(project, warnings)
    playlist, sig = extract_playlist(project, warnings)
    info = ProjectInfo(
        title=_str(safe(project, "title", warnings, "project")),
        artists=_str(safe(project, "artists", warnings, "project")),
        genre=_str(safe(project, "genre", warnings, "project")),
        tempo=tempo,
        ppq=safe(project, "ppq", warnings, "project"),
        time_signature=sig,
        fl_version=str(version) if version is not None else None,
    )
    if clips:
        warnings.add("Automation clip targets are not decoded by PyFLP 2.2.1; clips carry points only.")
    return Recipe(source=source, project=info, channels=channels, patterns=patterns, playlist=playlist, mixer=mixer, automation=clips, warnings=list(warnings))


def parse_flp(path: str | Path, table: MappingTable | None = None) -> Recipe:
    import pyflp

    p = Path(path)
    data = p.read_bytes()
    project = pyflp.parse(p)
    return build_recipe(
        project,
        source=Source(format="flp", filename=p.name, sha256=hashlib.sha256(data).hexdigest()),
        table=table,
    )


def parse_flp_bytes(data: bytes, filename: str = "upload.flp", table: MappingTable | None = None) -> Recipe:
    import tempfile

    import pyflp

    with tempfile.NamedTemporaryFile(suffix=".flp", delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        project = pyflp.parse(tmp_path)
        return build_recipe(project, source=Source(format="flp", filename=filename, sha256=hashlib.sha256(data).hexdigest()), table=table)
    finally:
        tmp_path.unlink(missing_ok=True)

