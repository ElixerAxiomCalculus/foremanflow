import asyncio
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import create_app
from tests.conftest import make_profile
from tests.doubles import FakeOllama

APPROVE = {"decision": "approve"}


@pytest.fixture
def client(make_services):
    services = make_services(doubles=True)
    services.store.add([make_profile()])
    with TestClient(create_app(services=services), base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        c.services = services
        yield c


def until(client, run_id, *statuses, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        body = client.get(f"/runs/{run_id}").json()
        if body["status"] in statuses:
            return body
        time.sleep(0.05)
    raise AssertionError(body)


def drive(client, run_id, seconds=90):
    for gate in ("C1", "C2", "C3"):
        body = until(client, run_id, "waiting", "finished", seconds=seconds)
        assert body["pending_approval"]["gate"] == gate
        assert client.post(f"/runs/{run_id}/approvals/{gate}", json=APPROVE).status_code == 202
        until(client, run_id, "running", "waiting", "finished", seconds=seconds)
    return until(client, run_id, "finished", seconds=seconds)


def test_health_and_agents(client):
    health = client.get("/health").json()
    assert health["store"] == "up" and health["qwen"] == "template mode"
    assert health["sources"]["epo_ops"] == "not configured"
    agents = client.get("/agents").json()
    assert (agents["built"], agents["total"]) == (125, 125)


def test_health_asks_ollama_in_the_loop_of_the_runs(client):
    used = []

    class Listening(FakeOllama):
        async def list(self):
            used.append(threading.current_thread().name)
            return await super().list()

    services = client.app.state.services
    services.qwen.client, services.qwen._up = Listening(up=True), None
    assert client.get("/health").json()["qwen"] == "up"
    assert used == ["runs"]


def test_run_through_the_api_with_events(client):
    first = client.post("/runs", json={"company_id": "co1", "offline": True}, headers={"Idempotency-Key": "k1"})
    again = client.post("/runs", json={"company_id": "co1", "offline": True}, headers={"Idempotency-Key": "k1"})
    assert first.status_code == 202 and first.json()["run_id"] == again.json()["run_id"]
    run_id = first.json()["run_id"]
    until(client, run_id, "waiting")
    assert client.post(f"/runs/{run_id}/approvals/C2", json=APPROVE).status_code == 409
    drive(client, run_id)
    lines = client.get(f"/runs/{run_id}/events").text.splitlines()
    ids = [int(x[4:]) for x in lines if x.startswith("id: ")]
    assert ids == sorted(ids) and lines.count("event: end") == 1
    middle = ids[len(ids) // 2]
    rest = client.get(f"/runs/{run_id}/events", headers={"Last-Event-ID": str(middle)}).text.splitlines()
    assert [int(x[4:]) for x in rest if x.startswith("id: ")] == [i for i in ids if i > middle]
    steps = [json.loads(x[6:]) for x in lines if x.startswith("data: ")]
    assert {s["step"] for s in steps if s.get("kind") == "step"} == set(range(1, 14))


def test_errors_have_one_shape(client):
    for reply, status, code in (
        (client.get("/runs/none"), 404, "not_found"),
        (client.post("/runs", json={"company_id": "none"}), 404, "not_found"),
        (client.post("/runs", json={"company_id": "co1", "seed": -1}), 422, "invalid_field"),
        (client.get("/nothing"), 404, "not_found"),
    ):
        body = reply.json()
        assert reply.status_code == status and body["code"] == code
        assert set(body) == {"code", "message", "details", "request_id"}


def test_token_is_needed_once_it_is_real(make_services):
    services = make_services(doubles=True, settings={"api_token": SecretStr("synthetic-token")})
    with TestClient(create_app(services=services), base_url="http://127.0.0.1") as client:
        assert client.get("/health").status_code == 401
        good = {"Authorization": "Bearer synthetic-token"}
        assert client.get("/health", headers=good).status_code == 200


def test_companies_and_runs_are_listed(client):
    client.services.store.add([make_profile().model_copy(update={"id": "p2", "company_id": "co2", "name": "Second"})])
    client.post("/companies", json={"company_id": "co2", "name": "Second again", "synthetic": True})
    body = client.get("/companies").json()
    assert body["total"] == 2 and [c["company_id"] for c in body["companies"]] == ["co2", "co1"]
    assert (body["companies"][0]["name"], body["companies"][0]["version"]) == ("Second again", 2)
    made = [
        client.post("/runs", json={"company_id": c, "offline": True}).json()["run_id"] for c in ("co1", "co2", "co1")
    ]
    for run_id in made:
        until(client, run_id, "waiting")
    every = client.get("/runs").json()
    assert every["total"] == 3 and [r["run_id"] for r in every["runs"]] == made[::-1]
    assert every["runs"][0]["pending_gate"] == "C1"
    mine = client.get("/runs?company_id=co1&status=waiting&limit=1&offset=1").json()
    assert mine["total"] == 2 and [r["run_id"] for r in mine["runs"]] == [made[0]]
    assert client.get("/runs?status=lost").status_code == 422 and client.get("/runs?limit=0").status_code == 422


def test_waiting_run_is_cancelled_for_good(client):
    run_id = client.post("/runs", json={"company_id": "co1", "offline": True}).json()["run_id"]
    until(client, run_id, "waiting")
    assert client.post(f"/runs/{run_id}/cancel").json()["status"] == "cancelled"
    assert client.post(f"/runs/{run_id}/cancel").status_code == 200
    assert client.post(f"/runs/{run_id}/approvals/C1", json=APPROVE).status_code == 409
    body = client.get(f"/runs/{run_id}").json()
    assert body["status"] == "cancelled" and body["pending_approval"] is None
    assert client.get(f"/runs/{run_id}/events").text.count("event: end") == 1
    assert client.post("/runs/none/cancel").status_code == 404


def test_moving_run_is_cancelled_and_does_not_come_back(client, monkeypatch):
    begun = threading.Event()
    agent = client.services.registry.get("M04.1")

    async def slow(task, ctx):
        begun.set()
        await asyncio.sleep(60)

    monkeypatch.setattr(agent, "run", slow)
    run_id = client.post("/runs", json={"company_id": "co1", "offline": True}).json()["run_id"]
    if not begun.wait(5):
        until(client, run_id, "waiting")
        client.post(f"/runs/{run_id}/approvals/C1", json=APPROVE)
        assert begun.wait(10)
    started = time.time()
    assert client.post(f"/runs/{run_id}/cancel").json()["status"] == "cancelled"
    assert time.time() - started < 5
    time.sleep(0.5)
    assert client.get(f"/runs/{run_id}").json()["status"] == "cancelled"
    assert run_id not in {s.run_id for s in client.services.store.runs(("queued", "running", "resuming"))}


def test_finished_run_cannot_be_cancelled(client):
    run_id = client.post("/runs", json={"company_id": "co1", "offline": True}).json()["run_id"]
    drive(client, run_id)
    assert client.post(f"/runs/{run_id}/cancel").status_code == 409
    assert client.get(f"/runs/{run_id}").json()["status"] == "finished"
