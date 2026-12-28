"""False claims seeded into a correct synthetic set. Every one must be caught."""

import pytest

from app.assurance.accepted import accepted
from app.assurance.claim_maker import ClaimMaker
from app.contracts import (
    AnalysisResult,
    Claim,
    Fact,
    PanelSnapshot,
    Paragraph,
    Peer,
    RunState,
    Sentence,
    TechObservation,
    Verdict,
)
from app.core.runner import Job, Runner

RUN = {"run_id": "r1", "company_id": "co1", "synthetic": True}
CRITICS = ("M22.1", "M22.2", "M22.3", "M22.4")


def result(topic, values, **more):
    return AnalysisResult(module="M", agent_id="M", topic=topic, values=values, **RUN, **more)


@pytest.fixture
def desk(make_services):
    """Results of an invented industry and one true claim of each kind."""
    services = make_services()
    services.store.save_run(RunState(id="r1", offline=True, **RUN))
    peers = [
        Peer(firm_id=f"synthetic-{k}", name=f"Synthetic {k.title()} Bearings", decision="include", **RUN)
        for k in ("alpha", "beta")
    ]
    env = result(
        "envelopment",
        {
            "main": "actual",
            "company": {
                "actual": {
                    "theta": 0.8123,
                    "rdm": 0.79,
                    "scale": 0.9,
                    "peers": {"synthetic-alpha FY2025": 0.7, "synthetic-beta FY2025": 0.3},
                }
            },
        },
    )
    unc = result(
        "uncertainty",
        {"company": {"corrected": 0.7689, "without_each_firm": {"synthetic-alpha": 0.9, "synthetic-beta": 0.82}}},
        intervals={"company": (0.74, 0.8)},
    )
    gaps = [
        {"label": "power and fuel", "value": 2.41, "raw": 1.93, "interval": [1.1, 3.2]},
        {"label": "employee cost", "value": 1.05, "raw": 0.72, "interval": [-0.4, 2.0]},
    ]
    values = result("gap_values", {"gaps": gaps})
    group = result(
        "leading_group",
        {
            "votes": {"synthetic-alpha FY2025": 4, "synthetic-beta FY2025": 1},
            "voter_count": 4,
            "company": {"votes": 1, "voter_count": 4},
        },
    )
    tech = result(
        "capability_gaps",
        {
            "names": {"heat_treatment": "heat treatment"},
            "gaps": [{"capability": "heat_treatment", "firm": "synthetic-alpha", "leader": 3, "company": 1}],
        },
    )
    maturity = result("maturity", {"names": {"heat_treatment": "heat treatment"}})
    seen = TechObservation(
        firm_id="synthetic-alpha",
        capability="heat_treatment",
        level=3,
        quote="This text is about controlled heat treatment.",
        source_ref="synthetic leaflet",
        dated="2026-01-05",
        tier=2,
        **RUN,
    )
    event = Fact(
        firm_id="synthetic-beta",
        subject="expansion",
        topic="event",
        statement="s",
        quote="The company is expanding capacity or investing in a plant.",
        source_ref="synthetic news",
        dated="2026-02-01",
        tier=3,
        values={"event_type": "expansion", "label": "expansion"},
        **{k: v for k, v in RUN.items() if k != "company_id"},
    )
    snapshot = PanelSnapshot(snapshot_id="snap-x", inputs=["a"], outputs=["b"], rows=[], unit="INR crore", **RUN)
    records = [*peers, env, unc, values, group, tech, maturity, seen, event, snapshot]
    services.store.add(records)
    r = {
        k: v
        for k, v in zip(
            ("alpha", "beta", "env", "unc", "values", "group", "tech", "maturity", "seen", "event"),
            records,
            strict=False,
        )
    }
    make = ClaimMaker(services.config.load("templates/claims"), 1, "INR crore", 0, {})
    base = "company/actual"
    make.add(
        "position_behind_range",
        {
            "corrected": (r["unc"], "company/corrected"),
            "low": (r["unc"], "intervals/company/0"),
            "high": (r["unc"], "intervals/company/1"),
            "theta": (r["env"], f"{base}/theta"),
        },
        [r["env"], r["unc"]],
        "high",
    )
    make.add("scale_small", {"scale": (r["env"], f"{base}/scale")}, [r["env"]])
    make.add(
        "group_out",
        {"votes": (r["group"], "company/votes"), "voters": (r["group"], "company/voter_count")},
        [r["group"]],
    )
    make.add(
        "peer_weight",
        {"firm": (r["alpha"], "name"), "weight": (r["env"], f"{base}/peers/synthetic-alpha FY2025")},
        [r["env"]],
    )
    make.add(
        "peer_leading",
        {
            "firm": (r["alpha"], "name"),
            "votes": (r["group"], "votes/synthetic-alpha FY2025"),
            "voters": (r["group"], "voter_count"),
        },
        [r["group"]],
    )

    def line(i):
        parts = (("label", "label"), ("value", "value"), ("low", "interval/0"), ("high", "interval/1"), ("raw", "raw"))
        return {n: (r["values"], f"gaps/{i}/{p}") for n, p in parts}

    make.add("value_sure", line(0), [r["values"]], "high")
    make.add("value_unsure", line(1), [r["values"]], "low")
    cap = {
        "capability": (r["tech"], "names/heat_treatment"),
        "firm": (r["alpha"], "name"),
        "leader": (r["tech"], "gaps/0/leader"),
        "own": (r["tech"], "gaps/0/company"),
    }
    make.add("capability_behind", cap, [r["tech"]])
    make.add(
        "capability_evidence",
        {
            "date": (r["seen"], "dated"),
            "capability": (r["maturity"], "names/heat_treatment"),
            "firm": (r["alpha"], "name"),
        },
        [r["seen"]],
        quotes=[r["seen"].quote],
    )
    make.add(
        "event_single",
        {"date": (r["event"], "dated"), "firm": (r["beta"], "name"), "event": (r["event"], "values/label")},
        [r["event"]],
        "low",
        quotes=[r["event"].quote],
    )
    return services, {c.template_id: c for c in make.claims}, r


