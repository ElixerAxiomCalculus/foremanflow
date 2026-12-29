"""Chart checks, follow-up answers, drift, corrections and industry packs."""

import copy
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.contracts import (
    ApprovalRecord,
    ChartSpec,
    Claim,
    CodeMatch,
    ControlNote,
    Evidence,
    Firm,
    IndustryPack,
    IndustryScope,
    Paragraph,
    Peer,
    ReviewItem,
    RunState,
    SlotRef,
    Taxonomy,
    VariableSet,
    Verdict,
)  # fmt: skip
from app.core.clock import Clock
from app.core.runner import Job, Runner
from app.delivery.m23_visualisation.chart_spec_builder import cost_bridge, plan_sweep
from app.delivery.m23_visualisation.visual_checker import contrast, faults
from app.delivery.m24_report.follow_up_answerer import best_claims, question_router, stored_result_lookup
from app.main import create_app
from app.operations.m25_observability.drift_monitor import accuracy_trend, source_failures, stability_index
from app.operations.m26_industry_packs.correction_learner import rule_updates
from app.operations.packs import intact, usable
from tests.conftest import make_profile
from tests.doubles import FakeOllama

MINE = {"company_id": "co1", "run_id": "r1", "synthetic": True}
SWEEP = [{"sales": 100 + 20 * i, "score": 0.6 + 0.08 * i} for i in range(6)]
BRIDGE = [
    {"label": "Peer mix", "start": 0, "end": 0.8, "gap": 0.8, "side": "Total"},
    {"label": "Materials consumed", "start": 0.8, "end": 0.86, "gap": 0.06, "side": "Above peers"},
]


@pytest.fixture
def desk(services):
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True, status="finished")
    services.store.save_run(state)
    return services


async def go(services, agent, step=13, **params):
    return await Runner(services).execute(Job(agent, step, params=params), services.store.run("r1"))


def rows(services, kind, **match):
    return [
        r
        for r in services.store.find(kind, company_id="co1", synthetic=True)
        if all(getattr(r, k) == v for k, v in match.items())
    ]


def test_chart_faults(desk):
    style = desk.config.load("rules/charts")
    rule = style["checks"]
    good = plan_sweep(SWEEP, "Synthetic sweep", "INR crore", style)
    assert faults(good, rule) == [] and faults(cost_bridge(BRIDGE, "Synthetic bridge", "", style), rule) == []
    pale = copy.deepcopy(good)
    pale["layer"][1]["mark"]["color"] = "#eeeeee"
    assert any("too close to the background" in f for f in faults(pale, rule))
    bars = cost_bridge(BRIDGE, "Synthetic bridge", "", style)
    bars["layer"][0]["encoding"]["x"]["scale"] = {"zero": False}
    assert any("does not start at zero" in f for f in faults(bars, rule))
    text = {"type": "text", "text": "The same place"}
    crowded = {**good, "layer": [*good["layer"], *({"data": {"values": [{}]}, "mark": text} for _ in range(2))]}
    assert any("overlap" in f for f in faults(crowded, rule))
    assert round(contrast("#000000", "#ffffff")) == 21


async def test_a_bad_chart_becomes_a_table(desk):
    style = desk.config.load("rules/charts")
    broken = plan_sweep(SWEEP, "Broken", "INR crore", style)
    broken["layer"][1]["mark"]["color"] = "#f4f4f4"
    base = {"section": "potential", "data": SWEEP, **MINE}
    good = ChartSpec(chart="plan_sweep", title="Good", spec=plan_sweep(SWEEP, "Good", "INR crore", style), **base)
    desk.store.add([good, ChartSpec(chart="plan_sweep", title="Broken", spec=broken, **base)])
    done = await go(desk, "M23.4")
    assert done["problems"][0]["code"] == "chart_as_table"
    assert {c.title: c.fallback_table for c in rows(desk, ChartSpec)} == {"Good": False, "Broken": True}
    assert next(c for c in rows(desk, ChartSpec) if c.title == "Broken").data == SWEEP


