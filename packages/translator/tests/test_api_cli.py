import json

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from nodaw_translator.api import app  # noqa: E402
from nodaw_translator.cli import main  # noqa: E402
from nodaw_translator.testing.flpbuilder import build_fst, soundgoodizer  # noqa: E402

client = TestClient(app)


def test_health():
    assert client.get("/api/health").json()["ok"] is True


def test_translate(demo_flp):
    r = client.post("/api/translate", files={"file": ("demo.flp", demo_flp.read_bytes())})
    assert r.status_code == 200
    body = r.json()
    assert body["summary"]["tempo"] == 142.0
    assert set(body["exports"]) == {"soundcraft", "ardour", "dsp_chain"}


def test_translate_rejects_bad_files():
    assert client.post("/api/translate", files={"file": ("x.wav", b"RIFF")}).status_code == 400
    assert client.post("/api/translate", files={"file": ("x.flp", b"RIFF....")}).status_code == 422


def test_fst_endpoint():
    r = client.post("/api/fst", files={"file": ("sg.fst", build_fst(soundgoodizer()))})
    assert r.json()["plugin"]["internal_name"] == "Soundgoodizer"


def test_mappings_and_schema():
    assert len(client.get("/api/mappings").json()["plugins"]) >= 25
    assert "properties" in client.get("/api/schema").json()


def test_cli_translate(demo_flp, tmp_path):
    out = tmp_path / "recipe.json"
    assert main([str(demo_flp), "-o", str(out), "--ardour", str(tmp_path / "ard"), "--soundcraft", str(tmp_path / "sc.json"), "--dsp", str(tmp_path / "dsp.json")]) == 0
    assert json.loads(out.read_text())["project"]["tempo"] == 142.0
    assert (tmp_path / "ard" / "session.lua").exists()
    assert (tmp_path / "sc.ndjson").read_text().startswith('{"id":1')


def test_cli_misc(tmp_path, capsys):
    assert main(["schema", "-o", str(tmp_path / "s.json")]) == 0
    assert main(["demo-flp", str(tmp_path / "d.flp")]) == 0
    assert main(["missing.flp"]) == 1