async def critics(services, records, step=11):
    services.store.add([c.model_copy(update=RUN) for c in records])
    state = services.store.run("r1")
    for agent in CRITICS:
        done = await Runner(services).execute(Job(f"{agent}#{step}", step), state)
        assert done["status"] == "ok", done
    return services.store.find(Claim, run_id="r1"), services.store.find(Verdict, run_id="r1")


def slot(claim, name, **changes):
    return claim.model_copy(update={"slots": claim.slots | {name: claim.slots[name].model_copy(update=changes)}})


def words(claim, old, new):
    assert old in claim.text
    return claim.model_copy(update={"text": claim.text.replace(old, new)})


def tail(claim, more):
    return claim.model_copy(update={"text": claim.text + " " + more})


def edit(**changes):
    return lambda c: c.model_copy(update=changes)


SCORE, SURE, UNSURE = "position_behind_range", "value_sure", "value_unsure"
WEIGHT, LEAD, CAP, SEEN, EVENT = (
    "peer_weight",
    "peer_leading",
    "capability_behind",
    "capability_evidence",
    "event_single",
)
P = "values/company/actual"
FALSE = {
    # wrong number
    "score off by a digit": (SCORE, lambda c, r: slot(c, "theta", value="0.18")),
    "raw score shown as the corrected one": (
        SCORE,
        lambda c, r: slot(c, "corrected", record_id=r["env"].id, path=f"{P}/theta", value="0.81"),
    ),
    "raw value shown as the corrected one": (SURE, lambda c, r: slot(c, "value", value="₹1.9 crore")),
    "score rounded up": (SCORE, lambda c, r: slot(c, "theta", value="0.82")),
    "range end changed": (SCORE, lambda c, r: slot(c, "high", value="0.90")),
    "value ten times too large": (SURE, lambda c, r: slot(c, "value", value="₹24.1 crore")),
    "sign lost": (UNSURE, lambda c, r: slot(c, "low", value="₹0.4 crore")),
    "votes inflated": ("group_out", lambda c, r: slot(c, "votes", value="3")),
    "figure typed into the text": (SURE, lambda c, r: tail(c, "That is 12 percent.")),
    "another field with its own value": (SCORE, lambda c, r: slot(c, "theta", path=f"{P}/rdm", value="0.79")),
    "field that does not exist": (SCORE, lambda c, r: slot(c, "theta", path=f"{P}/none")),
    # wrong firm
    "weight of another firm": (
        WEIGHT,
        lambda c, r: slot(c, "weight", path=f"{P}/peers/synthetic-beta FY2025", value="30.0%"),
    ),
    "name swapped with its record": (
        WEIGHT,
        lambda c, r: slot(c, "firm", record_id=r["beta"].id, value=r["beta"].name),
    ),
    "name swapped without its record": (WEIGHT, lambda c, r: slot(c, "firm", value=r["beta"].name)),
    "votes of another firm": (
        LEAD,
        lambda c, r: slot(c, "votes", path="values/votes/synthetic-beta FY2025", value="1"),
    ),
    "level given to another firm": (CAP, lambda c, r: slot(c, "firm", record_id=r["beta"].id, value=r["beta"].name)),
    "event of another firm": (EVENT, lambda c, r: slot(c, "firm", record_id=r["alpha"].id, value=r["alpha"].name)),
    # wrong unit
    "lakh for crore": (SURE, lambda c, r: slot(c, "value", value="₹2.4 lakh")),
    "dollars for rupees": (SURE, lambda c, r: slot(c, "value", value="USD 2.4 crore")),
    "money shown as percent": (SURE, lambda c, r: slot(c, "value", format="percent", value="2.4%")),
    "score shown as money": (SCORE, lambda c, r: slot(c, "theta", format="money", value="₹0.8 crore")),
    "share not scaled": (WEIGHT, lambda c, r: slot(c, "weight", format="percent", value="0.7%")),
    # unsupported source
    "invented quote": (SEEN, lambda c, r: edit(quotes=["This firm leads the world in heat treatment."])(c)),
    "quote removed": (SEEN, lambda c, r: edit(quotes=[])(c)),
    "quote of another record": (SEEN, lambda c, r: edit(quotes=[r["event"].quote])(c)),
    "no reference": (SCORE, lambda c, r: edit(references=[])(c)),
    "reference to nothing": (EVENT, lambda c, r: edit(references=[*c.references, "missing-record"])(c)),
    "quote about something else": (EVENT, "other quote"),
    "source dated in the future": (EVENT, "future"),
    # causal, promise, forecast
    "causal wording": (SURE, lambda c, r: tail(c, "This is due to old furnaces.")),
    "cause in the middle": (SCORE, lambda c, r: words(c, "a mix", "because a mix")),
    "promise": (SURE, lambda c, r: tail(c, "The company will save this amount.")),
    "forecast": (EVENT, lambda c, r: tail(c, "Sales are expected; output is going to rise.")),
    "false certainty word": (LEAD, lambda c, r: tail(c, "This is clearly proven.")),
    "certainty above the interval": (UNSURE, lambda c, r: edit(certainty="high")(c)),
    # contradiction and repetition
    "opposite group claim": ("group_out", "opposite group"),
    "opposite size claim": ("scale_small", "opposite size"),
    "sure and unsure about one line": (UNSURE, "both sure"),
    "same claim twice": (SCORE, "twice"),
}
EXTRA = {"opposite group": "group_in", "opposite size": "scale_large", "both sure": SURE}


