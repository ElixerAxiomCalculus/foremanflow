"""An experiment outside the application: qwen3:8b alone against the agents, on the same synthetic documents."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import ollama
import pypdfium2
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.analysis.leading import vote
from app.analysis.rule_test import models_of
from app.analysis.shapes import SHAPES, shaped_industry
from app.contracts import Observation, RawDocument, RunState
from app.core.bootstrap import build_services
from app.core.config import read_yaml
from app.core.registry import Registry
from app.core.settings import BACKEND_ROOT, Settings
from app.nlp.hub import ModelHub
from app.repository.vault import read_raw
from tests.conftest import make_settings
from tests.integration.test_finance_extraction import CHECK, EXTRACT, READ, add_reports, go

LINES = ("net_sales", "materials_cost", "employee_cost", "net_fixed_assets", "power_fuel")
FIRMS = 20
LEADING = 0.90


class Figures(BaseModel):
    net_sales: float
    materials_cost: float
    employee_cost: float
    net_fixed_assets: float
    power_fuel: float


class YearFigures(BaseModel):
    current_year: Figures
    previous_year: Figures


class Leaders(BaseModel):
    firms: list[int]


class Meter:
    """Calls the model alone and counts what it costs."""

    def __init__(self, settings: Settings) -> None:
        self.client = ollama.Client(host=settings.ollama_host, timeout=settings.ollama_timeout_s)
        self.settings = settings
        self.tokens = self.calls = 0
        self.seconds = 0.0

    def ask[T: BaseModel](self, schema: type[T], prompt: str, room: int) -> T | None:
        started = time.perf_counter()
        options = {"temperature": 0, "seed": self.settings.ollama_seed, "num_ctx": 8192, "num_predict": room}
        raw = self.client.chat(
            model=self.settings.ollama_model,
            messages=[{"role": "user", "content": prompt}],
            format=schema.model_json_schema(),
            think=False,
            options=options,
        )
        self.seconds += time.perf_counter() - started
        self.tokens += (raw.prompt_eval_count or 0) + (raw.eval_count or 0)
        self.calls += 1
        try:
            return schema.model_validate_json(raw.message.content or "")
        except ValueError:
            return None

    def cost(self) -> dict[str, float]:
        return {"calls": self.calls, "tokens": self.tokens, "seconds": round(self.seconds, 1)}


def text_of(data: bytes) -> str:
    document = pypdfium2.PdfDocument(data)
    return "\n".join(document[i].get_textpage().get_text_range() for i in range(len(document)))


def right(value: float | None, want: Any) -> bool:
    return value is not None and abs(value - float(want)) < 0.005


async def figures(work: Path, meter: Meter) -> dict[str, Any]:
    """Fourteen annual reports; one unit is lakh and one figure is misprinted."""
    settings = make_settings(work)
    hub = ModelHub(Settings(_env_file=None), read_yaml(BACKEND_ROOT / "config" / "models.yaml"))
    services = build_services(settings, registry=Registry(settings.architecture_file).load(), models=hub)
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    truth = add_reports(services, misprint={"materials_cost": "9,999.99"})
    wanted = {k: v for k, v in truth.items() if k[2] in LINES}
    started = time.perf_counter()
    await go(services, state, READ + EXTRACT + CHECK)
    seconds = time.perf_counter() - started
    kept = services.store.find(Observation, company_id="co1", run_id=None, synthetic=True)
    agents = {(o.firm_id, o.fiscal_year, o.variable): float(o.value) for o in kept if o.stage == "resolved"}
    alone: dict[tuple[str, str, str], float] = {}
    documents = services.store.find(RawDocument, company_id="co1", run_id=None, synthetic=True)
    for document in documents:
        text = text_of(read_raw(settings, document.sha256))
        reply = meter.ask(
            YearFigures,
            "Read this annual report. For the current and the previous fiscal year return net sales (revenue from "
            "operations), cost of materials consumed, employee benefits expense, property plant and equipment, and "
            f"power and fuel, all in INR crore (1 crore = 100 lakh).\n\n{text}",
            400,
        )
        years = sorted({int(t[:4]) for t in text.split("March 31, ")[1:] if t[:4].isdigit()})
        if reply is None or not years:
            continue
        for year, found in ((years[-1], reply.current_year), (years[-1] - 1, reply.previous_year)):
            for name in LINES:
                # The later report is read last, so a reprinted figure replaces the first print.
                alone[(document.firm_id or "", f"FY{year}", name)] = getattr(found, name)
    services.compute.close()
    services.store.engine.dispose()
    return {
        "figures": len(wanted),
        "agents": float(np.mean([right(agents.get(k), v) for k, v in wanted.items()])),
        "alone": float(np.mean([right(alone.get(k), v) for k, v in wanted.items()])),
        "agents_wrong": sorted("/".join(k) for k, v in wanted.items() if not right(agents.get(k), v))[:20],
        "alone_wrong": sorted("/".join(k) for k, v in wanted.items() if not right(alone.get(k), v))[:20],
        "agents_seconds": round(seconds, 1),
        "agents_tokens": 0,
    }


def leaders(meter: Meter, seeds: list[int]) -> dict[str, Any]:
    """Which firms are truly efficient, from the same table of accounts."""
    ours, alone = [], []
    seconds = 0.0
    for shape in SHAPES:
        for seed in seeds:
            X, y, truth = shaped_industry(shape, FIRMS, seed=seed)
            started = time.perf_counter()
            flagged = {int(i) for i in vote(models_of(X, y), 0.75, 3)["leading"]}
            seconds += time.perf_counter() - started
            rows = "\n".join(f"{i}, {y[i]:.1f}, " + ", ".join(f"{v:.1f}" for v in X[i]) for i in range(FIRMS))
            reply = meter.ask(
                Leaders,
                "Below are 20 firms of one industry in INR crore: firm, net sales, materials, employee cost, net fixed "
                "assets, power and fuel. Larger firms are not automatically better. List the numbers of the firms "
                "whose true technical efficiency against the industry's production frontier is at least 0.90."
                f"\n\n{rows}",
                200,
            )
            named = set(reply.firms) if reply else set()
            for i in range(FIRMS):
                good = bool(truth[i] >= LEADING)
                ours.append((i in flagged, good))
                alone.append((i in named, good))
    return {"industries": len(SHAPES) * len(seeds), "agents": quality(ours), "alone": quality(alone)} | {
        "agents_seconds": round(seconds, 1)
    }


def quality(pairs: list[tuple[bool, bool]]) -> dict[str, float]:
    hits = sum(a and b for a, b in pairs)
    precision, recall = hits / max(1, sum(a for a, _ in pairs)), hits / max(1, sum(b for _, b in pairs))
    return {
        "precision": precision,
        "recall": recall,
        "f1": 2 * precision * recall / max(1e-9, precision + recall),
        "right": float(np.mean([a == b for a, b in pairs])),
    }


async def compare() -> dict[str, Any]:
    settings = Settings(_env_file=None)
    reader, analyst = Meter(settings), Meter(settings)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        read = await figures(Path(folder), reader)
    lead = leaders(analyst, [700, 701, 702])
    return {
        "model": settings.ollama_model,
        "documents": "synthetic",
        "figures": read | {"alone_cost": reader.cost()},
        "leading_firms": lead | {"alone_cost": analyst.cost()},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    found = json.dumps(asyncio.run(compare()), indent=2)
    if (out := parser.parse_args().out) is not None:
        out.write_text(found, encoding="utf-8")
    print(found)


if __name__ == "__main__":
    main()
