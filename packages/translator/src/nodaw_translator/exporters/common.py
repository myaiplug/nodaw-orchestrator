from __future__ import annotations

from typing import Iterable

from nodaw_translator.model import Insert, Param, Recipe, Slot, Target

ENGINE_PREFERENCE = {
    "ardour": ("ardour_builtin", "lv2"),
    "soundcraft": ("soundcraft",),
}


def pick_target(slot: Slot, engines: Iterable[str]) -> Target | None:
    if slot.mapping is None:
        return None
    for engine in engines:
        for t in slot.mapping.targets:
            if t.engine == engine and (engine == "soundcraft" or t.uri):
                return t
    return None


def track_inserts(recipe: Recipe) -> list[Insert]:
    """Inserts that become tracks/buses on the target (everything but the master)."""
    return [i for i in recipe.mixer if i.index != 0]


def master(recipe: Recipe) -> Insert | None:
    return next((i for i in recipe.mixer if i.index == 0), None)


def values(params: dict[str, Param]) -> dict[str, float | int | str | bool]:
    return {k: p.value for k, p in params.items() if p.value is not None}


def slot_label(ins: Insert, slot: Slot) -> str:
    name = slot.plugin.name or slot.plugin.internal_name or "plugin"
    return f"{ins.name} / slot {slot.index + 1}: {name}"
