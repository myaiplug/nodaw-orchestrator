"""Translator HTTP API (default port 8710). Used by the HUD recipe viewer and by agents."""

from __future__ import annotations

import os

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from nodaw_translator import __version__
from nodaw_translator.exporters import to_ardour, to_dsp_chain, to_soundcraft
from nodaw_translator.mapping import default_table
from nodaw_translator.model import json_schema

MAX_BYTES = 64 * 1024 * 1024

app = FastAPI(title="NoDAW Translator", version=__version__)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("NODAW_CORS", "http://localhost:3000,http://127.0.0.1:3000").split(","),
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _read(file: UploadFile, suffix: str) -> bytes:
    name = (file.filename or "").lower()
    if not name.endswith(suffix):
        raise HTTPException(400, f"expected a {suffix} file")
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "file too large")
    if not data.startswith(b"FLhd"):
        raise HTTPException(422, "not an FL Studio file (missing FLhd header)")
    return data


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "service": "translator", "version": __version__}


@app.post("/api/translate")
async def translate(file: UploadFile = File(...)) -> dict:
    from nodaw_translator.parser import parse_flp_bytes

    data = await _read(file, ".flp")
    try:
        recipe = parse_flp_bytes(data, file.filename or "upload.flp")
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"parse failed: {type(exc).__name__}: {exc}") from exc
    return {
        "recipe": recipe.model_dump(mode="json", exclude_none=True),
        "summary": recipe.summary(),
        "exports": {"soundcraft": to_soundcraft(recipe), "ardour": to_ardour(recipe), "dsp_chain": to_dsp_chain(recipe)},
    }


@app.post("/api/fst")
async def fst(file: UploadFile = File(...)) -> dict:
    from nodaw_translator.fst import parse_fst_bytes

    data = await _read(file, ".fst")
    try:
        return parse_fst_bytes(data, file.filename or "preset.fst").model_dump(mode="json", exclude_none=True)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(422, f"parse failed: {type(exc).__name__}: {exc}") from exc


@app.get("/api/mappings")
def mappings() -> dict:
    t = default_table()
    return {"plugins": list(t.plugins.values()), "vst": t.vst}


@app.get("/api/schema")
def schema() -> dict:
    return json_schema()


def run() -> None:
    import uvicorn

    uvicorn.run(app, host=os.environ.get("NODAW_HOST", "127.0.0.1"), port=int(os.environ.get("NODAW_TRANSLATOR_PORT", "8710")))
