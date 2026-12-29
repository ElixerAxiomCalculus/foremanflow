from __future__ import annotations

import ctypes
import gc
import importlib.util
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Any

import numpy as np
import psutil

from app.core.errors import Unavailable
from app.core.logging import get_logger
from app.core.settings import Settings
from app.fetch import point_to_base

log = get_logger("small_models")
GB = 2**30
GROUP = 64


class _Status(ctypes.Structure):
    _fields_ = [
        ("length", ctypes.c_ulong),
        ("load", ctypes.c_ulong),
        ("total", ctypes.c_ulonglong),
        ("free", ctypes.c_ulonglong),
        ("total_commit", ctypes.c_ulonglong),
        ("free_commit", ctypes.c_ulonglong),
        ("total_address", ctypes.c_ulonglong),
        ("free_address", ctypes.c_ulonglong),
        ("extended", ctypes.c_ulonglong),
    ]


def installed() -> bool:
    """The model packages are left out of the Basic size."""
    return all(importlib.util.find_spec(name) for name in ("torch", "transformers", "sentence_transformers", "gliner"))


def free_memory() -> float:
    """Memory in GB that programs can still take; Windows also limits RAM and paging file together."""
    free = float(psutil.virtual_memory().available)
    if sys.platform == "win32":
        status = _Status(length=ctypes.sizeof(_Status))
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            free = min(free, float(status.free_commit))
    return free / GB


@dataclass(frozen=True)
class EntitySpan:
    text: str
    label: str
    start: int
    end: int
    score: float


def encode(model: Any, texts: list[str]) -> Any:
    return model.encode(texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False)


def name_spans(model: Any, text: str, labels: list[str], cut: float) -> list[dict[str, Any]]:
    return list(model.predict_entities(text, labels, threshold=cut))


def support(parts: Any, pairs: list[tuple[str, str]]) -> list[float]:
    """Probability that each premise supports its hypothesis."""
    import torch

    tokenizer, model = parts
    index = {str(v).lower(): int(k) for k, v in model.config.id2label.items()}["entailment"]
    with torch.no_grad():
        batch = tokenizer(
            [p for p, _ in pairs],
            [h for _, h in pairs],
            return_tensors="pt",
            padding=True,
            truncation="only_first",
            max_length=512,
        )
        logits = model(**batch).logits
    return [float(p) for p in torch.softmax(logits, -1)[:, index]]


