"""Bounded, structured Ollama requests without tools or database access."""

import asyncio
import json
import logging
from time import perf_counter
from typing import Annotated, Any, TypeVar, cast

import httpx
from fastapi import Depends, Request
from pydantic import BaseModel, Field, HttpUrl, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)
Output = TypeVar("Output", bound=BaseModel)
GENERATION_OPTIONS = {"temperature": 0, "num_ctx": 8192, "num_predict": 768}


class LLMSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="LLM_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    enabled: bool = True
    base_url: HttpUrl = HttpUrl("http://127.0.0.1:11434")
    model: str = Field(default="qwen3:4b", min_length=1, max_length=100)
    model_revision: str = Field(default="local", min_length=1, max_length=100)
    timeout_seconds: float = Field(default=45, gt=0, le=180)
    max_concurrent: int = Field(default=1, ge=1, le=8)
    keep_alive_minutes: int = Field(default=30, ge=1, le=1440)


class LLMUnavailable(Exception):
    """Inference failed, exceeded its budget, or returned an invalid contract."""

    def __init__(self, reason: str = "inference_unavailable") -> None:
        self.reason = reason
        super().__init__(reason)


def _duration_ms(value: Any) -> float | None:
    """Accept only nonnegative integer nanosecond timings from Ollama."""
    return round(value / 1_000_000, 1) if type(value) is int and value >= 0 else None


def _token_count(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _tokens_per_second(count: Any, duration: Any) -> float | None:
    tokens = _token_count(count)
    if tokens is None or type(duration) is not int or duration <= 0:
        return None
    return round(tokens * 1_000_000_000 / duration, 1)


class OllamaClient:
    def __init__(
        self, settings: LLMSettings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.settings = settings
        self._slots = asyncio.Semaphore(settings.max_concurrent)
        self._http = httpx.AsyncClient(
            base_url=str(settings.base_url).rstrip("/") + "/",
            timeout=httpx.Timeout(settings.timeout_seconds, connect=3),
            trust_env=False,
            transport=transport,
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def generate(self, schema: type[Output], system: str, data: dict[str, Any]) -> Output:
        started = perf_counter()
        try:
            # Includes queueing and response decoding, not just individual socket reads.
            async with asyncio.timeout(self.settings.timeout_seconds), self._slots:
                acquired = perf_counter()
                async with self._http.stream(
                    "POST",
                    "api/chat",
                    json={
                        "model": self.settings.model,
                        "stream": False,
                        "think": False,
                        "keep_alive": f"{self.settings.keep_alive_minutes}m",
                        "format": schema.model_json_schema(),
                        "options": GENERATION_OPTIONS,
                        "messages": [
                            {"role": "system", "content": system},
                            {
                                "role": "user",
                                "content": json.dumps(
                                    data, ensure_ascii=False, separators=(",", ":")
                                ),
                            },
                        ],
                    },
                ) as response:
                    response.raise_for_status()
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 65536:
                            raise ValueError("Oversized inference response")
                envelope = json.loads(body)
                if envelope.get("done") is not True or envelope.get("done_reason") == "length":
                    raise ValueError("Incomplete inference response")
                logger.info(
                    "LLM timing schema=%s queue_ms=%.1f request_ms=%.1f "
                    "load_ms=%s prompt_ms=%s generation_ms=%s "
                    "input_tokens=%s output_tokens=%s output_tokens_per_second=%s",
                    schema.__name__,
                    (acquired - started) * 1000,
                    (perf_counter() - acquired) * 1000,
                    _duration_ms(envelope.get("load_duration")),
                    _duration_ms(envelope.get("prompt_eval_duration")),
                    _duration_ms(envelope.get("eval_duration")),
                    _token_count(envelope.get("prompt_eval_count")),
                    _token_count(envelope.get("eval_count")),
                    _tokens_per_second(envelope.get("eval_count"), envelope.get("eval_duration")),
                )
                return schema.model_validate_json(envelope["message"]["content"])
        except ValidationError:
            raise LLMUnavailable("invalid_output_schema") from None
        except httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError, AttributeError:
            # Never log prompts, account data, response bodies, or configured URLs.
            logger.warning("LLM inference unavailable or invalid; using deterministic fallback")
            raise LLMUnavailable from None


def get_llm(request: Request) -> OllamaClient | None:
    return cast(OllamaClient | None, getattr(request.app.state, "llm", None))


LocalLLM = Annotated[OllamaClient | None, Depends(get_llm)]
