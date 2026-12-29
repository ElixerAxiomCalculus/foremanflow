"""A whole labelled synthetic run with the real agents, from imports to exports."""

import json

import pytest
from fastapi.testclient import TestClient

from app.assurance.accepted import accepted
from app.contracts import AnalysisResult, ChartSpec, Claim, ExportFile, Paragraph, ReportBlock, Verdict
from app.core.registry import Registry
from app.main import create_app
from scripts.synthetic_run import example_group
from tests.api.test_runs_api import drive
from tests.conftest import make_settings
from tests.doubles import FakeOllama, fill_with_doubles
from tests.fixtures.pdf import Sheet, pdf
from tests.fixtures.synthetic import company_body, panel_csv, plan_body


def leaflet(*lines):
    sheet = Sheet()
    for line in lines:
        sheet.line(line)
    return pdf([sheet])


def whole_run(make_services, tmp_path, body, ollama=None):
    registry = fill_with_doubles(Registry(make_settings(tmp_path).architecture_file).load())
    services = make_services(registry=registry, ollama=ollama)
    services.config.load("analysis").update(report_bootstrap_draws=40, bootstrap_draws=40, rts_draws=4, error_draws=8)
    client = TestClient(create_app(services=services), base_url="http://127.0.0.1")
    client.__enter__()
    group = example_group(client)
    files = {"file": ("panel.csv", panel_csv(), "text/csv")}
    client.post("/imports", files=files, data={"kind": "panel_template", "group_id": group, "synthetic": "true"})
    page = leaflet(
        "Synthetic Firm 03 notes for readers.",
        "The company uses in-line automated inspection across all its plants or main product lines.",
        "The company uses raceway super-finishing in one plant or product line.",
    )
    files = {"file": ("leaflet.pdf", page, "application/pdf")}
    kept = client.post(
        "/imports",
        files=files,
        data={"kind": "investor_presentation", "firm": "Synthetic Firm 03", "group_id": group, "synthetic": "true"},
    )
    assert kept.status_code == 201, kept.text
    company = client.post("/companies", json=body | {"group_id": group}).json()
    run = client.post("/runs", json={"company_id": company["company_id"], "offline": True}).json()["run_id"]
    drive(client, run, seconds=150)
    return services, client, run, kept


def rows(services, kind, run):
    return services.store.find(kind, run_id=run, synthetic=True)


def rebuild(prompt):
    """A well-behaved model: it joins the claim templates it was given."""
    parts = [p for p in json.loads(prompt[1]["content"]) if p.get("kind") == "claim"]
    return json.dumps({"sentences": [{"text": p["template"], "claim_keys": [p["key"]]} for p in parts]})


SHOWN = ("metric", "table", "chart", "comparison")
SHOWN_AS = {"card": "metric", "table": "table", "chart": "chart", "comparison": "comparison"}


