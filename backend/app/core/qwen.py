from __future__ import annotations

import asyncio
import json
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import diskcache
import httpx
import ollama
from pydantic import BaseModel, ValidationError

from app.contracts import AgentManifest, Usage
from app.control.m02_gateway.prompt_registry import cache_key
from app.core.clock import Clock
from app.core.errors import ModelRefused
from app.core.logging import get_logger
from app.core.prompting import QWEN_AGENTS, PromptPart, ensure_safe
from app.core.settings import Settings
from app.repository.db.migrations import sound

T = TypeVar("T", bound=BaseModel)
log = get_logger("qwen")
CHARS_PER_TOKEN = 3.0


class Reply[V: BaseModel](BaseModel):
    value: V | None
    usage: Usage
    outcome: str
    cached: bool = False
    dropped_parts: int = 0


def open_cache(folder: Path) -> Any:
    """Kept answers can be made again, so a damaged cache is replaced by an empty one."""
    # Checked before it is opened, because Windows does not delete a file that is still open.
    if (folder / "cache.db").exists() and not sound(folder / "cache.db"):
        log.warning("cache_replaced")
        shutil.rmtree(folder)
    return diskcache.Cache(str(folder))


class QwenGateway:
    """The only path to the language model."""

    def __init__(self, settings: Settings, prompts: Any, cache_dir: Path, client: Any = None) -> None:
        self.settings = settings
        self.prompts = prompts
        self.cache = open_cache(cache_dir)
        self.client = client or ollama.AsyncClient(host=settings.ollama_host, timeout=settings.ollama_timeout_s)
        self.lock = asyncio.Lock()
        self.clock = Clock()
        self._up: tuple[float, bool] | None = None
        self.held = False

    async def available(self) -> bool:
        """Server answers and has the model; result kept for 15 seconds."""
        if not self.settings.ollama_enabled:
            return False
        now = self.clock.ticks()
        if self._up and now - self._up[0] < 15:
            return self._up[1]
        try:
            listing = await asyncio.wait_for(self.client.list(), 3)
            up = any(m.model == self.settings.ollama_model for m in listing.models)
        except (httpx.HTTPError, ConnectionError, TimeoutError, ollama.ResponseError):
            up = False
        self._up = (now, up)
        return up

    def release(self, wait_s: float = 60.0) -> bool:
        """Give the memory of Qwen back to the small models; called from their thread, never during an answer."""
        end = time.monotonic() + wait_s
        while self.held and self.lock.locked() and time.monotonic() < end:
            time.sleep(0.2)
        if not self.held or self.lock.locked():
            return False
        try:
            # An empty prompt with keep_alive 0 is the documented way to unload a model.
            ollama.Client(host=self.settings.ollama_host, timeout=15).generate(
                model=self.settings.ollama_model, prompt="", keep_alive=0
            )
        except (httpx.HTTPError, ConnectionError, TimeoutError, ollama.ResponseError) as error:
            log.warning("qwen_not_released", error=type(error).__name__)
            return False
        self.held = False
        log.info("qwen_released")
        return True

    def reason(self, outcome: str) -> str:
        """Why a text has no wording of Qwen, in plain words."""
        if "model_unavailable" in outcome:
            return "Qwen did not answer" if self.settings.ollama_enabled else "Qwen is switched off"
        if "rejected" in outcome or "token_cap" in outcome:
            return "the wording of Qwen did not pass the safety checks"
        return "Qwen stopped with an error"

    def fit(self, system: str, parts: list[PromptPart], num_predict: int) -> tuple[str, int]:
        """Drop trailing parts until the prompt fits the context."""
        room = int((self.settings.ollama_num_ctx - num_predict - 200) * CHARS_PER_TOKEN) - len(system)
        kept = list(parts)
        text = json.dumps([p.model_dump() for p in kept], ensure_ascii=False)
        while len(text) > room and kept:
            kept.pop()
            text = json.dumps([p.model_dump() for p in kept], ensure_ascii=False)
        return text, len(parts) - len(kept)

    async def ask(
        self,
        manifest: AgentManifest,
        schema: type[T],
        parts: list[PromptPart],
        check: Callable[[T], str | None],
        num_predict: int = 600,
    ) -> Reply[T]:
        """Return a checked reply, or value None so the caller uses its fallback."""
        if manifest.model_route != "qwen" or manifest.id not in QWEN_AGENTS:
            log.warning("qwen_refused", agent=manifest.id)
            raise ModelRefused(f"{manifest.id} may not use Qwen", agent=manifest.id)
        ensure_safe(parts)
        prompt = self.prompts.load(manifest.id, schema)
        body, dropped = self.fit(prompt.text, parts, num_predict)
        if dropped:
            log.warning("prompt_cut", agent=manifest.id, dropped_parts=dropped)
        if dropped == len(parts) and parts:
            return Reply(value=None, usage=Usage(), outcome="input_too_long", dropped_parts=dropped)
        options = {
            "temperature": 0,
            "seed": self.settings.ollama_seed,
            "num_ctx": self.settings.ollama_num_ctx,
            "num_predict": num_predict,
        }
        key = cache_key(prompt, self.settings.ollama_model, options, body)
        if (hit := self.cache.get(key)) is not None:
            value = schema.model_validate_json(hit)
            if check(value) is None:
                return Reply(value=value, usage=Usage(), outcome="cached", cached=True)
        if not await self.available():
            return Reply(value=None, usage=Usage(), outcome="model_unavailable")
        return await self._call(manifest, schema, prompt, body, options, check, key, dropped)

    async def _call(
        self,
        manifest: AgentManifest,
        schema: type[T],
        prompt: Any,
        body: str,
        options: dict[str, Any],
        check: Callable[[T], str | None],
        key: str,
        dropped: int,
    ) -> Reply[T]:
        usage, outcome = Usage(), "invalid"
        messages = [{"role": "system", "content": prompt.text}, {"role": "user", "content": body}]
        for attempt in range(2):
            started = self.clock.ticks()
            try:
                async with self.lock:
                    self.held = True
                    raw = await self.client.chat(
                        model=self.settings.ollama_model,
                        messages=messages,
                        format=schema.model_json_schema(),
                        think=False,
                        options=options,
                    )
            except (httpx.HTTPError, ConnectionError, TimeoutError, ollama.ResponseError) as error:
                outcome = f"server_error:{type(error).__name__}"
                self._up = None
                break
            used = Usage(
                calls=1,
                tokens_in=raw.prompt_eval_count or 0,
                tokens_out=raw.eval_count or 0,
                seconds=self.clock.ticks() - started,
                retries=attempt,
            )
            usage = usage.plus(used)
            reason: str | None
            try:
                value = schema.model_validate_json(raw.message.content or "")
                reason = check(value)
            except ValidationError as error:
                reason = f"schema: {error.error_count()} errors"
            outcome = "ok" if reason is None else f"rejected: {reason}"
            log.info(
                "qwen_call",
                agent=manifest.id,
                prompt=prompt.version,
                tokens_in=used.tokens_in,
                tokens_out=used.tokens_out,
                seconds=round(used.seconds, 2),
                outcome=outcome,
            )
            if reason is None:
                self.cache.set(key, value.model_dump_json())
                return Reply(value=value, usage=usage, outcome="ok", dropped_parts=dropped)
            if manifest.token_cap and usage.tokens_in + usage.tokens_out >= manifest.token_cap:
                outcome = "token_cap"
                break
            messages = [*messages[:2], {"role": "user", "content": f"Rejected: {reason}. Answer again."}]
        return Reply(value=None, usage=usage, outcome=outcome, dropped_parts=dropped)
