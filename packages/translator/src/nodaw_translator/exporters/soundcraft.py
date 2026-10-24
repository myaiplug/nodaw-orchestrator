"""SoundCraft batch export.

Commands and parameter ids were read from storytold/soundcraft (commit ef646cf,
crates/protocol and crates/dsp/src/plugins). Every command is undoable on the engine via
``edit.undo``. Output shapes:

* ``commands``: ``[{"command": "mix.volume", "params": {...}}, ...]``
* ``ndjson``:   one ``engine.execute`` request per line for the TCP control port
* ``cli_args``: ``--cmd 'name=json'`` arguments for ``soundcraft-cli run``
"""

from __future__ import annotations

import json
import shlex
from typing import Any

from nodaw_translator.exporters.common import master, pick_target, slot_label, track_inserts, values
from nodaw_translator.model import Recipe

MASTER = "Master"
MAX_SLOTS = 10


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def to_soundcraft(recipe: Recipe) -> dict[str, Any]:
    cmds: list[dict[str, Any]] = []
    skipped: list[str] = []

    def add(command: str, **params: Any) -> None:
        cmds.append({"command": command, "params": params})

    if recipe.project.tempo:
        add("event.tempo", bpm=round(recipe.project.tempo, 3))

    strips = [(ins, ins.name) for ins in track_inserts(recipe)]
    for ins, name in strips:
        add("track.new", kind="audio", format="stereo", name=name)
    m = master(recipe)
    if m is not None:
        strips.append((m, MASTER))

    for ins, name in strips:
        if ins.gain_db is not None:
            add("mix.volume", tracks=[name], db=_clamp(float(ins.gain_db.value), -144.0, 12.0))
        if ins.pan is not None and ins.pan.value:
            add("mix.pan", tracks=[name], pan=_clamp(float(ins.pan.value), -1.0, 1.0))
        if ins.enabled is False:
            add("mix.mute", tracks=[name], value=True)
        slot_no = 0
        for slot in ins.slots:
            target = pick_target(slot, ("soundcraft",))
            if target is None:
                if slot.mapping is not None and slot.mapping.chain:
                    skipped.append(f"{slot_label(ins, slot)}: no SoundCraft built-in")
                continue
            if slot_no >= MAX_SLOTS:
                skipped.append(f"{slot_label(ins, slot)}: all {MAX_SLOTS} SoundCraft slots used")
                continue
            add("mix.insert", track=name, slot=slot_no, plugin=target.plugin, params=values(target.params))
            if slot.enabled is False:
                add("mix.insert_bypass", track=name, slot=slot_no, value=True)
            slot_no += 1
            # Chains that end in a limiter get SoundCraft's maximizer as a ceiling stage.
            has_limiter = any(s.type == "limiter" for s in slot.mapping.chain[1:]) if slot.mapping else False
            if has_limiter and target.plugin != "maximizer" and slot_no < MAX_SLOTS:
                lim = next(s for s in slot.mapping.chain if s.type == "limiter")
                ceiling = lim.params.get("ceiling_db")
                add("mix.insert", track=name, slot=slot_no, plugin="maximizer", params={"ceiling": ceiling.value if ceiling else -0.3})
                slot_no += 1

    ndjson = "\n".join(
        json.dumps({"id": i + 1, "method": "engine.execute", "params": {"command": c["command"], "params": c["params"]}}, separators=(",", ":"))
        for i, c in enumerate(cmds)
    )
    cli_args = [f"--cmd {shlex.quote(c['command'] + '=' + json.dumps(c['params'], separators=(',', ':')))}" for c in cmds]
    return {
        "engine": "soundcraft",
        "verified_against": "storytold/soundcraft@ef646cf protocol and plugin sources",
        "notes": [
            "The master strip is addressed by the name 'Master'. Confirm with project.get on your build.",
            "Run with: soundcraft-cli run --demo $(cat cli_args.txt) --bounce mix.wav, or stream ndjson to the control port.",
        ],
        "commands": cmds,
        "ndjson": ndjson,
        "cli_args": cli_args,
        "skipped": skipped,
    }