def add_claims(services, checked=True):
    table = services.config.load("templates/claims")["templates"]
    made = [
        ("c1", "scale_small", "position", {"scale": "0.88"}),
        ("c2", "ratio_worse_percent", "gaps", {"label": "Power and fuel to sales", "value": "4.6%", "median": "4.3%"}),
        ("c3", "ratio_worse_percent", "gaps", {"label": "Employee cost to sales", "value": "16%", "median": "13%"}),
        ("c4", "risk", "potential", {"risk": "One supplier covers a large part of purchases"}),
    ]
    out = []
    for key, template, section, values in made:
        text = table[template]["text"]
        for name in values:
            text = text.replace("{" + name + "}", f"{{{key}.{name}}}")
        slots = {n: SlotRef(value=v, record_id="r", path="p") for n, v in values.items()}
        claim = Claim(
            key=key, template_id=template, claim_type=table[template]["type"], section=section, text=text, slots=slots,
            certainty="medium", references=["r"], value_at_stake=0.1, **MINE,
        )  # fmt: skip
        out.append(claim)
        if checked:
            for n in range(1, 5):
                verdict = Verdict(claim_id=claim.id, claim_key=key, checker=f"M22.{n}", decision="pass", **MINE)
                services.store.add([verdict])
    services.store.add(out)
    return out


async def test_unchecked_claims_never_answer(desk):
    add_claims(desk, checked=False)
    done = await go(desk, "M24.5", question="Why is our power cost high?")
    assert done["problems"][0]["code"] == "missing_input"


def test_router_and_lookup(desk):
    table = desk.config.load("rules/questions")
    assert question_router("Why is our power cost high?", table) == {
        "sections": ["gaps"],
        "new_run": False,
        "declined": None,
        "direct": [],
        "lines": ["power and fuel"],
    }
    assert question_router("What if we buy cheaper steel?", table)["new_run"]
    claims = add_claims(desk)
    route = question_router("Why is our power cost high?", table)
    assert [c.key for c in best_claims("Why is our power cost high?", claims, route, table)] == ["c2"]
    assert [c.key for c in stored_result_lookup("Why is our power cost high?", claims, ["gaps"], table)] == ["c2", "c3"]
    assert stored_result_lookup("Tell me about the moon", claims, [], table) == []


def reply_with(*sentences, new=False):
    body = {"not_in_report": new, "sentences": [{"text": t, "claim_keys": k} for t, k in sentences]}
    return FakeOllama(lambda _: json.dumps(body))


@pytest.fixture
def client(desk):
    desk.store.add([make_profile()])
    add_claims(desk)
    with TestClient(create_app(services=desk), base_url="http://127.0.0.1", raise_server_exceptions=False) as c:
        yield c


def test_question_is_answered_from_claims(client, desk):
    template = next(c.text for c in rows(desk, Claim) if c.key == "c2")
    desk.qwen.client = reply_with((template, ["c2"]))
    body = client.post("/runs/r1/questions", json={"question": "Why is our power cost high?"}).json()
    assert body["writer"] == "qwen" and body["sentences"][0]["claims"] == ["c2"] and not body["needs_new_run"]
    assert "4.6%" in body["sentences"][0]["text"] and "{" not in body["sentences"][0]["text"]
    prompt = json.dumps(desk.qwen.client.calls[0]["messages"])
    assert "4.6%" not in prompt and "Testbed" not in prompt


@pytest.mark.parametrize(
    "bad", ["Power is 12% of sales.", "High {c2.value} will double your costs.", "See {c9.value}."]
)
def test_unsafe_wording_falls_back_to_the_claims(client, desk, bad):
    desk.qwen.client = reply_with((bad, ["c2"]))
    body = client.post("/runs/r1/questions", json={"question": "Why is our power cost high?"}).json()
    assert body["writer"] == "template" and len(desk.qwen.client.calls) == 2
    assert body["sentences"][0]["text"].startswith("Power and fuel to sales is 4.6%")


def test_question_outside_the_report_gets_no_run(client, desk):
    body = client.post("/runs/r1/questions", json={"question": "Is the moon made of cheese?"}).json()
    assert body["message"].startswith("This report has no verified statement") and not body["sentences"]
    assert not body["needs_new_run"] and body["proposal"] is None


