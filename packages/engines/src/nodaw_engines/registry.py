"""Build engine adapters from config. Unknown or disabled engines are skipped, never guessed."""

from __future__ import annotations

from typing import Any

from nodaw_engines.base import EngineAdapter


def build_engines(config: dict[str, Any] | None = None, dry_run: bool = False) -> dict[str, EngineAdapter]:
    """config maps engine id to options, for example {"soundcraft": {"port": 7979}, "muser": {}}.

    In dry run only the mock engine is built, so nothing touches a real DAW.
    """
    from nodaw_engines.mock import MockEngine

    config = dict(config or {})
    if dry_run:
        return {"mock": MockEngine(**config.get("mock", {}))}
    factories = {
        "soundcraft": ("nodaw_engines.soundcraft", "SoundCraftAdapter"),
        "aidaw": ("nodaw_engines.aidaw", "AiDawAdapter"),
        "ardour": ("nodaw_engines.ardour", "ArdourAdapter"),
        "lmms": ("nodaw_engines.lmms", "LmmsAdapter"),
        "muser": ("nodaw_engines.muser", "MuserAdapter"),
        "mock": ("nodaw_engines.mock", "MockEngine"),
    }
    out: dict[str, EngineAdapter] = {}
    for eid, opts in config.items():
        if eid not in factories or opts is False:
            continue
        mod, cls = factories[eid]
        module = __import__(mod, fromlist=[cls])
        out[eid] = getattr(module, cls)(**(opts or {}))
    return out
