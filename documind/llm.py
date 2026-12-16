"""Thin Gemini client with retries, a fallback model and an on-disk response cache.

The cache (data/cache/llm/*.json, keyed by model + prompt) makes evaluation runs reproducible and means
re-running an evaluation does not pay for the same calls twice.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .config import Settings


@dataclass
class LLMResponse:
    text: str
    model: str
    prompt_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cached: bool = False


class LLM(Protocol):
    def generate(self, system: str, prompt: str, *, temperature: float | None = None, json_mode: bool = False) -> LLMResponse: ...


class LLMUnavailable(RuntimeError):
    pass


class GeminiLLM:
    def __init__(self, settings: Settings, model: str | None = None, use_cache: bool = True):
        if not settings.gemini_api_key:
            raise LLMUnavailable("GEMINI_API_KEY is not set (add it to .env)")
        from google import genai

        self.settings = settings
        self.client = genai.Client(api_key=settings.gemini_api_key)
        self.models = list(dict.fromkeys([model or settings.chat_model, settings.fallback_model]))
        self.cache_dir = settings.cache_dir / "llm" if use_cache else None

    def _cache_path(self, key: str) -> Path | None:
        return self.cache_dir / f"{key}.json" if self.cache_dir else None

    def generate(self, system: str, prompt: str, *, temperature: float | None = None, json_mode: bool = False) -> LLMResponse:
        from google.genai import errors, types

        temp = self.settings.temperature if temperature is None else temperature
        last_error: Exception | None = None
        for model in self.models:
            key = hashlib.sha256(json.dumps([model, system, prompt, temp, json_mode]).encode()).hexdigest()[:32]
            cp = self._cache_path(key)
            if cp and cp.exists():
                data = json.loads(cp.read_text(encoding="utf-8"))
                return LLMResponse(**{**data, "cached": True})

            cfg = dict(system_instruction=system, temperature=temp, max_output_tokens=self.settings.max_output_tokens)
            if json_mode:
                cfg["response_mime_type"] = "application/json"
            if self.settings.thinking_budget is not None:
                cfg["thinking_config"] = types.ThinkingConfig(thinking_budget=self.settings.thinking_budget)

            for attempt in range(3):
                started = time.perf_counter()
                try:
                    resp = self.client.models.generate_content(
                        model=model, contents=prompt, config=types.GenerateContentConfig(**cfg)
                    )
                    text = (resp.text or "").strip()
                    usage = resp.usage_metadata
                    out = LLMResponse(
                        text=text,
                        model=model,
                        prompt_tokens=getattr(usage, "prompt_token_count", 0) or 0,
                        output_tokens=getattr(usage, "candidates_token_count", 0) or 0,
                        latency_ms=int((time.perf_counter() - started) * 1000),
                    )
                    if not text:
                        last_error = RuntimeError(f"{model} returned an empty answer")
                        break  # try the fallback model
                    if cp:
                        cp.parent.mkdir(parents=True, exist_ok=True)
                        cp.write_text(json.dumps({k: v for k, v in out.__dict__.items() if k != "cached"}), encoding="utf-8")
                    return out
                except errors.APIError as exc:
                    last_error = exc
                    code = getattr(exc, "code", None) or 0
                    if code in (429, 500, 502, 503, 504) and attempt < 2:
                        time.sleep(2 ** attempt * 2)
                        continue
                    if code == 404 or code >= 500 or code == 429:
                        break  # unknown/retired model or still overloaded: try the fallback model
                    raise LLMUnavailable(f"Gemini rejected the request ({code}): {exc}") from exc
        raise LLMUnavailable(f"All Gemini models failed: {last_error}")
