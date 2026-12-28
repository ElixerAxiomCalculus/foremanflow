import pytest
from fastapi.testclient import TestClient

from app.contracts import CodeMatch, IndustryScope, Peer, RunState, VariableSet
from app.main import create_app
from tests.conftest import make_profile

MINE = {"company_id": "co1", "run_id": "r1", "synthetic": True}
CODE = {"system": "NIC", "code": "2814", "description": "Bearings", "score": 1}


@pytest.fixture
def client(make_services):
    services = make_services(doubles=True)
    services.store.add(
        [
            make_profile(),
            IndustryScope(product="ball bearings", codes=[CodeMatch(**CODE)], **MINE),
            VariableSet(inputs=["materials_cost"], outputs=["net_sales"], **MINE),
            Peer(firm_id="firm-a", name="Synthetic Firm A", **MINE),
        ]
    )
    with TestClient(create_app(services=services), base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        c.store = services.store
        yield c


def send(client, gate, edits):
    client.store.save_run(RunState(id="r1", status="waiting", pending_gate=gate, **MINE))
    return client.post(f"/runs/r1/approvals/{gate}", json={"decision": "edit", "edits": edits})


@pytest.mark.parametrize(
    ("gate", "edits", "field"),
    [
        ("C1", {"codes": "x"}, "codes"),
        ("C1", {"codes": ["2814"]}, "codes.0"),
        ("C1", {"codes": [{"system": "NIC", "code": "2814"}]}, "codes.0.description"),
        ("C1", {"codes": [CODE | {"system": "SIC"}]}, "codes.0.system"),
        ("C1", {"codes": None}, "codes"),
        ("C1", {"product": 5}, "product"),
        ("C1", {"inputs": 5}, "inputs"),
        ("C1", {"inputs": "materials_cost"}, "inputs"),
        ("C1", {"outputs": [["net_sales"]]}, "outputs.0"),
        ("C2", {"include": 5}, "include"),
        ("C2", {"include": "firm-a"}, "include"),
        ("C2", {"exclude": [{"firm_id": "firm-a"}]}, "exclude.0"),
    ],
)
def test_edits_of_a_wrong_shape_are_refused_and_the_run_waits(client, gate, edits, field):
    answer = send(client, gate, edits)
    body = answer.json()
    assert (answer.status_code, body["code"]) == (422, "invalid_field")
    assert field in {f["field"] for f in body["details"]["findings"]}
    state = client.store.run("r1")
    assert (state.status, state.pending_gate) == ("waiting", gate)


@pytest.mark.parametrize(
    ("gate", "edits"),
    [
        ("C1", {"product": "roller bearings", "codes": [CODE], "inputs": ["power_fuel"], "outputs": ["net_sales"]}),
        ("C2", {"include": ["firm-a"], "exclude": []}),
    ],
)
def test_edits_of_the_right_shape_are_taken(client, gate, edits):
    assert send(client, gate, edits).status_code == 202
