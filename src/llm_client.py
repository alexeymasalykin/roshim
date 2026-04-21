"""Async LLM client via OpenRouter. Parsing and retries live inside.

Contract:
  - response_model=None → returns LLMCallResult with content: str
  - response_model=T    → returns LLMCallResult with content: T (BaseModel instance)

Retry ladder (fixed, two LLM calls max):
  1. direct call + model_validate_json, fence-fallback on parse fail
  2. strict retry: re-call with STRICT system prompt, same parse+fence

On final failure — raises RuntimeError.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Type

from openai import AsyncOpenAI
from pydantic import BaseModel, ValidationError

from src import settings

logger = logging.getLogger(__name__)

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.DOTALL)

_STRICT_SYSTEM = (
    "Return STRICT JSON only. No prose, no markdown fences, no explanation. "
    "Output must parse as JSON directly."
)

_PRICE_TABLE = {
    "openai/gpt-5.4-mini":         (settings.PRICE_GPT5_4_MINI_IN, settings.PRICE_GPT5_4_MINI_OUT),
    "anthropic/claude-haiku-4.5":  (settings.PRICE_HAIKU_IN,  settings.PRICE_HAIKU_OUT),
    "anthropic/claude-sonnet-4.5": (settings.PRICE_SONNET_IN, settings.PRICE_SONNET_OUT),
    "openai/gpt-4o-mini":          (settings.PRICE_GPT4O_MINI_IN, settings.PRICE_GPT4O_MINI_OUT),
}


class LLMCallResult(BaseModel):
    """Wraps parsed content + usage for StageStats accounting."""
    model_config = {"arbitrary_types_allowed": True}
    content: str | BaseModel
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0


class LLMClient:
    def __init__(self, api_key: str, base_url: str = settings.OPENROUTER_BASE_URL):
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)

    async def complete(
        self,
        messages: list[dict],
        model: str,
        response_model: Type[BaseModel] | None = None,
    ) -> LLMCallResult:
        # Attempt 1: direct call
        result = await self._call(messages, model, response_model, strict=False)
        if result is not None:
            return result

        # Attempt 2: strict retry (only if response_model — str never fails parse)
        if response_model is None:
            raise RuntimeError("llm call returned no content")
        result = await self._call(messages, model, response_model, strict=True)
        if result is not None:
            return result

        raise RuntimeError("llm parse failed after direct + strict retry")

    async def _call(
        self,
        messages: list[dict],
        model: str,
        response_model: Type[BaseModel] | None,
        strict: bool,
    ) -> LLMCallResult | None:
        msgs = [{"role": "system", "content": _STRICT_SYSTEM}, *messages] if strict else messages
        kwargs: dict = {"model": model, "messages": msgs}
        if response_model is not None:
            kwargs["response_format"] = {"type": "json_object"}
            kwargs["max_tokens"] = 4000  # fits 15 extractions; adversarial-content cost guard

        try:
            resp = await self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            logger.warning("llm call failed (strict=%s): %s", strict, exc)
            return None

        raw = resp.choices[0].message.content or ""
        usage = resp.usage
        cost = self._cost(model, usage.prompt_tokens, usage.completion_tokens) if usage else 0.0
        p_tok = getattr(usage, "prompt_tokens", 0)
        c_tok = getattr(usage, "completion_tokens", 0)

        if response_model is None:
            return LLMCallResult(content=raw, prompt_tokens=p_tok,
                                 completion_tokens=c_tok, cost_usd=cost)

        parsed = self._try_parse(raw, response_model)
        if parsed is None:
            return None
        return LLMCallResult(content=parsed, prompt_tokens=p_tok,
                             completion_tokens=c_tok, cost_usd=cost)

    @staticmethod
    def _try_parse(raw: str, response_model: Type[BaseModel]) -> BaseModel | None:
        """Direct parse → fence fallback → None."""
        try:
            return response_model.model_validate_json(raw)
        except (ValidationError, json.JSONDecodeError):
            pass
        m = _FENCE_RE.search(raw)
        if m:
            try:
                return response_model.model_validate_json(m.group(1))
            except (ValidationError, json.JSONDecodeError):
                pass
        return None

    @staticmethod
    def _cost(model: str, in_tok: int, out_tok: int) -> float:
        price_in, price_out = _PRICE_TABLE.get(model, (0.0, 0.0))
        return (in_tok * price_in + out_tok * price_out) / 1_000_000
