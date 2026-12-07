from __future__ import annotations

import asyncio
import hashlib
import json
from collections import OrderedDict
from typing import Any

from backend.config import get_settings


class HybridCache:
    """Redis cache with automatic in-memory LRU fallback when REDIS_URL is unset."""

    def __init__(self, max_size: int = 2048) -> None:
        self._max_size = max_size
        self._memory: OrderedDict[str, str] = OrderedDict()
        self._redis: Any = None
        settings = get_settings()
        if settings.REDIS_URL:
            try:
                import redis.asyncio as aioredis

                self._redis = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            except Exception:
                self._redis = None

    async def get(self, key: str) -> str | None:
        if self._redis is not None:
            try:
                val = await self._redis.get(key)
                if val is not None:
                    return str(val)
            except Exception:
                pass
        if key in self._memory:
            self._memory.move_to_end(key)
            return self._memory[key]
        return None

    async def set(self, key: str, value: str, ttl_seconds: int = 86400) -> None:
        if self._redis is not None:
            try:
                await self._redis.set(key, value, ex=ttl_seconds)
            except Exception:
                pass
        self._memory[key] = value
        self._memory.move_to_end(key)
        if len(self._memory) > self._max_size:
            self._memory.popitem(last=False)


_SHARED_CACHE = HybridCache()


def get_cache() -> HybridCache:
    return _SHARED_CACHE


class LLMClient:
    """Provider-agnostic LLM client (Anthropic / Gemini) with zero-key local fallback."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.total_tokens_used = 0
        self.total_cost_usd = 0.0

    @property
    def active_provider(self) -> str:
        pref = self.settings.LLM_PROVIDER
        if pref == "none":
            return "none"
        if pref == "anthropic" and self.settings.ANTHROPIC_API_KEY:
            return "anthropic"
        if pref == "gemini" and self.settings.GEMINI_API_KEY:
            return "gemini"
        if pref == "auto":
            if self.settings.ANTHROPIC_API_KEY:
                return "anthropic"
            if self.settings.GEMINI_API_KEY:
                return "gemini"
        return "none"

    async def complete_json(self, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        provider = self.active_provider
        if provider == "none":
            return None

        cache_key = "llm:" + hashlib.sha256(f"{provider}:{system_prompt}:{user_prompt}".encode()).hexdigest()
        cached = await _SHARED_CACHE.get(cache_key)
        if cached is not None:
            return json.loads(cached)

        try:
            if provider == "anthropic":
                raw_text = await asyncio.wait_for(
                    self._call_anthropic(system_prompt, user_prompt),
                    timeout=self.settings.LLM_TIMEOUT_SECONDS,
                )
            else:
                raw_text = await asyncio.wait_for(
                    self._call_gemini(system_prompt, user_prompt),
                    timeout=self.settings.LLM_TIMEOUT_SECONDS,
                )

            if not raw_text:
                return None

            # Extract JSON block if wrapped in markdown fences
            cleaned = raw_text.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[-1]
                if cleaned.endswith("```"):
                    cleaned = cleaned[:-3].strip()
            parsed = json.loads(cleaned)
            await _SHARED_CACHE.set(cache_key, json.dumps(parsed))
            return parsed
        except Exception:
            return None

    async def _call_anthropic(self, system_prompt: str, user_prompt: str) -> str | None:
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=self.settings.ANTHROPIC_API_KEY)
        resp = await client.messages.create(
            model=self.settings.ANTHROPIC_MODEL,
            max_tokens=2048,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        if resp.usage:
            in_tok = resp.usage.input_tokens
            out_tok = resp.usage.output_tokens
            self.total_tokens_used += in_tok + out_tok
            self.total_cost_usd += (in_tok * 3.0 + out_tok * 15.0) / 1_000_000
        return resp.content[0].text if resp.content else None

    async def _call_gemini(self, system_prompt: str, user_prompt: str) -> str | None:
        from google import genai

        def _sync_call() -> str | None:
            client = genai.Client(api_key=self.settings.GEMINI_API_KEY)
            resp = client.models.generate_content(
                model=self.settings.GEMINI_MODEL,
                contents=f"{system_prompt}\n\n{user_prompt}",
            )
            return resp.text

        return await asyncio.to_thread(_sync_call)
