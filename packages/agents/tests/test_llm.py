import json

import httpx
import pytest

from nodaw_agents.llm import LLMError, OllamaLLM, build_llm, parse_json
from nodaw_agents.roles import ROLES


async def test_ollama_openai_compatible_request():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "qwen2.5:14b-instruct"}]})
        seen.update(json.loads(req.content))
        content = '```json\n{"title":"X","genre":"house","bpm":124,"key":"A minor","duration_s":60}\n```'
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    llm = OllamaLLM(model="qwen2.5:14b-instruct", base_url="http://127.0.0.1:11434/v1",
                    client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert (await llm.health())["available"]
    d = await llm.decide(ROLES["producer"], {"idea": "house"})
    assert d["bpm"] == 124
    assert seen["model"] == "qwen2.5:14b-instruct" and seen["response_format"] == {"type": "json_object"}
    assert seen["messages"][0]["role"] == "system" and "Output contract" in seen["messages"][0]["content"]


async def test_ollama_down_raises_llm_error():
    def handler(req):
        raise httpx.ConnectError("refused")

    llm = OllamaLLM(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(LLMError):
        await llm.decide(ROLES["qa"], {})
    assert not (await llm.health())["available"]


def test_parse_json_and_factory(monkeypatch):
    with pytest.raises(LLMError):
        parse_json("no json here")
    assert parse_json('sure! {"a": 1}') == {"a": 1}
    monkeypatch.setenv("NODAW_LLM_MODEL", "llama3.1:8b")
    assert build_llm("ollama").name == "ollama:llama3.1:8b"
    assert build_llm("mock").name == "mock"