class ModelHub:
    """Loads each pinned small model on first use and lets go of idle ones when memory is short."""

    def __init__(self, settings: Settings, pins: dict[str, Any], spare: Callable[[], bool] | None = None) -> None:
        self.settings = settings
        self.pins = pins
        self.installed = installed()
        self._loaded: dict[str, Any] = {}
        self._failed: dict[str, str] = {}
        self._lock = threading.Lock()
        # Torch keeps memory for every thread that calls it, so all model work has one thread.
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="models")
        self._vectors: dict[str, np.ndarray] = {}
        self._used: dict[str, float] = {}
        # Frees the memory of the language model; it answers whether there was something to free.
        self.spare = spare
        self.reason = "the model did not run"
        self.memory = {"reserve_gb": 0.0, "least_gb": 0.0, "keep_s": 0.0, "retry_s": 0.0} | pins.get("memory", {})

    def _pin(self, task: str) -> tuple[str, str]:
        row = self.pins["small_models"][task]
        return row["name"], row["revision"]

    def state(self) -> dict[str, str]:
        out = {}
        for task in self.pins["small_models"]:
            if not self.settings.small_models_enabled:
                out[task] = "off"
            elif not self.installed:
                out[task] = "not installed"
            else:
                out[task] = "loaded" if task in self._loaded else ("failed" if task in self._failed else "on demand")
        return out

    def _load(self, task: str) -> Any:
        with self._lock:
            return self._thread.submit(self._ready, task).result()

    def _use[T](self, task: str, work: Callable[[Any], T]) -> T:
        """One caller at a time works with a model."""
        with self._lock:
            return self._thread.submit(self._apply, task, work).result()

    def _ready(self, task: str) -> Any:
        if not self.settings.small_models_enabled:
            self.reason = "the small models are switched off"
            raise Unavailable("small models are switched off", model=task)
        if not self.installed:
            self.reason = "the installed size has no small models"
            raise Unavailable("small models are not installed", model=task)
        if task in self._failed and time.monotonic() - self._used[task] < self.memory["retry_s"]:
            raise Unavailable(f"{task} model is not available", reason=self._failed[task])
        if task not in self._loaded:
            self._make_room(float(self.pins["small_models"][task].get("size_gb", 0)))
            try:
                self._loaded[task] = self._build_or_clear(task)
                self._failed.pop(task, None)
            except Exception as error:
                self._used[task] = time.monotonic()
                self._failed[task] = f"{type(error).__name__}: {error}"[:300]
                self.reason = f"the model could not be loaded ({type(error).__name__})"
                log.warning("model_load_failed", model=task, error=self._failed[task])
                raise Unavailable(f"{task} model is not available") from error
        self._used[task] = time.monotonic()
        return self._loaded[task]

    def _build_or_clear(self, task: str) -> Any:
        """A load that fails beside other models gets one more try without them."""
        try:
            return self._build(task)
        except (OSError, MemoryError, RuntimeError):
            if not self._loaded:
                raise
            log.warning("model_load_repeated", model=task, dropped=sorted(self._loaded))
            self._loaded.clear()
        gc.collect()
        return self._build(task)

    def _apply[T](self, task: str, work: Callable[[Any], T]) -> T:
        model = self._ready(task)
        if "torch" in sys.modules:
            # The layout reader lowers this for the whole process.
            sys.modules["torch"].set_num_threads(psutil.cpu_count(logical=False) or 1)
        found = work(model)
        self._used[task] = time.monotonic()
        return found

    def _make_room(self, need: float) -> None:
        """Drop the longest idle models until the need and the reserve fit; one in recent use stays if it can."""
        for task in sorted(self._loaded, key=lambda t: self._used.get(t, 0.0)):
            free = free_memory()
            recent = time.monotonic() - self._used.get(task, 0.0) < self.memory["keep_s"]
            if free >= need + self.memory["least_gb" if recent else "reserve_gb"]:
                return
            del self._loaded[task]
            gc.collect()
            log.info("model_released", model=task)
        # Windows ends a process that loads beyond the free memory, without any message.
        least = need + self.memory["least_gb"]
        if need and free_memory() < least and self.spare and self.spare():
            end = time.monotonic() + 10
            while free_memory() < least and time.monotonic() < end:
                time.sleep(0.25)
        if need and (free := free_memory()) < least:
            log.warning("model_not_loaded", free_gb=round(free, 1), need_gb=need)
            self.reason = f"only {free:.1f} GB of memory was free and the model needs {least:.1f} GB"
            raise Unavailable("not enough free memory for this model", free_gb=round(free, 1), need_gb=need)

    def trim(self) -> None:
        """Called between agents; does nothing while a model is at work."""
        if self._lock.acquire(blocking=False):
            try:
                self._thread.submit(self._make_room, 0.0).result()
            finally:
                self._lock.release()

    def close(self) -> None:
        """Give the memory back; the next use loads a model again."""
        with self._lock:
            self._loaded.clear()
            self._failed.clear()
            self._vectors.clear()
            self._thread.submit(gc.collect).result()

    def _build(self, task: str) -> Any:
        name, revision = self._pin(task)
        device = self.settings.small_model_device
        log.info("model_loading", model=name)
        if task == "embeddings":
            from sentence_transformers import SentenceTransformer

            model = SentenceTransformer(name, revision=revision, device=device, local_files_only=True)
            model.max_seq_length = 512
            return model
        if task == "reranker":
            from sentence_transformers import CrossEncoder

            return CrossEncoder(name, revision=revision, device=device, max_length=512, local_files_only=True)
        if task == "entities":
            from gliner import GLiNER

            home = self.settings.resolve(self.settings.hf_home)
            folder = home / "entities" / "model"
            point_to_base(home)
            return GLiNER.from_pretrained(str(folder), local_files_only=True).to(device)
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        pin: dict[str, Any] = {"revision": revision, "local_files_only": True}
        tokenizer = AutoTokenizer.from_pretrained(name, **pin)
        return tokenizer, AutoModelForSequenceClassification.from_pretrained(name, **pin).eval()

    def embed(self, texts: list[str]) -> np.ndarray:
        """Unit-length vectors, cached by text."""
        new = [t for t in dict.fromkeys(texts) if t not in self._vectors]
        # In groups, so a long document does not keep the models from other runs.
        for start in range(0, len(new), GROUP):
            part = new[start : start + GROUP]
            vectors = self._use("embeddings", partial(encode, texts=part))
            self._vectors.update(zip(part, np.asarray(vectors, np.float32), strict=True))
        return np.stack([self._vectors[t] for t in texts]) if texts else np.zeros((0, 1024), np.float32)

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        pairs = [(query, t) for t in texts]
        return self._use("reranker", lambda model: [float(s) for s in model.predict(pairs, show_progress_bar=False)])

    def entities(self, text: str, labels: list[str], threshold: float = 0.5) -> list[EntitySpan]:
        out: list[EntitySpan] = []
        # The model reads about 384 words, so long text goes in pieces.
        for start in range(0, len(text), 1500):
            found = self._use(
                "entities", partial(name_spans, text=text[start : start + 1500], labels=labels, cut=threshold)
            )
            out += [
                EntitySpan(e["text"], e["label"], e["start"] + start, e["end"] + start, float(e["score"]))
                for e in found
            ]
        return out

    def entail(self, premise: str, hypotheses: list[str]) -> list[float]:
        """Probability that the premise supports each hypothesis."""
        return self.entail_pairs([(premise, h) for h in hypotheses])

    def entail_pairs(self, pairs: list[tuple[str, str]]) -> list[float]:
        """Support probability of many premise and hypothesis pairs, in batches."""
        if not pairs:
            return []
        order = sorted(range(len(pairs)), key=lambda i: len(pairs[i][0]))
        out = [0.0] * len(pairs)
        for start in range(0, len(order), 16):
            part = order[start : start + 16]
            for i, p in zip(
                part, self._use("entailment", partial(support, pairs=[pairs[i] for i in part])), strict=True
            ):
                out[i] = p
        return out
