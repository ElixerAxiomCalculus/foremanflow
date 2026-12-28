from __future__ import annotations

from typing import Any

from scipy.stats import beta

from app.contracts import FetchJob, Firm, IndustryScope, Record, Result, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.names import normalise_name


def rank_sources(names: list[str], table: dict[str, Any], history: dict[str, tuple[float, float]]) -> list[str]:
    """Tier first, then the cautious success rate under a Beta prior."""

    def rate(name: str) -> float:
        good, bad = history.get(name, (0.0, 0.0))
        return float(beta.ppf(0.25, 2 + good, 1 + bad))

    return sorted(names, key=lambda n: (table[n]["tier"], -rate(n), n))


def api_first(names: list[str], table: dict[str, Any]) -> list[str]:
    return sorted(names, key=lambda n: table[n]["kind"] != "api")


def fallback_chain(names: list[str]) -> tuple[str | None, list[str]]:
    return (names[0], names[1:]) if names else (None, [])


def build_request(source: dict[str, Any], words: dict[str, str]) -> tuple[str, dict[str, str]] | None:
    """Fill the reviewed request template; None when a word is missing."""
    spec = source.get("request")
    if spec is None:
        return None
    text = spec["url"] + "".join(map(str, spec["params"].values()))
    if any("{" + k + "}" in text and not v for k, v in words.items()):
        return None

    def put(value: str) -> str:
        for key, word in words.items():
            value = value.replace("{" + key + "}", word)
        return value

    return put(spec["url"]), {k: put(str(v)) for k, v in spec["params"].items()}


class SourceRouter(BaseAgent):
    manifest = manifest("M06.3", "Source Router", "worker", "FetchJob Firm IndustryScope", "FetchJob")
    sub_agents = {"Tier ranking": rank_sources, "API-first rule": api_first, "Fallback chain": fallback_chain}

    async def run(self, task: Task, ctx: Context) -> Result:
        table = ctx.config.load("sources")
        store = ctx.services.store
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        scope = ctx.latest(IndustryScope)
        hs = next((c.code for c in scope.codes if c.system == "HS"), "") if scope else ""
        history = {n: (store.counter(f"good:{n}"), store.counter(f"bad:{n}")) for n in table["sources"]}
        out: list[Record] = []
        for job in [j for j in ctx.read(FetchJob) if j.source_id == "unrouted" and j.status == "planned"]:
            names = api_first(
                rank_sources(table["topic_order"].get(job.topic, []), table["sources"], history), table["sources"]
            )
            ready = [n for n in names if ctx.services.fetcher.configured(n)]
            chosen, others = fallback_chain(ready)
            if chosen is None:
                status, reason = (
                    ("not_configured", "no key for " + ", ".join(names)) if names else ("denied", "no reviewed source")
                )
                out.append(job.revise(source_id=names[0] if names else "none", status=status, reason=reason))
                continue
            firm = firms.get(job.firm_id or "")
            words = {
                "query": job.question,
                "indicator": job.question,
                "firm": firm.name if firm else "",
                # Registers write Ltd, Limited or nothing, so the legal form is left out.
                "applicant": normalise_name(firm.name) if firm else "",
                "hs": hs,
                "cik": firm.identifiers.get("cik", "").zfill(10) if firm and firm.identifiers.get("cik") else "",
                "year": str(ctx.clock.today().year - 2),
            }
            request = build_request(table["sources"][chosen], words)
            if request is None:
                out.append(
                    job.revise(source_id=chosen, status="failed", reason="an identifier for the request is missing")
                )
                continue
            tier = table["sources"][chosen]["tier"]
            out.append(job.revise(source_id=chosen, url=request[0], params=request[1], tier=tier, fallbacks=others))
        return Result.of(out)
