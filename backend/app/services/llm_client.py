"""Thin, provider-agnostic LLM client: explicit timeout, bounded retries, strict JSON parsing.

The client only returns a parsed JSON object. Callers MUST validate it with Pydantic;
nothing in here trusts the model's output.
"""
import json
import re
import time
from typing import Callable, Protocol

import httpx

from app.config import Settings


class LLMError(Exception):
    """Any provider failure: network, timeout, HTTP error, or unparseable output."""

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind


class LLMClient(Protocol):
    provider: str
    model: str

    def complete_json(self, system: str, user: str, max_tokens: int = 1000) -> dict: ...


def extract_json_object(text: str) -> dict:
    """Parse a JSON object, tolerating markdown fences or leading prose."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise LLMError("invalid_json", "no JSON object in response")
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError as e:
            raise LLMError("invalid_json", str(e))
    if not isinstance(data, dict):
        raise LLMError("invalid_json", "top-level value is not an object")
    return data


RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504, 529}
MAX_RESPONSE_BYTES = 200_000


class HttpLLMClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.provider = settings.llm_provider
        self.model = settings.llm_model or (
            "gpt-4o-mini" if self.provider == "openai" else "claude-haiku-4-5")
        self.api_key = settings.llm_api_key
        self.base_url = settings.llm_base_url.rstrip("/")
        self.max_retries = settings.llm_max_retries
        self.sleep = sleep
        self.http = httpx.Client(timeout=settings.llm_timeout_seconds, transport=transport)

    def _request(self, system: str, user: str, max_tokens: int) -> tuple[str, dict, dict]:
        if self.provider == "openai":
            url = (self.base_url or "https://api.openai.com/v1") + "/chat/completions"
            headers = {"Authorization": f"Bearer {self.api_key}"}
            body = {"model": self.model, "temperature": 0, "max_tokens": max_tokens,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "system", "content": system},
                                 {"role": "user", "content": user}]}
        else:
            url = (self.base_url or "https://api.anthropic.com") + "/v1/messages"
            headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
            body = {"model": self.model, "temperature": 0, "max_tokens": max_tokens, "system": system,
                    "messages": [{"role": "user", "content": user}]}
        return url, headers, body

    def _extract_text(self, payload: dict) -> str:
        try:
            if self.provider == "openai":
                return payload["choices"][0]["message"]["content"]
            return "".join(b.get("text", "") for b in payload["content"] if b.get("type") == "text")
        except (KeyError, IndexError, TypeError):
            raise LLMError("invalid_response", "unexpected provider payload shape")

    def complete_json(self, system: str, user: str, max_tokens: int = 1000) -> dict:
        url, headers, body = self._request(system, user, max_tokens)
        last: LLMError | None = None
        for attempt in range(self.max_retries + 1):
            if attempt:
                self.sleep(min(0.5 * 2 ** (attempt - 1), 4.0))  # bounded exponential backoff
            try:
                resp = self.http.post(url, headers=headers, json=body)
            except httpx.TimeoutException:
                last = LLMError("timeout")
                continue
            except httpx.TransportError as e:
                last = LLMError("network", type(e).__name__)
                continue
            if resp.status_code in RETRYABLE_STATUS:
                last = LLMError("provider_unavailable", f"HTTP {resp.status_code}")
                continue
            if resp.status_code >= 400:
                raise LLMError("provider_rejected", f"HTTP {resp.status_code}")  # do not retry 4xx
            if len(resp.content) > MAX_RESPONSE_BYTES:
                raise LLMError("invalid_response", "response too large")
            try:
                payload = resp.json()
            except ValueError:
                raise LLMError("invalid_response", "non-JSON HTTP body")
            return extract_json_object(self._extract_text(payload))
        raise last or LLMError("unknown")


def get_llm_client(settings: Settings) -> LLMClient | None:
    if settings.llm_provider == "none" or not settings.llm_api_key:
        return None
    return HttpLLMClient(settings)
