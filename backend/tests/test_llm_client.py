"""Provider boundary: exercised with httpx.MockTransport so the real client code path runs."""
import json

import httpx
import pytest

from app.config import Settings
from app.services.llm_client import HttpLLMClient, LLMError, extract_json_object, get_llm_client


def make(provider="openai", handler=None, retries=2, **kw):
    sleeps: list[float] = []
    s = Settings(llm_provider=provider, llm_api_key="k", llm_max_retries=retries, **kw)
    return HttpLLMClient(s, httpx.MockTransport(handler), sleep=sleeps.append), sleeps


def openai_body(text):
    return {"choices": [{"message": {"content": text}}]}


def test_openai_success_and_request_shape():
    seen = {}

    def handler(req):
        seen["body"], seen["auth"] = json.loads(req.content), req.headers["authorization"]
        return httpx.Response(200, json=openai_body('{"ok": 1}'))

    c, _ = make(handler=handler)
    assert c.complete_json("sys", "usr") == {"ok": 1}
    assert seen["auth"] == "Bearer k" and seen["body"]["temperature"] == 0
    assert seen["body"]["messages"][0] == {"role": "system", "content": "sys"}


def test_anthropic_success_with_fenced_json():
    def handler(req):
        assert req.headers["x-api-key"] == "k" and req.url.path == "/v1/messages"
        return httpx.Response(200, json={"content": [{"type": "text", "text": '```json\n{"a": 2}\n```'}]})

    c, _ = make("anthropic", handler)
    assert c.complete_json("s", "u") == {"a": 2}


def test_retries_transient_errors_then_succeeds():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, json=openai_body("{}"))

    c, sleeps = make(handler=handler)
    assert c.complete_json("s", "u") == {} and calls["n"] == 3
    assert sleeps == [0.5, 1.0]  # bounded exponential backoff


def test_retries_are_bounded():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429)

    c, _ = make(handler=handler, retries=2)
    with pytest.raises(LLMError) as e:
        c.complete_json("s", "u")
    assert calls["n"] == 3 and e.value.kind == "provider_unavailable"


def test_client_errors_are_not_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(401)

    c, _ = make(handler=handler)
    with pytest.raises(LLMError) as e:
        c.complete_json("s", "u")
    assert calls["n"] == 1 and e.value.kind == "provider_rejected"


def test_timeout_maps_to_llm_error():
    def handler(req):
        raise httpx.ReadTimeout("slow")

    c, _ = make(handler=handler, retries=1)
    with pytest.raises(LLMError) as e:
        c.complete_json("s", "u")
    assert e.value.kind == "timeout"


def test_network_error_maps_to_llm_error():
    def handler(req):
        raise httpx.ConnectError("down")

    c, _ = make(handler=handler, retries=0)
    with pytest.raises(LLMError) as e:
        c.complete_json("s", "u")
    assert e.value.kind == "network"


@pytest.mark.parametrize("text", ["not json at all", "[1, 2, 3]", "", "{broken"])
def test_invalid_model_output_raises(text):
    c, _ = make(handler=lambda r: httpx.Response(200, json=openai_body(text)))
    with pytest.raises(LLMError) as e:
        c.complete_json("s", "u")
    assert e.value.kind == "invalid_json"


def test_unexpected_payload_shape_and_non_json_body():
    c, _ = make(handler=lambda r: httpx.Response(200, json={"weird": True}))
    with pytest.raises(LLMError) as e:
        c.complete_json("s", "u")
    assert e.value.kind == "invalid_response"
    c, _ = make(handler=lambda r: httpx.Response(200, content=b"<html>"))
    with pytest.raises(LLMError):
        c.complete_json("s", "u")


def test_extract_json_tolerates_leading_prose():
    assert extract_json_object('Sure! {"x": 1} hope that helps') == {"x": 1}


def test_client_disabled_without_key_or_provider():
    assert get_llm_client(Settings(llm_provider="none")) is None
    assert get_llm_client(Settings(llm_provider="openai", llm_api_key="")) is None
    assert get_llm_client(Settings(llm_provider="openai", llm_api_key="k")) is not None
