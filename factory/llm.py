"""LLM client with a content-addressed record/replay cache.

Every request is keyed by sha256(provider, model, effort, system, prompt). The
response is stored under cache/llm/. A later run with identical inputs reuses
the stored response, which makes the whole pipeline replayable bit-for-bit
without an API key (`python -m factory run --replay`).

Providers:
  anthropic (default) - official Anthropic SDK, Claude Opus 5.5, adaptive thinking
  openai              - any OpenAI-compatible endpoint (OPENAI_API_KEY / OPENAI_BASE_URL)
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .util import log, sha256, write_json


class CacheMiss(RuntimeError):
    pass


class LLMRefusal(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    cached_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    by_purpose: dict = field(default_factory=dict)

    def add(self, purpose: str, inp: int, out: int, secs: float, cached: bool) -> None:
        self.calls += 1
        self.cached_calls += cached
        self.input_tokens += inp
        self.output_tokens += out
        self.seconds += secs
        bucket = self.by_purpose.setdefault(purpose, {"calls": 0, "input_tokens": 0, "output_tokens": 0})
        bucket["calls"] += 1
        bucket["input_tokens"] += inp
        bucket["output_tokens"] += out


class LLM:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.cache_dir: Path = settings.cache_dir
        self.usage = Usage()
        self._lock = threading.Lock()
        self._client = None

    # ------------------------------------------------------------------ public
    def complete(self, system: str, prompt: str, *, purpose: str, max_tokens: int = 64000) -> str:
        s = self.settings
        key = sha256(json.dumps([s.provider, s.model, s.effort, system, prompt]))
        path = self.cache_dir / f"{purpose}-{key[:20]}.json"
        if path.exists():
            data = json.loads(path.read_text())
            u = data.get("usage", {})
            with self._lock:
                self.usage.add(purpose, u.get("input_tokens", 0), u.get("output_tokens", 0), 0.0, True)
            return data["text"]
        if s.replay:
            raise CacheMiss(f"no cached response for {purpose} ({path.name}); run without --replay")

        start = time.perf_counter()
        text, usage = self._call(system, prompt, max_tokens)
        secs = round(time.perf_counter() - start, 1)
        with self._lock:
            self.usage.add(purpose, usage["input_tokens"], usage["output_tokens"], secs, False)
        write_json(path, {
            "purpose": purpose, "provider": s.provider, "model": s.model, "effort": s.effort,
            "system_sha256": sha256(system), "prompt_sha256": sha256(prompt),
            "seconds": secs, "usage": usage, "text": text,
        })
        log.info("llm %-14s %5.1fs in=%d out=%d", purpose, secs,
                 usage["input_tokens"], usage["output_tokens"])
        return text

    # --------------------------------------------------------------- providers
    def _call(self, system: str, prompt: str, max_tokens: int) -> tuple[str, dict]:
        if self.settings.provider == "anthropic":
            return self._anthropic(system, prompt, max_tokens)
        if self.settings.provider == "openai":
            return self._openai(system, prompt, max_tokens)
        raise ValueError(f"unknown provider {self.settings.provider!r}")

    def _anthropic(self, system: str, prompt: str, max_tokens: int) -> tuple[str, dict]:
        import anthropic

        if self._client is None:
            self._client = anthropic.Anthropic(max_retries=4, timeout=1800.0)
        # Streaming avoids HTTP timeouts on long generations; thinking is adaptive
        # by default on Claude Opus 5.5 and depth is controlled by `effort`.
        # Server-side fallbacks re-run a request on a fallback model if the
        # primary model declines it.
        with self._client.beta.messages.stream(
            model=self.settings.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": self.settings.effort},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            message = stream.get_final_message()
        if message.stop_reason == "refusal":
            raise LLMRefusal(str(getattr(message, "stop_details", None)))
        if message.stop_reason == "max_tokens":
            log.warning("response hit max_tokens=%d; output may be truncated", max_tokens)
        text = "".join(block.text for block in message.content if block.type == "text")
        usage = {
            "input_tokens": message.usage.input_tokens,
            "output_tokens": message.usage.output_tokens,
            "served_by": message.model,
            "stop_reason": message.stop_reason,
        }
        return text, usage

    def _openai(self, system: str, prompt: str, max_tokens: int) -> tuple[str, dict]:
        from openai import BadRequestError, OpenAI

        if self._client is None:
            # Free tiers (Gemini, Groq, OpenRouter) rate-limit hard; retry 429s with backoff.
            self._client = OpenAI(max_retries=8, timeout=1800.0)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        try:
            response = self._client.chat.completions.create(
                model=self.settings.model, max_completion_tokens=max_tokens, messages=messages
            )
        except BadRequestError as exc:
            # Some OpenAI-compatible servers only accept the older parameter name.
            if "max_completion_tokens" not in str(exc):
                raise
            response = self._client.chat.completions.create(
                model=self.settings.model, max_tokens=max_tokens, messages=messages
            )
        text = response.choices[0].message.content or ""
        u = response.usage
        return text, {
            "input_tokens": getattr(u, "prompt_tokens", 0),
            "output_tokens": getattr(u, "completion_tokens", 0),
            "served_by": response.model,
            "stop_reason": response.choices[0].finish_reason,
        }
