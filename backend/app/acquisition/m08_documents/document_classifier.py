from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline

from app.contracts import DocumentLabel, ParsedDocument, RawDocument, Record, Result, ReviewItem, Task
from app.core.agent import BaseAgent, manifest
from app.core.context import Context
from app.core.settings import BACKEND_ROOT
from app.nlp.thresholds import band


@lru_cache
def model() -> Pipeline:
    """TF-IDF and logistic regression fitted on the reviewed seed phrases."""
    from app.core.config import read_yaml

    seeds = read_yaml(BACKEND_ROOT / "config" / "document_types.yaml")["types"]
    texts = [t for group in seeds.values() for t in group]
    labels = [name for name, group in seeds.items() for _ in group]
    pipe = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True), LogisticRegression(C=20, max_iter=1000)
    )
    return pipe.fit(texts, labels)


def document_type(text: str, rules: dict[str, list[str]]) -> tuple[str, float]:
    """Model score averaged with the share of keyword rules that match."""
    pipe = model()
    names = list(pipe.classes_)
    scores = np.array(pipe.predict_proba([text[:20000]])[0])
    for name, words in rules.items():
        hits = sum(w in text.lower() for w in words) / len(words)
        if hits:
            i = names.index(name)
            scores[i] = 0.5 * scores[i] + 0.5 * hits if hits > scores[i] else scores[i]
    best = int(scores.argmax())
    return names[best], float(scores[best])


def fiscal_period(text: str) -> str | None:
    """Most frequent year ending named in the text."""
    ends = re.findall(
        r"(?:year|period) ended\s+(?:on\s+)?(?:\w+\s+\d{1,2},?|\d{1,2}(?:st|nd|rd|th)?\s+\w+,?)\s+(20\d\d)", text, re.I
    )
    spans = [f"20{b[-2:]}" for _, b in re.findall(r"(20\d\d)\s*[-–]\s*(\d{2,4})\b", text)]
    years = ends or spans
    return f"FY{max(sorted(set(years)), key=lambda y: (years.count(y), y))}" if years else None


def statement_basis(text: str) -> Any:
    low = text.lower()
    alone, group = low.count("standalone"), low.count("consolidated")
    if alone == group:
        return "unknown"
    return "standalone" if alone > group else "consolidated"


class DocumentClassifier(BaseAgent):
    manifest = manifest(
        "M08.1",
        "Document Classifier",
        "small_model",
        "RawDocument ParsedDocument DocumentLabel",
        "DocumentLabel ReviewItem",
        "small",
    )
    sub_agents = {
        "Document type": document_type,
        "Fiscal period": fiscal_period,
        "Standalone or consolidated": statement_basis,
    }

    async def run(self, task: Task, ctx: Context) -> Result:
        done = {d.document_id for d in ctx.read(DocumentLabel)}
        files = {f.id: f for f in ctx.read(RawDocument)}
        parsed = [p for p in ctx.read(ParsedDocument) if p.document_id not in done]
        if not parsed and not done:
            return Result.missing("parsed documents")
        cut = band(ctx.config.load("thresholds"), "document_type")
        rules: dict[str, list[str]] = ctx.config.load("document_types")["rules"]
        out: list[Record] = []
        for doc in parsed:
            file = files.get(doc.document_id)
            text = "\n".join(p.text for p in doc.pages)
            name, score = document_type(text, rules)
            # A type given by the person who uploaded the file outranks the model.
            stated = file.doc_type if file and file.doc_type != "unknown" else None
            sure = stated is not None or cut.decide(score) == "accept"
            out.append(
                DocumentLabel(
                    document_id=doc.document_id,
                    doc_type=stated or name,
                    score=1.0 if stated else score,
                    period=(file.period if file else None) or fiscal_period(text),
                    basis=file.basis if file and file.basis != "unknown" else statement_basis(text),
                    decision="accept" if sure else "review",
                )
            )
            if not sure:
                out.append(
                    ReviewItem(
                        kind="document_type",
                        subject=doc.document_id,
                        raised_by="M08.1",
                        question=f"Is this document of type {name}?",
                        payload={"score": score, "suggested": name},
                    )
                )
        return Result.of(out)
