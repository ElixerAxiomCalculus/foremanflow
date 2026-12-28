from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from lxml import etree

from app.analysis.textrank import key_phrases
from app.contracts import Fact, Firm, Problem, RawDocument, Record, Result, Task, new_id
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.nlp.names import normalise_name
from app.nlp.text import short_quote
from app.repository.vault import read_raw

SOURCE = "EPO OPS"
NS = {"o": "http://ops.epo.org", "e": "http://www.epo.org/exchange"}


@dataclass
class Family:
    """One invention, however many offices published it."""

    family: str
    title: str
    first: date | None
    numbers: list[str] = field(default_factory=list)
    classes: list[str] = field(default_factory=list)
    applicants: list[str] = field(default_factory=list)


def read_portfolio(xml: bytes) -> tuple[list[Family], int]:
    """Patent families in a search reply and the total number of hits."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    root = etree.fromstring(xml, parser)
    search = root.find("o:biblio-search", NS)
    total = int(search.get("total-result-count", 0)) if search is not None else 0
    found: dict[str, Family] = {}
    for doc in root.iterfind(".//e:exchange-document", NS):
        number = f"{doc.get('country')}{doc.get('doc-number')}{doc.get('kind') or ''}"
        key = doc.get("family-id") or number
        titles = {t.get("lang"): (t.text or "") for t in doc.iterfind(".//e:invention-title", NS)}
        day = doc.findtext(".//e:publication-reference/e:document-id/e:date", None, NS)
        when = date(int(day[:4]), int(day[4:6]), int(day[6:8])) if day and len(day) == 8 else None
        family = found.setdefault(key, Family(key, titles.get("en") or next(iter(titles.values()), ""), when))
        family.numbers.append(number)
        if when and (family.first is None or when < family.first):
            family.first = when
        for c in doc.iterfind(".//e:patent-classification", NS):
            parts = [c.findtext(f"e:{p}", "", NS) for p in ("section", "class", "subclass", "main-group")]
            code = "".join(parts[:3])
            if len(code) == 4:
                family.classes.append(f"{code}{parts[3]}")
        # New applications carry only the international class at first.
        if not family.classes:
            texts = [t.text or "" for t in doc.iterfind(".//e:classification-ipcr/e:text", NS)]
            found_codes = [re.match(r"([A-H]\d\d[A-Z])\s*(\d+)", t) for t in texts]
            family.classes = [m[1] + m[2] for m in found_codes if m]
        family.applicants += [n.text or "" for n in doc.iterfind(".//e:applicant-name/e:name", NS)]
    for family in found.values():
        family.classes = sorted(set(family.classes))
        family.applicants = sorted(set(family.applicants))
    return list(found.values()), total


def class_profile(families: list[Family]) -> dict[str, float]:
    """Share of each four-character class; a family splits its weight over its classes."""
    count: Counter[str] = Counter()
    for f in families:
        heads = sorted({c[:4] for c in f.classes})
        for h in heads:
            count[h] += 1 / len(heads)  # type: ignore[assignment]
    total = sum(count.values())
    return {k: round(v / total, 6) for k, v in sorted(count.items())} if total else {}


def claim_summary(families: list[Family]) -> list[str]:
    return key_phrases([f.title for f in families])


def held_by(family: Family, names: set[str]) -> bool:
    """A search for a name also finds longer names; only the firm itself counts."""
    return any(normalise_name(re.sub(r"\[\w\w\]\s*$", "", a)) in names for a in family.applicants)


def fact(
    file: RawDocument,
    topic: str,
    subject: str,
    text: str,
    ref: str,
    values: dict[str, Any],
    dated: date | None = None,
) -> Fact:
    return Fact(
        id=new_id(),
        firm_id=file.firm_id,
        document_id=file.id,
        tier=file.tier,
        company_id=file.company_id,
        subject=subject,
        topic=topic,
        statement=text,
        quote=short_quote(text) if topic == "patent" else "",
        source_ref=ref,
        dated=dated,
        values=values,
    )


class PatentAgent(BaseAgent):
    manifest = manifest("M14.2", "Patent Agent", "worker", "RawDocument Fact Firm", "Fact")
    sub_agents = {
        "Portfolio fetch": read_portfolio,
        "Patent-class profile": class_profile,
        "Claim summary": claim_summary,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        files = [f for f in ctx.read(RawDocument) if f.doc_type == "patents" and f.firm_id]
        if not files:
            return Result.missing("patent files")
        names = {f.firm_id: {normalise_name(n) for n in (f.name, *f.aliases)} for f in ctx.read(Firm)}
        stored: dict[str, dict[str, Fact]] = defaultdict(dict)
        profiles: dict[str, Fact] = {}
        for f in ctx.read(Fact):
            if f.topic == "patent" and f.values.get("source") == SOURCE:
                stored[str(f.firm_id)][f.values["family"]] = f
            elif f.topic == "patent_profile" and f.values.get("source") == SOURCE:
                profiles[str(f.firm_id)] = f
        waiting: dict[str, list[RawDocument]] = defaultdict(list)
        for file in files:
            firm = str(file.firm_id)
            if firm not in profiles or file.id not in profiles[firm].values["documents"]:
                waiting[firm].append(file)
        out: list[Record] = []
        problems = []
        for firm, new in waiting.items():
            wanted = names.get(firm) or {normalise_name(firm.replace("-", " "))}
            made: dict[str, Fact] = {}
            total = read = 0
            for file in new:
                try:
                    families, hits = read_portfolio(read_raw(ctx.settings, file.sha256))
                except (etree.XMLSyntaxError, ValueError):
                    problems.append(Problem(code="unreadable", message="The patent file is not valid", subject=file.id))
                    continue
                total = max(total, hits)
                read += sum(len(found.numbers) for found in families)
                for found in families:
                    if held_by(found, wanted):
                        made[found.family] = self._family(
                            file, found, made.get(found.family), stored[firm].get(found.family)
                        )
            if made:
                profile = self._profile(new, list((stored[firm] | made).values()), total, profiles.get(firm))
                profile.values["complete"] = read >= total
                out += [*made.values(), profile]
            elif firm not in profiles and not any(p.subject in {f.id for f in new} for p in problems):
                text = f"None of the {total} publications found names the firm, so its patents stay unknown"
                problems.append(Problem(code="no_match", message=text, subject=firm))
        return Result.of(out, problems)

    def _family(self, file: RawDocument, f: Family, made: Fact | None, stored: Fact | None) -> Fact:
        """One fact for each invention; a later answer extends the stored one."""
        old = made or stored
        past = old.values if old else {"numbers": [], "classes": [], "applicants": []}
        values = {
            "family": f.family,
            "numbers": sorted({*past["numbers"], *f.numbers}),
            "classes": sorted({*past["classes"], *f.classes}),
            "applicants": sorted({*past["applicants"], *f.applicants}),
            "source": SOURCE,
        }
        first = min([d for d in (f.first, old.dated if old else None) if d], default=None)
        new = fact(file, "patent", f.numbers[0], f.title, f"{SOURCE} {f.numbers[0]}", values, first)
        return new.model_copy(update={"supersedes": stored.id}) if stored else new

    def _profile(self, files: list[RawDocument], kept: list[Fact], total: int, old: Fact | None) -> Fact:
        families = [Family(k.values["family"], k.statement, k.dated, classes=k.values["classes"]) for k in kept]
        years = Counter(str(f.first.year) for f in families if f.first)
        values = {
            "shares": class_profile(families),
            "families": len(families),
            "hits": total,
            "years": dict(sorted(years.items())),
            "themes": claim_summary(families),
            "source": SOURCE,
            "documents": [*(old.values["documents"] if old else []), *[f.id for f in files]],
        }
        said = f"{len(families)} patent families read; the search found {total} publications"
        new = fact(files[-1], "patent_profile", "portfolio", said, f"{SOURCE} search", values)
        return new.model_copy(update={"supersedes": old.id}) if old else new
