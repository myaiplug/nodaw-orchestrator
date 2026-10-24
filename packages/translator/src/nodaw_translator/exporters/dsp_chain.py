"""Engine-neutral DSP chain: one ordered list of processing steps per mixer strip."""

from __future__ import annotations

from typing import Any

from nodaw_translator.model import Recipe


def to_dsp_chain(recipe: Recipe) -> dict[str, Any]:
    strips = []
    for ins in recipe.mixer:
        chain = []
        for slot in ins.slots:
            m = slot.mapping
            chain.append(
                {
                    "slot": slot.index,
                    "fl_plugin": m.fl_plugin if m else slot.plugin.internal_name,
                    "confidence": m.confidence.value if m else "unmapped",
                    "enabled": slot.enabled,
                    "mix": slot.mix,
                    "steps": [s.model_dump(mode="json", exclude_none=True) for s in (m.chain if m else [])],
                    "targets": [t.model_dump(mode="json", exclude_none=True) for t in (m.targets if m else [])],
                    "caveats": m.caveats if m else [],
                }
            )
        strips.append(
            {
                "insert": ins.index,
                "name": ins.name,
                "gain_db": ins.gain_db.value if ins.gain_db else None,
                "pan": ins.pan.value if ins.pan else None,
                "enabled": ins.enabled,
                "routes_to": ins.routes_to,
                "chain": chain,
            }
        )
    return {
        "format": "nodaw.dsp-chain",
        "version": "1.0",
        "tempo": recipe.project.tempo,
        "strips": strips,
    }
