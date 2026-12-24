"""LanguageModel on top of the Ollama API."""

import asyncio
import json
from collections.abc import AsyncGenerator, Sequence
from typing import Any

import httpx

from agora.application.ports import Chunk, ModelError, ModelInfo, Prompt

# Reading waits a long time because the first request may have to load the model.
TIMEOUT = httpx.Timeout(10, read=300)


class OllamaModel:
    def __init__(self, client: httpx.AsyncClient, url: str, name: str, context_tokens: int) -> None:
        self._client = client
        self._url = url
        self._name = name
        self._context_tokens = context_tokens

    @property
    def name(self) -> str:
        return self._name

    async def installed(self) -> Sequence[ModelInfo]:
        models = (await self._request("GET", "/api/tags"))["models"]
        kinds = await asyncio.gather(*(self._capabilities(m["name"]) for m in models))
        return [
            ModelInfo(m["name"], m["size"])
            for m, kind in sorted(
                zip(models, kinds, strict=True), key=lambda pair: str(pair[0]["name"]).lower()
            )
            if "completion" in kind  # leaves out those that only make embeddings
        ]

    async def _capabilities(self, name: str) -> Sequence[str]:
        details = await self._request("POST", "/api/show", {"model": name})
        return details.get("capabilities") or ["completion"]  # older versions do not say

    async def _request(self, method: str, path: str, body: object = None) -> dict[str, Any]:
        try:
            response = await self._client.request(method, self._url + path, json=body, timeout=10)
        except httpx.HTTPError as error:
            raise self._unreachable(error) from error
        if response.is_error:
            raise ModelError("Ollama rejected the request: {error}", error=_error_text(response))
        data: dict[str, Any] = response.json()
        return data

    def _unreachable(self, error: httpx.HTTPError) -> ModelError:
        return ModelError(
            "Could not reach Ollama at {url} ({error}). Trying again.",
            url=self._url,
            error=type(error).__name__,
        )

    async def stream(self, prompt: Prompt) -> AsyncGenerator[Chunk, None]:
        request = self._client.stream(
            "POST", f"{self._url}/api/chat", json=self._body(prompt), timeout=TIMEOUT
        )
        try:
            async with request as response:
                if response.is_error:
                    await response.aread()
                    raise ModelError(
                        "Ollama rejected the request: {error}", error=_error_text(response)
                    )
                async for line in response.aiter_lines():
                    if line:
                        yield _chunk(json.loads(line))
        except httpx.HTTPError as error:
            raise self._unreachable(error) from error

    def _body(self, prompt: Prompt) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": prompt.model or self._name,
            # With reasoning on, this model goes back to refusing adult themes, and it is slower.
            "think": False,
            "stream": True,
            "messages": [
                {"role": "system", "content": prompt.system},
                {"role": "user", "content": prompt.user},
            ],
            "options": {
                "num_ctx": self._context_tokens,
                "num_predict": prompt.max_tokens,
                "temperature": prompt.temperature,
                "top_p": 0.95,
                "top_k": 64,
            },
        }
        if prompt.json_schema:
            body["format"] = prompt.json_schema
        return body


def _chunk(data: dict[str, Any]) -> Chunk:
    if "error" in data:
        raise ModelError("Ollama failed: {error}", error=data["error"])
    speed = None
    if data.get("done") and data.get("eval_duration"):
        speed = data["eval_count"] / data["eval_duration"] * 1e9
    text = data.get("message", {}).get("content", "")
    return Chunk(text, speed)


def _error_text(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"])
    except (ValueError, KeyError, TypeError):
        return f"HTTP {response.status_code}"