def seed(kind, change, claims, r):
    """The claims to check, and the key of the false one."""
    true = claims[kind]
    others = [c for k, c in claims.items() if k != kind]
    if callable(change):
        false = change(true, r)
        return [*others, false], [], false.key
    if change == "twice":
        copy = true.model_copy(update={"id": "copy", "key": "c90"})
        return [*claims.values(), copy], [], "c90"
    if change in EXTRA:
        spec = EXTRA[change]
        template = ClaimMaker({"templates": {}}, 0, "", 0, {})
        assert template.claims == []
        text = {
            "group_in": ("is not in", "belongs to"),
            "scale_large": ("smaller", "larger"),
            SURE: (
                ", but the range of {k.low} to {k.high} is too wide to confirm a gap;",
                ", in a range of {k.low} to {k.high};",
            ),
        }[spec]
        old, new = (t.replace("k.", f"{true.key}.") for t in text)
        assert old in true.text
        false = true.model_copy(
            update={
                "id": "opposite",
                "key": "c91",
                "template_id": spec,
                "text": true.text.replace(old, new).replace(f"{true.key}.", "c91."),
            }
        )
        return [*claims.values(), false], [], "c91"
    fact = r["event"]
    more = {"other quote": {"quote": "Local children painted the fence."}, "future": {"dated": "2031-01-01"}}[change]
    bad = Fact.model_validate(fact.model_dump() | {"id": "bad-fact"} | more)
    value = {
        "date": true.slots["date"].model_copy(update={"record_id": "bad-fact", "value": str(bad.dated)}),
        "event": true.slots["event"].model_copy(update={"record_id": "bad-fact"}),
    }
    false = true.model_copy(
        update={"slots": true.slots | value, "references": ["bad-fact", r["beta"].id], "quotes": [bad.quote]}
    )
    return [*others, false], [bad], false.key