def test_operating_company_report(make_services, tmp_path):
    services, client, run, _ = whole_run(
        make_services, tmp_path, company_body(technology={"inline_inspection": 1}), FakeOllama(rebuild)
    )
    claims, verdicts = rows(services, Claim, run), rows(services, Verdict, run)
    good = accepted(claims, verdicts)
    failed = {
        (c.template_id, v.checker, v.reason)
        for c in claims
        for v in verdicts
        if v.claim_id == c.id and v.decision != "pass"
    }
    assert not failed
    assert {c.claim_type for c in good} >= {"position", "peer", "gap", "caveat"} and all(c.references for c in good)
    blocks = sorted(rows(services, ReportBlock, run), key=lambda b: b.order)
    kinds = {b.block_type for b in blocks}
    assert {"text", "metric", "table", "chart", "comparison", "evidence", "caveat"} <= kinds
    assert any(b.content.get("writer") == "qwen" for b in blocks)
    charts = {c.chart: c for c in rows(services, ChartSpec, run)}
    assert {"frontier_plot", "cost_bridge", "gap_values", "plan_sweep", "capability_heatmap"} <= set(charts)
    assert "capability_behind" in {c.template_id for c in good}
    known = {c.key for c in good}
    assert all(set(b.claim_ids) <= known for b in blocks)
    prose = [b for b in blocks if b.block_type == "text" and b.content.get("sentences")]
    brief = next(b for b in prose if b.title == "Brief")
    told = {s["text"] for s in brief.content["sentences"]}
    for block in prose:
        assert all(s["text"].endswith((".", "!", "?")) for s in block.content["sentences"])
        if block.section == "position" and block is not brief:
            assert not told & {s["text"] for s in block.content["sentences"]}
    card = next(b for b in blocks if b.block_type == "metric" and b.title == "Cost score").content["rows"][0]
    assert float(card["low"]) <= float(card["value"]) <= float(card["high"]) and "raw" in card
    drawn = {b.content["chart"]: b.block_type for b in blocks if b.block_type in SHOWN}
    kinds_of = {r["id"]: SHOWN_AS[r["kind"]] for r in services.config.load("rules/charts")["charts"]}
    assert len(drawn) == sum(b.block_type in SHOWN for b in blocks) and drawn["cost_bridge"] == "chart"
    # A chart with too few rows is shown as a table.
    assert all(kind in (kinds_of[name], "table") for name, kind in drawn.items())
    page = client.get(f"/runs/{run}/report?format=html")
    assert page.status_code == 200 and "Synthetic test data" in page.text and page.text.count("<svg") >= 4
    assert "<script" not in page.text and "://" not in page.text.replace("http://www.w3.org", "")
    brief = client.get(f"/runs/{run}/report?depth=brief&format=pdf")
    assert brief.status_code == 200 and brief.content[:5] == b"%PDF-", brief.text[:300]
    formats = {(f.depth, f.format) for f in rows(services, ExportFile, run)}
    assert formats >= {("full", "html"), ("full", "json"), ("full", "csv"), ("brief", "html"), ("brief", "pdf")}
    client.__exit__(None, None, None)


def test_model_off_changes_no_figure(make_services, tmp_path):
    services, client, run, _ = whole_run(make_services, tmp_path, company_body(), FakeOllama(rebuild))
    with_model = {r.topic: (r.values, r.intervals) for r in rows(services, AnalysisResult, run)}
    claims = {c.key: c.rendered() for c in rows(services, Claim, run)}
    client.__exit__(None, None, None)
    (tmp_path / "off").mkdir()
    services.qwen.client = FakeOllama(up=False)
    services.qwen._up = None
    services.qwen.cache.clear()
    client = TestClient(create_app(services=services), base_url="http://127.0.0.1")
    with client:
        company = client.get(f"/runs/{run}").json()["company_id"]
        second = client.post("/runs", json={"company_id": company, "offline": True}).json()["run_id"]
        drive(client, second, seconds=150)
    without = {r.topic: (r.values, r.intervals) for r in rows(services, AnalysisResult, second)}
    assert without == with_model
    assert {c.key: c.rendered() for c in rows(services, Claim, second)} == claims
    assert {p.writer for p in rows(services, Paragraph, second)} == {"template"}


def test_plan_only_report(make_services, tmp_path):
    services, client, run, _ = whole_run(make_services, tmp_path, plan_body())
    report = client.get(f"/runs/{run}/report").json()
    text = json.dumps(report["blocks"])
    assert "plan scenarios" in text and "not yet calibrated" in text
    assert not [v for v in rows(services, Verdict, run) if v.decision != "pass"]
    client.__exit__(None, None, None)


@pytest.mark.parametrize("query", ["format=docx", "depth=long"])
def test_bad_report_options(make_services, query):
    with TestClient(create_app(services=make_services(doubles=True)), base_url="http://127.0.0.1") as client:
        assert client.get(f"/runs/none/report?{query}").status_code == 422
        assert client.get("/runs/none/report").status_code == 404
