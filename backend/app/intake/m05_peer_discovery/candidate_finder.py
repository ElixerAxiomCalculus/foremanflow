from __future__ import annotations

import io
import re
from collections import Counter

import pandas as pd

from app.contracts import (
    Chunk,
    DocumentLabel,
    Firm,
    IndustryPack,
    IndustryScope,
    Observation,
    Peer,
    Problem,
    RawDocument,
    Record,
    Result,
    Task,
)
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.ids import slug
from app.operations.packs import industry_of, newest, usable
from app.repository.vault import read_raw

IDENTIFIERS = ("cin", "lei", "cik")
DETAILS = ("name", "country", "identifiers", "codes", "description")
LEGAL_NAME = re.compile(r"(?:[A-Z][\w&-]+\s+){1,5}(?:Private Limited|Limited|Ltd|Inc|Corporation|GmbH|PLC|AG|AB)\b")


def by_code(firms: list[Firm], codes: list[str]) -> list[str]:
    """Firms filed under one of the industry codes."""
    return [
        f.firm_id for f in firms if any(have.startswith(c) or c.startswith(have) for have in f.codes for c in codes)
    ]


def read_peer_list(data: bytes, source: str) -> list[Firm]:
    """Association or hand-made list: firm, country, identifiers, codes, description."""
    frame = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, encoding="utf-8-sig")
    out = []
    for row in frame.to_dict("records"):
        name = str(row.get("firm", "")).strip()
        if not name:
            continue
        out.append(
            Firm(
                firm_id=slug(name),
                name=name,
                country=row.get("country") or None,
                identifiers={k: row[k].strip() for k in IDENTIFIERS if row.get(k, "").strip()},
                codes=[c.strip() for c in row.get("codes", "").split(";") if c.strip()],
                description=row.get("description", ""),
                source_ref=row.get("source") or source,
            )
        )
    return out


def mentions(texts: list[str], firms: list[Firm]) -> tuple[Counter[str], Counter[str]]:
    """Passages that name each known firm, and full legal names not known yet."""
    known: Counter[str] = Counter()
    low = [t.lower() for t in texts]
    for firm in firms:
        known[firm.firm_id] = sum(firm.name.lower() in t for t in low)
    fresh: Counter[str] = Counter()
    names = {slug(f.name) for f in firms}
    for text in texts:
        for name in {re.sub(r"\s+", " ", m[0]).strip(" .") for m in LEGAL_NAME.finditer(text)}:
            if slug(name) not in names:
                fresh[name] += 1
    return +known, fresh


class CandidateFinder(BaseAgent):
    manifest = manifest(
        "M05.1",
        "Candidate Finder",
        "worker",
        "IndustryScope Firm RawDocument Chunk DocumentLabel Observation Peer IndustryPack",
        "Firm Peer",
    )
    sub_agents = {
        "Industry-code search": by_code,
        "Association lists": read_peer_list,
        "News and web mentions": mentions,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        firms = {f.firm_id: f for f in ctx.read(Firm)}
        files = ctx.read(RawDocument)
        out: list[Record] = []
        for file in [f for f in files if f.doc_type == "peer_list"]:
            for firm in read_peer_list(read_raw(ctx.settings, file.sha256), f"upload:{file.sha256[:12]}"):
                old = firms.get(firm.firm_id)
                if old is None:
                    out.append(firm)
                elif richer(firm, old):
                    firm = old.revise(**{k: getattr(firm, k) or getattr(old, k) for k in DETAILS})
                    out.append(firm)
                else:
                    firm = old
                firms[firm.firm_id] = firm
        scope = ctx.latest(IndustryScope)
        found: dict[str, list[str]] = {}
        for firm_id in by_code(list(firms.values()), [c.code for c in scope.codes] if scope else []):
            found.setdefault(firm_id, []).append("industry code")
        for file in files:
            if file.firm_id and file.company_id is None:
                found.setdefault(file.firm_id, []).append(file.doc_type.replace("_", " "))
                if file.firm_id not in firms:
                    firm = Firm(firm_id=file.firm_id, name=file.title or file.firm_id, source_ref=file.origin)
                    firms[file.firm_id] = firm
                    out.append(firm)
        for o in ctx.read(Observation):
            if o.company_id is None and o.firm_id in firms and "stored figures" not in found.setdefault(o.firm_id, []):
                found[o.firm_id].append("stored figures")
        labels = {d.document_id: d.doc_type for d in ctx.read(DocumentLabel)}
        texts = [
            c.text for c in ctx.read(Chunk) if labels.get(c.document_id) in ("news", "market_report", "company_page")
        ]
        known, fresh = mentions(texts, list(firms.values()))
        for firm_id in known:
            found.setdefault(firm_id, []).append("news and web")
        for name, count in fresh.most_common(30):
            if count >= 2:
                firm = Firm(firm_id=slug(name), name=name, source_ref="named in stored documents")
                out.append(firm)
                firms[firm.firm_id] = firm
                found[firm.firm_id] = ["news and web"]
        problems = []
        pack = newest(ctx.read(IndustryPack), industry_of(scope))
        if usable(pack, ctx.clock.today()) and pack:
            for row in pack.body["peers"]:
                if row["firm_id"] in firms:
                    found.setdefault(row["firm_id"], []).append("industry pack")
        elif pack:
            message = f"Industry pack {pack.version} has expired or changed; approve the peers again to renew it"
            problems.append(Problem(code="pack_expired", message=message, subject=pack.industry))
        have = {p.firm_id for p in ctx.read(Peer)}
        ways = {k: list(dict.fromkeys(v)) for k, v in found.items()}
        out += [
            Peer(firm_id=k, name=firms[k].name, found_by=ways[k]) for k in sorted(ways) if ways[k] and k not in have
        ]
        if not ways:
            message = "No candidate firm is stored; import a peer list, a panel or reports"
            problems.append(Problem(code="no_candidates", message=message))
        return Result.of(out, problems)


def richer(new: Firm, old: Firm) -> bool:
    return any(getattr(new, k) and getattr(new, k) != getattr(old, k) for k in DETAILS)
