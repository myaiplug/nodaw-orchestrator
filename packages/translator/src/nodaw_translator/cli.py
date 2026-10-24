"""nodaw-translate: FL Studio project and preset translator.

    nodaw-translate project.flp -o recipe.json [--ardour out/] [--soundcraft sc.json] [--dsp chain.json]
    nodaw-translate fst preset.fst [-o preset.json]
    nodaw-translate schema [-o recipe.schema.json]
    nodaw-translate lv2-check [recipe.json]
    nodaw-translate demo-flp out.flp
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from nodaw_translator import __version__

SUBCOMMANDS = {"translate", "fst", "schema", "lv2-check", "demo-flp"}


def _write(data: Any, out: str | None) -> None:
    text = data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False)
    if out in (None, "-"):
        sys.stdout.write(text + ("\n" if not text.endswith("\n") else ""))
    else:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text + ("\n" if not text.endswith("\n") else ""), encoding="utf-8")


def cmd_translate(a: argparse.Namespace) -> int:
    from nodaw_translator.exporters import to_ardour, to_dsp_chain, to_soundcraft
    from nodaw_translator.mapping import MappingTable
    from nodaw_translator.parser import parse_flp

    table = MappingTable.load(a.mapping) if a.mapping else None
    recipe = parse_flp(a.project, table=table)
    _write(recipe.model_dump(mode="json", exclude_none=True), a.output)
    if a.ardour:
        out = Path(a.ardour)
        out.mkdir(parents=True, exist_ok=True)
        ard = to_ardour(recipe)
        (out / "session.lua").write_text(ard["lua"], encoding="utf-8")
        _write({k: v for k, v in ard.items() if k != "lua"}, str(out / "osc.json"))
    if a.soundcraft:
        sc = to_soundcraft(recipe)
        _write({k: v for k, v in sc.items() if k != "ndjson"}, a.soundcraft)
        Path(a.soundcraft).with_suffix(".ndjson").write_text(sc["ndjson"] + "\n", encoding="utf-8")
    if a.dsp:
        _write(to_dsp_chain(recipe), a.dsp)
    s = recipe.summary()
    print(
        f"{s['title'] or Path(a.project).name}: {s['tempo']} BPM, {s['channels']} channels, "
        f"{s['inserts_used']} inserts, {s['plugin_slots']} plugins {s['confidence']}, {s['warnings']} warnings",
        file=sys.stderr,
    )
    return 0


def cmd_fst(a: argparse.Namespace) -> int:
    from nodaw_translator.fst import parse_fst

    _write(parse_fst(a.preset).model_dump(mode="json", exclude_none=True), a.output)
    return 0


def cmd_schema(a: argparse.Namespace) -> int:
    from nodaw_translator.model import json_schema

    _write(json_schema(), a.output)
    return 0


def cmd_lv2_check(a: argparse.Namespace) -> int:
    """List which mapped LV2 URIs are installed, using lv2ls from lilv-utils."""
    from nodaw_translator.mapping import default_table

    uris: set[str] = set()
    if a.recipe:
        data = json.loads(Path(a.recipe).read_text("utf-8"))
        for ins in data.get("mixer", []):
            for slot in ins.get("slots", []):
                for t in (slot.get("mapping") or {}).get("targets", []):
                    if t.get("engine") in ("lv2", "ardour_builtin") and t.get("uri"):
                        uris.add(t["uri"])
    else:
        for entry in default_table().plugins.values():
            for t in entry.get("targets", []):
                if t.get("engine") in ("lv2", "ardour_builtin") and t.get("uri"):
                    uris.add(t["uri"])
    lv2ls = shutil.which("lv2ls")
    if lv2ls is None:
        print("lv2ls not found. Install lilv-utils (apt install lilv-utils, brew install lilv).", file=sys.stderr)
        for u in sorted(uris):
            print(f"?  {u}")
        return 2
    installed = set(subprocess.run([lv2ls], capture_output=True, text=True, check=False).stdout.split())
    missing = 0
    for u in sorted(uris):
        ok = u in installed or u.startswith("urn:ardour:")
        missing += 0 if ok else 1
        print(f"{'ok' if ok else '--'} {u}{'  (ships with Ardour)' if u.startswith('urn:ardour:') else ''}")
    print(f"{len(uris) - missing}/{len(uris)} available", file=sys.stderr)
    return 0


def cmd_demo(a: argparse.Namespace) -> int:
    from nodaw_translator.testing.flpbuilder import demo_project

    print(demo_project().write(a.output))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="nodaw-translate", description="FL Studio .flp/.fst to neutral recipe and engine exports.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    t = sub.add_parser("translate", help="Translate a .flp project (default)")
    t.add_argument("project")
    t.add_argument("-o", "--output", help="Recipe JSON path (default: stdout)")
    t.add_argument("--ardour", metavar="DIR", help="Write session.lua and osc.json into DIR")
    t.add_argument("--soundcraft", metavar="FILE", help="Write SoundCraft batch JSON (plus .ndjson)")
    t.add_argument("--dsp", metavar="FILE", help="Write the generic DSP chain JSON")
    t.add_argument("--mapping", metavar="YAML", help="Use a custom plugin mapping table")
    t.set_defaults(fn=cmd_translate)

    f = sub.add_parser("fst", help="Decode a .fst plugin preset")
    f.add_argument("preset")
    f.add_argument("-o", "--output")
    f.set_defaults(fn=cmd_fst)

    s = sub.add_parser("schema", help="Print the recipe JSON Schema")
    s.add_argument("-o", "--output")
    s.set_defaults(fn=cmd_schema)

    lv = sub.add_parser("lv2-check", help="Check which mapped LV2 plugins are installed")
    lv.add_argument("recipe", nargs="?")
    lv.set_defaults(fn=cmd_lv2_check)

    d = sub.add_parser("demo-flp", help="Write the synthetic demo project")
    d.add_argument("output")
    d.set_defaults(fn=cmd_demo)
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in SUBCOMMANDS and not argv[0].startswith("-"):
        argv.insert(0, "translate")
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
