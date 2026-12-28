"""Golden synthetic examples for the link, note and patent agents on the real small models."""

from decimal import Decimal
from pathlib import Path

import pytest

from app.analysis.m18_technology.portfolio_proximity_engine import text_distance
from app.contracts import TechObservation
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT
from app.domain.m12_finance.related_party_extractor import group_purchases, group_sales, royalties
from app.domain.m13_company.profile_builder import places_of, products_of
from app.nlp.statements import Row, match_rows
from app.nlp.thresholds import band
from app.repository.m10_entity_graph.supply_chain_graph_builder import supplier_pairs
from app.repository.m10_entity_graph.technology_graph_builder import process_edges

GOLDEN = read_yaml(Path(__file__).parent / "links.yaml")
CONFIG = BACKEND_ROOT / "config"
THRESHOLDS = read_yaml(CONFIG / "thresholds.yaml")

pytestmark = pytest.mark.models


def test_supplier_and_buyer(real_hub):
    rules = read_yaml(CONFIG / "rules" / "supply_chain.yaml")
    wrong = []
    for text, want in GOLDEN["supply"]:
        names = list(dict.fromkeys(s.text for s in real_hub.entities(text, ["company"], 0.5)))
        got = [list(p) for p in supplier_pairs(real_hub, text, names, rules, band(THRESHOLDS, "relation"))]
        if got != ([want] if want else []):
            wrong.append((text, names, got))
    assert not wrong


def test_processes_and_machines(real_hub):
    rows = [
        TechObservation(firm_id="a", capability=str(i), level=2, quote=q)
        for i, (q, _) in enumerate(GOLDEN["processes"])
    ]
    found = process_edges(real_hub, rows)
    wrong = [
        (quote, want)
        for i, (quote, want) in enumerate(GOLDEN["processes"])
        if not any(a == f"technology:{i}" and want in b for a, b in found)
    ]
    assert not wrong


def test_like_portfolios_are_closer(real_hub):
    for a, b, c in GOLDEN["portfolios"]:
        first, near, far = (real_hub.embed(x) for x in (a, b, c))
        assert text_distance(first, near) < text_distance(first, far)


def test_related_party_lines(real_hub):
    table = read_yaml(CONFIG / "rules" / "company.yaml")["related_party"]
    lines = group_purchases(table) | royalties(table) | group_sales(table)
    want = {variable: label for label, variable in GOLDEN["related_party"]}
    rows = [Row(label=label, cells=[Decimal(1)]) for label in want.values()]
    found = match_rows(
        rows,
        lines,
        THRESHOLDS["match_weights"],
        band(THRESHOLDS, "row_match"),
        lambda names, labels: (real_hub.embed(names) @ real_hub.embed(labels).T).clip(0, 1),
    )
    assert {m.variable: m.row.label for m in found} == want


def test_products_and_places(real_hub):
    read = {"products": products_of, "places": places_of}
    found = [(text, set(read[kind](real_hub, text)), set(want)) for text, kind, want in GOLDEN["profile"]]
    assert not [f for f in found if f[1] != f[2]]
