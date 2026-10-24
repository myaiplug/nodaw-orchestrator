"""FL Studio .fst preset parsing.

What is known (verified against PyFLP 2.2.1 and its test presets):
  * .fst files use the same FLhd/FLdt container and event stream as .flp.
  * The stream carries FLVersion, InternalName (TEXT 201), Wrapper (DATA 212) and plugin
    Data (DATA 213). PyFLP decodes Data for a short list of native plugins and for the
    Fruity Wrapper header (VST name, vendor, path, opaque state blob).

What is unknown:
  * The Data layout of most native plugins (Fruity Limiter, Parametric EQ 2, Reeverb 2,
    Maximus, Gross Beat, ...) is undocumented. For those we return a raw dump so the bytes
    can be studied, plus a name-level mapping.
  * VST state blobs are plugin-private (often VST3 chunk or FXP). We report their size and
    never pretend to read them.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from nodaw_translator import compat as _compat  # noqa: F401
from nodaw_translator.mapping import MappingTable, default_table
from nodaw_translator.model import Mapping, PluginKind, PluginRef, Source
from nodaw_translator.parser import Warnings, _plugin_params, plugin_class, safe


class RawEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: int
    name: str | None = None
    size: int
    hex: str = Field(description="First 64 bytes of the event payload, hex encoded.")


class FstPreset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: Source
    fl_version: str | None = None
    plugin: PluginRef
    mapping: Mapping
    decoder: str = Field(description="'pyflp' when typed fields were read, 'raw' otherwise.")
    raw_events: list[RawEvent] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


def _raw_dump(events: Any) -> list[RawEvent]:
    out: list[RawEvent] = []
    for e in events:
        try:
            payload = bytes(e)
        except Exception:  # noqa: BLE001
            payload = b""
        eid = int(e.id)
        out.append(RawEvent(id=eid, name=getattr(e.id, "name", None), size=len(payload), hex=payload[:64].hex()))
    return out


def parse_fst(path: str | Path, table: MappingTable | None = None) -> FstPreset:
    p = Path(path)
    return parse_fst_bytes(p.read_bytes(), p.name, table)


def parse_fst_bytes(data: bytes, filename: str = "preset.fst", table: MappingTable | None = None) -> FstPreset:
    import tempfile

    import pyflp
    from pyflp.plugin import PluginID

    table = table or default_table()
    with tempfile.NamedTemporaryFile(suffix=".fst", delete=False) as tmp:
        tmp.write(data)
        tmp_path = Path(tmp.name)
    try:
        parsed = pyflp.parse(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    warnings = Warnings()
    notes: list[str] = []
    events = parsed.events
    internal = None
    try:
        internal = str(events.first(PluginID.InternalName).value).strip("\x00") or None
    except Exception:  # noqa: BLE001
        notes.append("No InternalName event. This may not be a plugin preset.")

    ref = PluginRef(internal_name=internal, kind=PluginKind.NATIVE if internal else PluginKind.UNKNOWN)
    decoder = "raw"
    raw: list[RawEvent] = []
    cls = plugin_class(internal)
    if cls is not None:
        try:
            model = cls(events.subtree(lambda e: e.id in (PluginID.Data, PluginID.Wrapper)))
        except Exception as exc:  # noqa: BLE001
            model = None
            notes.append(f"PyFLP could not build {cls.__name__}: {type(exc).__name__}")
        if model is not None and cls.__name__ == "VSTPlugin":
            ref.kind = PluginKind.VST
            ref.name = safe(model, "name", warnings, "vst")
            ref.vendor = safe(model, "vendor", warnings, "vst")
            ref.plugin_path = safe(model, "plugin_path", warnings, "vst")
            state = safe(model, "state", warnings, "vst")
            ref.state_bytes = len(state) if isinstance(state, (bytes, bytearray)) else None
            decoder = "pyflp"
            notes.append("VST header decoded. The state blob is plugin-private and kept opaque.")
        elif model is not None:
            ref.params = _plugin_params(model, warnings, internal or "plugin")
            ref.decoded = bool(ref.params)
            decoder = "pyflp" if ref.decoded else "raw"
    else:
        notes.append(
            f"PyFLP has no decoder for '{internal}'. Parameter layout is undocumented, raw events included for analysis."
        )
    if decoder == "raw":
        raw = _raw_dump(events)

    try:
        fl_version = str(parsed.version)
    except Exception:  # noqa: BLE001
        fl_version = None

    notes.extend(warnings)
    return FstPreset(
        source=Source(format="fst", filename=filename, sha256=hashlib.sha256(data).hexdigest(), parser="pyflp 2.2.1"),
        fl_version=fl_version,
        plugin=ref,
        mapping=table.map(ref),
        decoder=decoder,
        raw_events=raw,
        notes=notes,
    )
