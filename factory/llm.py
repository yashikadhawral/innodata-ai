"""LLM client with a content-addressed record/replay cache.

Every request is keyed by sha256(provider, model, effort, system, prompt). The
response is stored under cache/llm/. A later run with identical inputs reuses
the stored response, which makes the whole pipeline replayable bit-for-bit
without an API key (`python -m factory run --replay`).

Providers:
  openai (default) - any OpenAI-compatible endpoint (OPENAI_API_KEY / OPENAI_BASE_URL);
                     defaults to Google Gemini's endpoint for gemini-* models
  anthropic        - official Anthropic SDK (ANTHROPIC_API_KEY)
"""

from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from .config import GEMINI_BASE_URL, Settings
from .util import log, sha256, write_json


class CacheMiss(RuntimeError):
    pass


class LLMRefusal(RuntimeError):
    pass


class QuotaExhausted(RuntimeError):
    """Every model in the fallback chain is out of quota; the run stops cleanly."""


@dataclass
class Usage:
    calls: int = 0
    cached_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    by_purpose: dict = field(default_factory=dict)
    served_by: dict = field(default_factory=dict)

    def add(self, purpose: str, inp: int, out: int, secs: float, cached: bool,
            served: str | None = None) -> None:
        self.calls += 1
        if served:
            self.served_by[served] = self.served_by.get(served, 0) + 1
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
        self._exhausted: set[str] = set()
        self._cooldown: dict[str, float] = {}

    # ------------------------------------------------------------------ public
    def complete(self, system: str, prompt: str, *, purpose: str, max_tokens: int = 64000) -> str:
        s = self.settings
        key = sha256(json.dumps([s.provider, s.model, s.effort, system, prompt]))
        path = self.cache_dir / f"{purpose}-{key[:20]}.json"
        if path.exists():
            data = json.loads(path.read_text())
            u = data.get("usage", {})
            with self._lock:
                self.usage.add(purpose, u.get("input_tokens", 0), u.get("output_tokens", 0), 0.0, True,
                               u.get("served_by") or data.get("model"))
            return data["text"]
        if s.replay:
            raise CacheMiss(f"no cached response for {purpose} ({path.name}); run without --replay")

        start = time.perf_counter()
        text, usage = self._call(system, prompt, max_tokens)
        secs = round(time.perf_counter() - start, 1)
        with self._lock:
            self.usage.add(purpose, usage["input_tokens"], usage["output_tokens"], secs, False,
                           usage.get("served_by"))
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
        """OpenAI-compatible call with a model fallback chain.

        Free tiers (e.g. Gemini in AI Studio) cap requests per model per day. When the
        primary model's daily quota is used up, or it stays overloaded, the call moves
        to the next model in `settings.fallback_models`. The model that actually
        answered is recorded as `served_by` in the cache entry and in the reports.
        """
        from openai import APIStatusError, OpenAI, RateLimitError

        if self._client is None:
            base_url = os.environ.get("OPENAI_BASE_URL")
            if not base_url and self.settings.model.startswith("gemini"):
                base_url = GEMINI_BASE_URL
            self._client = OpenAI(base_url=base_url, max_retries=4, timeout=1800.0)
        messages = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
        chain = [self.settings.model, *self.settings.fallback_models]
        for model in chain:
            if model in self._exhausted or self._cooldown.get(model, 0) > time.time():
                continue
            for attempt in range(4):
                try:
                    response = self._create(model, messages, max_tokens)
                    break
                except RateLimitError as exc:
                    detail = _error_text(exc)
                    if "PerDay" in detail or "per day" in detail:
                        log.warning("daily quota exhausted for %s; trying next model", model)
                        self._exhausted.add(model)
                        response = None
                        break
                    wait = min(_retry_after(detail, default=30.0 * (attempt + 1)), 120.0)
                    log.info("rate limited on %s; waiting %.0fs", model, wait)
                    time.sleep(wait)
                except APIStatusError as exc:
                    if exc.status_code not in (500, 502, 503, 504):
                        raise
                    if attempt >= 1:
                        # Overloaded: park this model for 10 minutes and use the next one.
                        log.info("%s overloaded (%d); skipping it for 10 min", model, exc.status_code)
                        self._cooldown[model] = time.time() + 600
                        response = None
                        break
                    time.sleep(10)
            else:
                response = None  # still rate limited after retries: try the next model
            if response is not None:
                break
        else:
            raise QuotaExhausted(f"no model in {chain} could serve the request (quota/overload)")

        text = response.choices[0].message.content or ""
        u = response.usage
        return text, {
            "input_tokens": getattr(u, "prompt_tokens", 0),
            "output_tokens": getattr(u, "completion_tokens", 0),
            "served_by": response.model,
            "stop_reason": response.choices[0].finish_reason,
        }

    def _create(self, model: str, messages: list, max_tokens: int):
        from openai import BadRequestError

        try:
            return self._client.chat.completions.create(
                model=model, max_completion_tokens=max_tokens, messages=messages
            )
        except BadRequestError as exc:
            # Some OpenAI-compatible servers only accept the older parameter name.
            if "max_completion_tokens" not in str(exc):
                raise
            return self._client.chat.completions.create(
                model=model, max_tokens=max_tokens, messages=messages
            )


def _error_text(exc) -> str:
    try:
        return exc.response.text
    except Exception:  # noqa: BLE001
        return str(exc)


def _retry_after(detail: str, default: float) -> float:
    import re

    match = re.search(r"retry in (\d+(?:\.\d+)?)s", detail)
    return float(match.group(1)) + 1 if match else default