async def test_true_claims_pass(desk):
    services, claims, _ = desk
    stored, verdicts = await critics(services, claims.values())
    assert [(v.claim_key, v.checker, v.reason) for v in verdicts if v.decision != "pass"] == []
    assert len(accepted(stored, verdicts)) == len(claims) == 10


@pytest.mark.parametrize("name", FALSE)
async def test_false_claim_is_caught(desk, name):
    services, claims, r = desk
    kind, change = FALSE[name]
    records, extra, key = seed(kind, change, claims, r)
    services.store.add(extra)
    stored, verdicts = await critics(services, records)
    assert key not in {c.key for c in accepted(stored, verdicts)}, name


def test_swapped_figures_in_model_wording_are_refused(desk):
    from app.assurance.writing import complete

    claim = desk[1][CAP]
    good = Sentence(text=claim.text, claim_keys=[claim.key])
    k = claim.key
    swapped = f"On {{{k}.capability}}, {{{k}.firm}} shows level {{{k}.own}} and the company level {{{k}.leader}}."
    assert complete([good], [claim]) is None
    assert "order" in str(complete([Sentence(text=swapped, claim_keys=[k])], [claim]))
    assert "missing" in str(complete([Sentence(text="No figures here.", claim_keys=[k])], [claim]))


def test_enough_false_claims_are_seeded():
    assert len(FALSE) >= 30


WORDING = {
    "digit": "The score is 0.81 at {c1.theta}, {c1.low} to {c1.high}.",
    "number word": "The score is {c1.theta}, half of the best, {c1.low} to {c1.high}.",
    "firm name": "Synthetic Alpha Bearings beats the score of {c1.theta}.",
    "unknown slot": "The score is {c1.margin}.",
    "cause": "The score is {c1.theta} because of old machines.",
    "promise": "The score of {c1.theta} will improve.",
    "certainty": "The score is clearly {c1.theta}.",
    "denial": "The cost score is not {c1.theta}; a mix of observed peers reaches the same sales with fewer inputs.",
    "added fact": "The score is {c1.theta} and the owner moved abroad with family savings yesterday evening.",
}


@pytest.mark.parametrize("name", WORDING)
async def test_bad_model_wording_is_dropped(desk, name):
    services, claims, _ = desk
    true = Paragraph(
        section="position",
        purpose="section",
        writer="template",
        sentences=[Sentence(text=claims[SCORE].text, claim_keys=["c1"])],
        **RUN,
    )
    bad = Paragraph(
        section="position",
        purpose="section",
        writer="qwen",
        sentences=[Sentence(text=WORDING[name], claim_keys=["c1"])],
        **RUN,
    )
    services.store.add([true, bad])
    await critics(services, claims.values(), 12)
    await Runner(services).execute(Job("M22.5#2", 12), services.store.run("r1"))
    found = {p.writer: p.status for p in services.store.find(Paragraph, run_id="r1")}
    assert found == {"template": "checked", "qwen": "dropped"}


async def test_loop_returns_reasons_then_drops(desk):
    services, claims, _ = desk
    false = slot(claims[SCORE], "theta", value="0.99")
    from app.contracts import ControlNote

    for loop in range(3):
        services.store.add([false.model_copy(update=RUN | {"id": f"try{loop}", "round": loop})])
        for agent in (*CRITICS, "M22.5"):
            await Runner(services).execute(Job(agent, 11, loop=loop), services.store.run("r1"))
        note = [n.values for n in services.store.find(ControlNote, run_id="r1") if n.topic == "loop_b"][-1]
        assert note["again"] is (loop < 2) and note["loop"] == loop
        assert "differs from the stored value" in str(note["redo"] or note["dropped"])
    assert note["dropped"].keys() == {"c1"}
