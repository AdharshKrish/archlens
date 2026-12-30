"""AsyncOpenAI wrapper targeting agy-gateway and optional Ollama embeddings."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator
from typing import Any, TypeVar

import httpx
from openai import APIStatusError, AsyncOpenAI, BadRequestError
from pydantic import BaseModel, ValidationError

from app.config import settings

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)
_TOOL_UNSUPPORTED_HINTS = (
    "tool",
    "function",
    "unsupported",
    "not supported",
    "does not support",
    "unknown parameter",
)


class ToolsUnsupportedError(RuntimeError):
    """Raised when the upstream agy-gateway model rejects OpenAI tool calling."""


class GatewayError(RuntimeError):
    """Raised when agy-gateway returns an unrecoverable error or is unreachable."""


def _strip_code_fences(raw_text: str) -> str:
    """Extract JSON payload from optional markdown code fences."""
    cleaned = raw_text.strip()
    match = _CODE_FENCE_RE.match(cleaned)
    if match:
        return match.group(1).strip()
    first_brace = cleaned.find("{")
    first_bracket = cleaned.find("[")
    candidates = [idx for idx in (first_brace, first_bracket) if idx != -1]
    if candidates:
        start = min(candidates)
        end_char = "}" if cleaned[start] == "{" else "]"
        end = cleaned.rfind(end_char)
        if end > start:
            return cleaned[start : end + 1]
    return cleaned


class AgyGatewayClient:
    """Client for agy-gateway's OpenAI-compatible /v1/chat/completions endpoint."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        streaming: bool | None = None,
        timeout: float = 90.0,
    ) -> None:
        self.base_url = (base_url or settings.AGY_GATEWAY_URL).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.AGY_GATEWAY_API_KEY
        self.model = model or settings.AGY_MODEL
        self.streaming = settings.AGY_STREAMING if streaming is None else streaming
        self.timeout = timeout
        self._client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key or "local",
            timeout=timeout,
            max_retries=1,
        )

    @property
    def is_configured(self) -> bool:
        """Return True when a gateway URL and model name are configured."""
        return bool(self.base_url and self.model)

    async def check_health(self, timeout: float = 2.0) -> bool:
        """Ping agy-gateway /health with a short timeout."""
        health_url = settings.agy_health_url
        if self.base_url != settings.AGY_GATEWAY_URL.rstrip("/"):
            base = re.sub(r"/v1/?$", "", self.base_url)
            health_url = f"{base}/health"
        try:
            async with httpx.AsyncClient(timeout=timeout) as http_client:
                resp = await http_client.get(health_url)
                return resp.status_code == 200
        except (httpx.HTTPError, OSError):
            return False

    async def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: type[ModelT],
        temperature: float = 0.1,
    ) -> ModelT:
        """Request structured JSON validated against response_model, retrying once."""
        schema_json = json.dumps(response_model.model_json_schema(), ensure_ascii=False)
        enriched_system = (
            f"{system_prompt}\n\n"
            "Respond strictly with valid JSON matching this schema. "
            "Do not include prose outside the JSON object.\n"
            f"Schema:\n{schema_json}"
        )
        messages: list[dict[str, Any]] = [
            {"role": "system", "content": enriched_system},
            {"role": "user", "content": user_prompt},
        ]

        last_error: str = "Unknown JSON validation error"
        for attempt in range(2):
            try:
                response = await self._client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    stream=False,
                )
            except Exception as exc:
                raise GatewayError(f"agy-gateway request failed: {exc}") from exc

            raw_content = (response.choices[0].message.content or "").strip()
            candidate = _strip_code_fences(raw_content)
            try:
                return response_model.model_validate_json(candidate)
            except (ValidationError, ValueError) as exc:
                last_error = str(exc)
                logger.warning(
                    "JSON validation failed on attempt %d for %s: %s",
                    attempt + 1,
                    response_model.__name__,
                    last_error[:300],
                )
                messages.append({"role": "assistant", "content": raw_content})
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Your previous JSON failed validation:\n{last_error}\n"
                            "Return ONLY corrected valid JSON matching the schema."
                        ),
                    }
                )

        raise GatewayError(
            f"agy-gateway failed to produce valid {response_model.__name__}: {last_error}"
        )

    async def complete_with_tools(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.2,
    ) -> Any:
        """Call chat completions with OpenAI tool definitions (stream=False).

        Raises ToolsUnsupportedError if the upstream model/gateway returns a 400
        indicating tool calling is not supported.
        """
        try:
            return await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                tools=tools,
                tool_choice="auto",
                temperature=temperature,
                stream=False,
            )
        except BadRequestError as exc:
            detail = str(exc).lower()
            if any(hint in detail for hint in _TOOL_UNSUPPORTED_HINTS):
                raise ToolsUnsupportedError(str(exc)) from exc
            raise GatewayError(f"agy-gateway bad request: {exc}") from exc
        except APIStatusError as exc:
            if exc.status_code == 400 and any(
                hint in str(exc).lower() for hint in _TOOL_UNSUPPORTED_HINTS
            ):
                raise ToolsUnsupportedError(str(exc)) from exc
            raise GatewayError(f"agy-gateway status error ({exc.status_code}): {exc}") from exc
        except Exception as exc:
            raise GatewayError(f"agy-gateway tool request failed: {exc}") from exc

    async def complete_text(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
    ) -> str:
        """Return a complete text response from agy-gateway."""
        try:
            response = await self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature,
                stream=False,
            )
            return response.choices[0].message.content or ""
        except Exception as exc:
            raise GatewayError(f"agy-gateway completion failed: {exc}") from exc

    async def stream_text_chunks(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        chunk_size: int = 24,
    ) -> AsyncIterator[str]:
        """Yield text deltas safely, honoring AGY_STREAMING."""
        if self.streaming:
            try:
                stream = await self._client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    stream=True,
                )
                async for event in stream:
                    if not event.choices:
                        continue
                    delta = getattr(event.choices[0], "delta", None)
                    text = getattr(delta, "content", None) if delta else None
                    if text:
                        yield text
                return
            except Exception as exc:
                logger.warning("Native streaming failed (%s); falling back to non-stream.", exc)

        full_text = await self.complete_text(messages, temperature=temperature)
        for idx in range(0, len(full_text), chunk_size):
            yield full_text[idx : idx + chunk_size]

    async def embed_texts(self, texts: list[str]) -> list[list[float]] | None:
        """Optionally embed texts via EMBEDDING_BASE_URL (e.g., local Ollama).

        Returns None cleanly when disabled, empty, or unreachable.
        """
        if not settings.EMBEDDING_ENABLED or not texts:
            return None

        embed_client = AsyncOpenAI(
            base_url=settings.EMBEDDING_BASE_URL.rstrip("/"),
            api_key="ollama",
            timeout=15.0,
            max_retries=1,
        )
        try:
            resp = await embed_client.embeddings.create(
                model=settings.EMBEDDING_MODEL,
                input=texts,
            )
            ordered = sorted(resp.data, key=lambda item: item.index)
            return [list(item.embedding) for item in ordered]
        except Exception as exc:
            logger.info(
                "Embedding service unavailable at %s (%s); skipping vectors.",
                settings.EMBEDDING_BASE_URL,
                exc,
            )
            return None