def test_answer_that_qwen_does_not_find_says_so(client, desk):
    desk.qwen.client = reply_with(new=True)
    body = client.post("/runs/r1/questions", json={"question": "Why is our power cost high?"}).json()
    assert "does not answer this directly" in body["message"] and body["sentences"] and not body["needs_new_run"]


def test_new_run_is_proposed(client, desk):
    question = "What if we add two peers?"
    desk.qwen.client = reply_with(new=True)
    body = client.post("/runs/r1/questions", json={"question": question}).json()
    assert body["needs_new_run"] and body["proposal"]["request"]["question"] == question
    assert not desk.qwen.client.calls


def test_question_errors(client, desk):
    ask = {"question": "Where do we stand?"}
    assert client.post("/runs/none/questions", json=ask).status_code == 404
    assert client.post("/runs/r1/questions", json={"question": "x"}).status_code == 422
    desk.store.save_run(desk.store.run("r1").model_copy(update={"status": "running"}))
    assert client.post("/runs/r1/questions", json=ask).status_code == 409


async def test_question_given_with_the_run_is_in_the_report(client, desk):
    desk.store.save_run(desk.store.run("r1").model_copy(update={"question": "Which risk is largest?"}))
    await go(desk, "M24.5")
    assert [p.status for p in rows(desk, Paragraph)] == ["checked"]
    answer = client.get("/runs/r1/report").json()["answer"]
    assert answer["sentences"][0]["text"] == "Risk to check: One supplier covers a large part of purchases."


async def test_failing_source_is_flagged(desk):
    for _ in range(60):
        desk.store.count_up("good:gleif")
    first = await go(desk, "M25.4")
    assert first["status"] == "ok" and not first["problems"]
    for _ in range(10):
        desk.store.count_up("bad:gleif")
    second = await go(desk, "M25.4", step=14)
    assert [p["subject"] for p in second["problems"]] == ["source gleif"]
    assert rows(desk, ControlNote, topic="drift")[-1].values["alerts"] == ["source gleif"]


def test_drift_arithmetic(desk):
    rule = desk.config.get("drift", "control")
    assert source_failures((50, 5), (9, 1), rule)["state"] == "in control"
    assert source_failures((5, 0), (0, 5), rule)["state"] == "too few fetches"
    same = [float(i % 50) for i in range(500)]
    assert stability_index(same, same, 5) == pytest.approx(0, abs=1e-9)
    assert stability_index(same, [v + 60 for v in same], 5) > 0.25
    good, bad = ({"status": "measured", "value": v, "n": 100} for v in (0.97, 0.6))
    assert accuracy_trend([good, good, bad], 3)["state"] == "alert"
    assert accuracy_trend([good, good, good], 3)["state"] == "in control"
    assert accuracy_trend([good], 3)["state"] == "not measured"


async def test_corrections_become_examples_and_proposals(desk):
    items = [
        ReviewItem(
            kind="row_match", subject=str(i), question="?", raised_by="M12.1", **MINE,
            payload={"score": 0.5 + 0.01 * i, "label": f"Line {i}", "variable": "net_sales"},
            status="accepted" if i >= 15 else "rejected",
        )
        for i in range(30)
    ]  # fmt: skip
    other = items[0].model_copy(update={"id": "other", "company_id": "co2", "run_id": "r9"})
    desk.store.add([*items, other])
    await go(desk, "M26.2")
    note = rows(desk, ControlNote, topic="corrections")[-1].values
    assert note["fixes"] == note["examples"] == 30
    cut = note["proposed"]["row_match"]
    assert 0.6 < cut["accept"] <= 0.65 and cut["held_out_precision"] > 0.8
    folder = desk.settings.data_path / "learning" / "co1"
    assert "approved: false" in (folder / "thresholds-proposal.yaml").read_text("utf-8")
    assert len((folder / "examples.jsonl").read_text("utf-8").splitlines()) == 30
    assert rule_updates([{"kind": "row_match", "score": 0.5, "right": True}] * 40, 20, 0.9) == {}
    assert desk.config.get("thresholds", "calibrated") is False


