"""Data-driven mapping from FL plugins to neutral DSP chains and open-source targets.

The table lives in ``data/plugin_map.yaml``. This module only knows how to read it,
apply the small set of named parameter transforms, and run procedural recipes for the
few plugins whose character is recreated rather than translated (Soundgoodizer).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from nodaw_translator.model import (
    Confidence,
    DspStep,
    Mapping,
    Param,
    PluginKind,
    PluginRef,
    Target,
    ValueSource,
)

# --------------------------------------------------------------------------- transforms


def _scale(v: float, k: float = 1.0, offset: float = 0.0) -> float:
    return round(v * k + offset, 4)


def _ratio_db(v: float, ref: float) -> float:
    if v <= 0:
        return -144.0
    return round(20.0 * math.log10(v / ref), 2)


def _pan(v: float, ref: float) -> float:
    return round(max(-1.0, min(1.0, v / ref)), 4)


TRANSFORMS: dict[str, Any] = {
    "scale": _scale,
    "ratio_db": _ratio_db,
    "pan": _pan,
    "copy": lambda v: v,
    "bool": lambda v: bool(v),
    "enum": lambda v, values: values.get(v, v),
}


def apply_transform(fn: str, value: Any, args: dict[str, Any] | None = None) -> Any:
    if fn not in TRANSFORMS:
        raise ValueError(f"unknown transform '{fn}'")
    if fn in ("scale", "ratio_db", "pan") and not isinstance(value, (int, float)):
        raise TypeError(f"transform '{fn}' needs a number, got {type(value).__name__}")
    return TRANSFORMS[fn](value, **(args or {}))


# --------------------------------------------------------------------------- procedural recipes


def soundgoodizer_recipe(mode: str | None, amount: int | None) -> tuple[list[DspStep], dict[str, Param], list[str]]:
    """Recreate Soundgoodizer's character as multiband compression plus a ceiling.

    ``amount`` (0..1000, default 600, logarithmic per PyFLP) is turned into a 0..1
    intensity. Mode shapes the band balance. These curves are starting points chosen by
    ear for a translation workflow. They are not measurements of the FL plugin.
    """
    notes: list[str] = []
    if mode not in {"A", "B", "C", "D"}:
        notes.append("Mode not decoded, assuming A.")
        mode = "A"
    if amount is None:
        notes.append("Amount not decoded, assuming the FL default of 600.")
        amount = 600
    intensity = max(0.0, min(1.0, amount / 1000.0)) ** 0.75

    # Per-mode tilt: (low, mid, high) threshold offsets in dB and makeup tilt.
    tilt = {
        "A": ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), 1.0),
        "B": ((-2.0, 0.0, 1.0), (0.5, 0.0, 1.5), 1.1),
        "C": ((1.0, -1.0, -3.0), (1.5, 0.5, -0.5), 1.15),
        "D": ((-3.0, -3.0, -3.0), (1.0, 1.0, 1.0), 1.35),
    }[mode]
    (t_lo, t_mid, t_hi), (m_lo, m_mid, m_hi), drive = tilt
    base_thr = -6.0 - 22.0 * intensity * drive
    ratio = round(1.5 + 3.5 * intensity * drive, 2)

    def band(name: str, lo: float | None, hi: float | None, toff: float, moff: float, atk: float, rel: float) -> dict[str, Param]:
        d = ValueSource.DERIVED
        p: dict[str, Param] = {
            f"{name}_threshold": Param(value=round(base_thr + toff, 2), unit="dB", source=d),
            f"{name}_ratio": Param(value=ratio, unit="ratio", source=d),
            f"{name}_attack": Param(value=atk, unit="ms", source=d),
            f"{name}_release": Param(value=rel, unit="ms", source=d),
            f"{name}_makeup": Param(value=round(abs(base_thr) * 0.35 * intensity + moff, 2), unit="dB", source=d),
        }
        if lo is not None:
            p[f"{name}_low_hz"] = Param(value=lo, unit="Hz", source=d)
        if hi is not None:
            p[f"{name}_high_hz"] = Param(value=hi, unit="Hz", source=d)
        return p

    mb_params: dict[str, Param] = {}
    mb_params.update(band("low", None, 180.0, t_lo, m_lo, 30.0, 220.0))
    mb_params.update(band("mid", 180.0, 4200.0, t_mid, m_mid, 12.0, 140.0))
    mb_params.update(band("high", 4200.0, None, t_hi, m_hi, 4.0, 90.0))

    ceiling = Param(value=-0.3, unit="dB", source=ValueSource.DERIVED)
    chain = [
        DspStep(
            type="multiband_compressor",
            label=f"Soundgoodizer-style mode {mode}, intensity {intensity:.2f}",
            params=mb_params,
            note="Procedural approximation. Band settings are a by-ear recipe, not FL internals.",
        ),
        DspStep(type="limiter", label="Output ceiling", params={"ceiling_db": ceiling, "release_ms": Param(value=60, unit="ms", source=ValueSource.DERIVED)}),
    ]
    soundcraft_params = {
        "threshold": Param(value=round(base_thr, 2), unit="dB", source=ValueSource.DERIVED),
        "ratio": Param(value=ratio, unit="ratio", source=ValueSource.DERIVED),
        "attack": Param(value=10.0, unit="ms", source=ValueSource.DERIVED),
        "release": Param(value=140.0, unit="ms", source=ValueSource.DERIVED),
        "makeup": Param(value=round(abs(base_thr) * 0.35 * intensity, 2), unit="dB", source=ValueSource.DERIVED),
    }
    return chain, soundcraft_params, notes


PROCEDURES = {"soundgoodizer": soundgoodizer_recipe}

# --------------------------------------------------------------------------- table


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())


@dataclass
class MappingTable:
    plugins: dict[str, dict[str, Any]]
    index: dict[str, str]
    vst: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path | None = None) -> "MappingTable":
        if path is None:
            text = resources.files("nodaw_translator.data").joinpath("plugin_map.yaml").read_text("utf-8")
        else:
            text = Path(path).read_text("utf-8")
        data = yaml.safe_load(text)
        plugins: dict[str, dict[str, Any]] = {}
        index: dict[str, str] = {}
        for entry in data.get("plugins", []):
            pid = entry["id"]
            if pid in plugins:
                raise ValueError(f"duplicate mapping id {pid}")
            Confidence(entry["confidence"])  # validates
            plugins[pid] = entry
            for alias in entry["match"]:
                index[_norm(alias)] = pid
        return cls(plugins=plugins, index=index, vst=data.get("vst", []))

    def lookup(self, ref: PluginRef) -> tuple[str | None, dict[str, Any] | None, str | None]:
        """Return (mapping id, entry, matched-via) for a plugin reference."""
        if ref.kind == PluginKind.VST or (ref.internal_name or "").lower() == "fruity wrapper":
            candidates = [ref.name, ref.vendor and ref.name and f"{ref.vendor} {ref.name}"]
            for vst in self.vst:
                aliases = {_norm(a) for a in vst["match"]}
                for c in candidates:
                    if c and _norm(c) in aliases:
                        return vst["use"], self.plugins[vst["use"]], "vst"
            return None, None, None
        for candidate in (ref.internal_name, ref.name):
            if candidate and _norm(candidate) in self.index:
                pid = self.index[_norm(candidate)]
                return pid, self.plugins[pid], "native"
        return None, None, None

    def map(self, ref: PluginRef, tempo: float | None = None) -> Mapping:
        pid, entry, via = self.lookup(ref)
        display = ref.internal_name if ref.internal_name and ref.internal_name != "Fruity Wrapper" else ref.name
        if entry is None:
            caveat = (
                f"Third-party plugin '{ref.name}' ({ref.vendor or 'unknown vendor'}) is not in the VST alias table."
                if ref.kind == PluginKind.VST
                else f"No mapping for '{display}'."
            )
            return Mapping(fl_plugin=display, confidence=Confidence.UNMAPPED, caveats=[caveat])

        caveats = list(entry.get("caveats", []))
        confidence = Confidence(entry["confidence"])
        decoded = {k: p.value for k, p in ref.params.items()}

        if via == "vst":
            confidence = Confidence.NAME_ONLY if confidence != Confidence.UNMAPPED else confidence
            caveats = [f"Third-party plugin '{ref.name}' matched by name. VST state is opaque, so only the plugin family is carried over."]

        if entry.get("procedure"):
            fn = PROCEDURES[entry["procedure"]]
            chain, sc_params, notes = fn(decoded.get("mode"), decoded.get("amount"))
            caveats.extend(notes)
            targets = [self._target(t, decoded, caveats) for t in entry.get("targets", [])]
            for t in targets:
                if t.engine == "soundcraft" and not t.params:
                    t.params = sc_params
            return Mapping(fl_plugin=display, family=entry.get("family"), confidence=confidence, chain=chain, targets=targets, caveats=caveats)

        chain = [self._step(s, decoded, caveats) for s in entry.get("chain", [])]
        targets = [self._target(t, decoded, caveats) for t in entry.get("targets", [])]

        if entry.get("family") == "delay" and tempo:
            self._sync_delay(chain, targets, tempo)

        if entry.get("decoded_by_pyflp") and not ref.decoded and via == "native":
            confidence = Confidence.NAME_ONLY if confidence in (Confidence.EXACT, Confidence.APPROXIMATE) else confidence
            caveats.append("PyFLP can decode this plugin, but no parameter data was present in the file.")
        elif confidence == Confidence.NAME_ONLY and not ref.decoded and via == "native":
            caveats.append("Settings are not decoded for this plugin. Targets use neutral defaults, so dial in by ear.")

        return Mapping(fl_plugin=display, family=entry.get("family"), confidence=confidence, chain=chain, targets=targets, caveats=_dedupe(caveats))

    # -- helpers

    def _params(self, spec: dict[str, Any] | None, decoded: dict[str, Any], caveats: list[str]) -> dict[str, Param]:
        out: dict[str, Param] = {}
        for key, p in (spec or {}).items():
            if "from" in p:
                src = p["from"]
                if src not in decoded or decoded[src] is None:
                    continue
                try:
                    val = apply_transform(p.get("fn", "copy"), decoded[src], p.get("args"))
                except (TypeError, ValueError) as exc:
                    caveats.append(f"Could not transform '{src}': {exc}")
                    continue
                raw = decoded[src]
                out[key] = Param(
                    value=val,
                    unit=p.get("unit"),
                    source=ValueSource.DECODED if p.get("fn", "copy") in ("copy", "bool") else ValueSource.DERIVED,
                    raw=raw if raw != val and isinstance(raw, (int, float, str)) else None,
                )
            else:
                out[key] = Param(value=p.get("value"), unit=p.get("unit"), source=ValueSource(p.get("source", "default")))
        return out

    def _step(self, s: dict[str, Any], decoded: dict[str, Any], caveats: list[str]) -> DspStep:
        return DspStep(type=s["type"], label=s.get("label"), params=self._params(s.get("params"), decoded, caveats), note=s.get("note"))

    def _target(self, t: dict[str, Any], decoded: dict[str, Any], caveats: list[str]) -> Target:
        return Target(
            engine=t["engine"], plugin=t["plugin"], uri=t.get("uri"), params=self._params(t.get("params"), decoded, caveats), note=t.get("note")
        )

    @staticmethod
    def _sync_delay(chain: list[DspStep], targets: list[Target], tempo: float) -> None:
        dotted_eighth = round(60000.0 / tempo * 0.75, 2)
        for params in [s.params for s in chain] + [t.params for t in targets]:
            p = params.get("time")
            if p is not None and p.source == ValueSource.DEFAULT:
                params["time"] = Param(value=dotted_eighth, unit="ms", source=ValueSource.DERIVED)


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    return [x for x in items if not (x in seen or seen.add(x))]


@lru_cache(maxsize=1)
def default_table() -> MappingTable:
    return MappingTable.load()
