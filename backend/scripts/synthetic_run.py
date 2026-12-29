"""Drives the real application through its API with the labelled synthetic industry."""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).parents[1]))

from app.core.bootstrap import build_services
from app.core.context import Services
from app.core.registry import Registry
from app.core.settings import Settings
from app.main import create_app
from app.repository.db.peer_groups import EXAMPLE
from tests.doubles import fill_with_doubles
from tests.fixtures.pdf import Sheet, pdf
from tests.fixtures.synthetic import panel_csv

STOPPED = "http://127.0.0.1:9"
LEAFLET = (
    "Synthetic Firm 03 notes for readers.",
    "The company uses in-line automated inspection across all its plants or main product lines.",
    "The company uses raceway super-finishing in one plant or product line.",
)


@contextmanager
def application(settings: Settings) -> Iterator[tuple[TestClient, Services]]:
    """The whole service in this process, on its own data folder."""
    registry = Registry(settings.architecture_file).load()
    if registry.missing():
        fill_with_doubles(registry)
    services = build_services(settings, registry=registry)
    try:
        with TestClient(create_app(services=services), base_url="http://127.0.0.1") as client:
            yield client, services
    finally:
        services.models.close()
        services.compute.close()
        services.qwen.cache.close()
        services.store.engine.dispose()


def leaflet() -> bytes:
    sheet = Sheet()
    for line in LEAFLET:
        sheet.line(line)
    return pdf([sheet])


def example_group(client: TestClient) -> str:
    """The peer group of the synthetic example, made on first use."""
    answer = client.post("/peer-groups", json={"name": EXAMPLE, "synthetic": True})
    answer.raise_for_status()
    return str(answer.json()["group_id"])


def import_industry(client: TestClient) -> None:
    group = example_group(client)
    files: dict[str, Any] = {"file": ("synthetic-panel.csv", panel_csv(), "text/csv")}
    kept = client.post("/imports", files=files, data={"kind": "panel_template", "group_id": group, "synthetic": "true"})
    kept.raise_for_status()
    files = {"file": ("synthetic-leaflet.pdf", leaflet(), "application/pdf")}
    data = {"kind": "investor_presentation", "firm": "Synthetic Firm 03", "group_id": group, "synthetic": "true"}
    client.post("/imports", files=files, data=data).raise_for_status()


def wait(client: TestClient, run_id: str, wanted: tuple[str, ...], seconds: int) -> dict[str, Any]:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        body: dict[str, Any] = client.get(f"/runs/{run_id}").json()
        if body["status"] in wanted:
            return body
        if body["status"] in ("failed", "cancelled"):
            raise RuntimeError(f"run stopped: {body}")
        time.sleep(0.2)
    raise TimeoutError(f"run {run_id} did not reach {wanted}")


def start(client: TestClient, company_id: str) -> str:
    answer = client.post("/runs", json={"company_id": company_id, "offline": True})
    answer.raise_for_status()
    return str(answer.json()["run_id"])


def approve_all(client: TestClient, run_id: str, seconds: int = 600) -> list[str]:
    """Approve each gate as it opens; returns the gates in order."""
    gates: list[str] = []
    while True:
        body = wait(client, run_id, ("waiting", "finished"), seconds)
        if body["status"] == "finished":
            return gates
        gate = body["pending_approval"]["gate"]
        if gate not in gates:
            client.post(f"/runs/{run_id}/approvals/{gate}", json={"decision": "approve"}).raise_for_status()
            gates.append(gate)
        time.sleep(0.2)


def whole_run(client: TestClient, body: dict[str, Any]) -> tuple[str, str, list[str]]:
    """Company, run and the gates passed."""
    company = client.post("/companies", json={"group_id": example_group(client)} | body)
    company.raise_for_status()
    company_id = str(company.json()["company_id"])
    run_id = start(client, company_id)
    return company_id, run_id, approve_all(client, run_id)