def approve(services, *names, variables=("materials_cost",), capabilities=False):
    code = CodeMatch(system="NIC", code="2814", description="Bearings", score=0.9)
    quote = Evidence(quote="Makes bearings", source_ref="https://example.org/a", tier=2)
    own = Evidence(quote="Our secret supplier list", source_ref="upload:123", tier=1)
    records = [
        IndustryScope(product="secret project bearing", codes=[code], approved=True, **MINE),
        VariableSet(inputs=list(variables), outputs=["net_sales"], approved=True, **MINE),
        Taxonomy(
            capabilities=[{"id": "x", "name": "x", "weight": 1.0, "terms": []}],
            approved=capabilities,
            label="x",
            **MINE,
        ),
        *(ApprovalRecord(gate=g, decision="approve", **MINE) for g in ("C1", "C2")),
    ]
    known = {p.firm_id: p for p in rows(services, Peer)}
    for old in known.values():
        if old.firm_id not in names:
            records.append(old.revise(decision="exclude"))
    for name in names:
        if name not in known:
            records.append(
                Peer(
                    firm_id=name,
                    name=name,
                    decision="include",
                    approved=True,
                    similarity=0.7,
                    evidence=[quote, own],
                    **MINE,
                )
            )
            services.store.add([Firm(firm_id=name, name=name, synthetic=True)])
    services.store.add(records)


async def test_pack_is_built_versioned_and_renewed(desk):
    assert (await go(desk, "M26.1"))["problems"][0]["code"] == "missing_input"
    assert (await go(desk, "M26.3"))["problems"][0]["code"] == "missing_input"
    approve(desk, "firm-a", "firm-b")

    async def build(step):
        done = await go(desk, "M26.1", step=step)
        await go(desk, "M26.3", step=step)
        return done, desk.store.find(IndustryPack, synthetic=True)

    done, packs = await build(14)
    assert done["problems"][0]["code"] == "not_approved" and packs[-1].version == "1.0.0"
    pack = packs[-1]
    # About one timestamp in a hundred holds the similarity by chance, as this one does.
    awkward = pack.model_copy(update={"created_at": datetime(2026, 1, 1, 12, 30, 10, 750000, UTC)})
    assert "0.7" in awkward.model_dump_json()
    text = awkward.model_dump_json(exclude={"created_at"})
    assert intact(pack) and pack.company_id is None and pack.body["taxonomy"] is None
    assert not any(w in text for w in ("secret", "upload:", "similarity", "0.7"))
    assert (desk.settings.data_path / "packs" / "synthetic" / "nic-2814-1.0.0.yaml").exists()
    _, packs = await build(15)
    assert len(packs) == 1
    approve(desk, "firm-a", "firm-b", "firm-c")
    _, packs = await build(16)
    assert packs[-1].version == "1.1.0" and "Peers added: firm-c" in packs[-1].change_note
    approve(desk, "firm-a", "firm-b", "firm-c", variables=("materials_cost", "power_fuel"), capabilities=True)
    _, packs = await build(17)
    assert packs[-1].version == "2.0.0" and packs[-1].body["taxonomy"]

    class Later(Clock):
        def now(self):
            return super().now() + timedelta(days=400)

    desk.clock = Later()
    assert not usable(packs[-1], desk.clock.today())
    found = await go(desk, "M05.1")
    assert "pack_expired" in {p["code"] for p in found["problems"]}
    _, packs = await build(18)
    assert packs[-1].version == "2.0.1" and packs[-1].change_note == "Approved again."


async def test_pack_brings_its_peers_to_the_next_run(desk):
    approve(desk, "firm-a")
    await go(desk, "M26.1")
    await go(desk, "M26.3")
    desk.store.save_run(RunState(id="r2", run_id="r2", company_id="co2", synthetic=True, offline=True))
    scope = next(iter(rows(desk, IndustryScope)))
    desk.store.add([scope.model_copy(update={"id": "s2", "company_id": "co2", "run_id": "r2"})])
    await Runner(desk).execute(Job("M05.1", 3), desk.store.run("r2"))
    (peer,) = desk.store.find(Peer, run_id="r2")
    assert peer.found_by == ["industry pack"] and not peer.approved and peer.evidence == []
    changed = desk.store.find(IndustryPack)[-1].model_copy(update={"body": {"peers": []}})
    assert not usable(changed, desk.clock.today())
