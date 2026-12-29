"""B1 gate: a labelled synthetic panel runs end to end to a JSON report."""

from fastapi.testclient import TestClient

from app.contracts import AnalysisResult, PanelSnapshot
from app.core.registry import Registry
from app.main import create_app
from scripts.synthetic_run import example_group
from tests.api.test_runs_api import drive
from tests.doubles import fill_with_doubles
from tests.fixtures.synthetic import company_body, panel_csv

THIN = ("M01", "M02", "M03", "M07", "M09", "M16", "M24", "M25")


def test_synthetic_panel_reaches_a_json_report(make_services, tmp_path):
    from tests.conftest import make_settings

    registry = Registry(make_settings(tmp_path).architecture_file).load(THIN)
    services = make_services(registry=fill_with_doubles(registry))
    services.config.load("analysis").update(report_bootstrap_draws=40, bootstrap_draws=40, rts_draws=4, error_draws=8)
    with TestClient(create_app(services=services), base_url="http://127.0.0.1") as client:
        group = example_group(client)
        files = {"file": ("panel.csv", panel_csv(), "text/csv")}
        saved = client.post(
            "/imports", files=files, data={"kind": "panel_template", "group_id": group, "synthetic": "true"}
        ).json()
        assert saved["status"] == "ok" and saved["records"] > 1000 and not saved["problems"]
        company = client.post("/companies", json=company_body(group_id=group)).json()
        assert company["warnings"] == []
        run = client.post("/runs", json={"company_id": company["company_id"], "offline": True}).json()
        assert client.get(f"/runs/{run['run_id']}/report").status_code == 409
        drive(client, run["run_id"], seconds=120)
        report = client.get(f"/runs/{run['run_id']}/report").json()
        assert report["synthetic"] and report["snapshot_id"].startswith("snap-") and report["blocks"]
        snapshot = services.store.find(PanelSnapshot, run_id=run["run_id"])[-1]
        assert len(snapshot.rows) == 40 and snapshot.coverage == 1.0
        found = {r.topic: r for r in services.store.find(AnalysisResult, run_id=run["run_id"])}
        assert {"model", "envelopment", "noise_aware", "uncertainty"} <= set(found)
        score = found["envelopment"].values["company"]["actual"]["theta"]
        low, high = found["uncertainty"].intervals["company"]
        assert 0 < low <= high <= score + 1e-9 < 1.5
        source = client.get(f"/evidence/{next(iter(snapshot.lineage.values()))[0]}").json()
        assert source["source"] == "synthetic-report.pdf" and source["page"].startswith("p. ")
