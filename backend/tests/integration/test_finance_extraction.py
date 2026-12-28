"""Synthetic annual reports from PDF to a checked panel."""

import json
from decimal import Decimal
from pathlib import Path

import pytest

from app.contracts import (
    ControlNote,
    CoverageReport,
    Firm,
    Observation,
    Peer,
    QualityFlag,
    RawDocument,
    ReviewItem,
    RunState,
)
from app.core.clock import utc_now
from app.core.ids import slug
from app.core.runner import Job, Runner
from app.repository.vault import save_raw
from tests.fixtures.pdf import annual_report
from tests.fixtures.synthetic import industry

YEARS = ("FY2023", "FY2024", "FY2025")
READ = ("M09.1", "M08.2", "M08.1", "M08.4")
EXTRACT = ("M12.1", "M12.2", "M12.3", "M12.5", "M09.2")
CHECK = ("M11.1", "M11.2", "M11.3", "M11.4", "M11.5", "M01.6")
RECORDED = Path(__file__).parents[1] / "fixtures" / "recorded"


@pytest.fixture
def office(make_services):
    services = make_services()
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    return services, state


def file(services, data, firm=None, mime="application/pdf", kind="annual_report", **more):
    record = RawDocument(
        firm_id=firm,
        origin="test",
        fetched_at=utc_now(),
        sha256=save_raw(services.settings, data),
        size=len(data),
        mime=mime,
        doc_type=kind,
        licence="test",
        title=firm or kind,
        synthetic=True,
        **more,
    )
    services.store.add([record])
    return record


def add_reports(services, firms=7, misprint=None, **options):
    """Two reports per firm, so FY2024 is printed twice."""
    rows = industry(firms, years=YEARS)
    truth = {}
    for i in range(firms):
        a, b, c = rows[3 * i : 3 * i + 3]
        name = slug(str(a["firm"]))
        unit = "Rs. in lakhs" if i == 1 else "Rs. in crore"
        wrong = misprint if i == 2 else None
        file(services, annual_report(str(a["firm"]), b, a, unit=unit, misprint=wrong), name)
        file(services, annual_report(str(a["firm"]), c, b, unit=unit, ruled=i != 3), name)
        services.store.add(
            [
                Firm(firm_id=name, name=str(a["firm"]), country="IN", synthetic=True),
                Peer(
                    firm_id=name, name=str(a["firm"]), decision="include", company_id="co1", run_id="r1", synthetic=True
                ),
            ]
        )
        for row in (a, b, c):
            truth |= {(name, row["fiscal_year"], k): v for k, v in row.items() if k not in ("firm", "fiscal_year")}
    return truth


async def go(services, state, agents, loop=0):
    out = {}
    for agent in agents:
        out[agent] = await Runner(services).execute(Job(agent, 7, loop=loop), state)
        assert out[agent]["status"] in ("ok", "partial", "needs_human"), out[agent]
    return out


def current(services, kind, **match):
    found = services.store.find(
        kind, company_id="co1", run_id=None if kind in (Observation, RawDocument) else "r1", synthetic=True
    )
    return [r for r in found if all(getattr(r, k) == v for k, v in match.items())]


async def test_reports_become_a_checked_panel(office):
    services, state = office
    truth = add_reports(services)
    await go(services, state, READ + EXTRACT)
    verified = current(services, Observation, stage="verified")
    assert not current(services, Observation, stage="raw")
    assert len([o for o in verified if o.variable == "segment_revenue:bearings"]) == 28
    lines = [
        o
        for o in verified
        if o.variable in ("net_sales", "materials_cost", "employee_cost", "net_fixed_assets", "power_fuel")
    ]
    assert len(lines) == 7 * 2 * 2 * 5
    for o in verified:
        if o.variable.startswith("segment_revenue"):
            continue
        scale = 100 if o.unit == "INR lakh" else 1
        assert o.value == truth[(o.firm_id, o.fiscal_year, o.variable)] * scale, o
    await go(services, state, CHECK)
    resolved = current(services, Observation, stage="resolved")
    assert {o.unit for o in resolved} == {"INR crore"}
    assert all(o.value == truth[(o.firm_id, o.fiscal_year, o.variable)] for o in resolved if ":" not in o.variable)
    assert not [f for f in current(services, QualityFlag) if f.severity == "reject"]
    report = current(services, CoverageReport)[-1]
    assert (report.firms_total, report.firms_complete, report.share_covered) == (7, 7, 1.0)
    again = current(services, ControlNote, topic="loop_a")[-1]
    assert again.values["again"] is False


async def test_seeded_misprint_is_found_and_the_reprint_is_used(office):
    services, state = office
    truth = add_reports(services, firms=4, misprint={"materials_cost": "9,999.99"})
    await go(services, state, READ + EXTRACT + CHECK)
    flags = [f for f in current(services, QualityFlag) if f.severity == "reject" and f.check == "identity"]
    assert [(f.firm_id, f.fiscal_year, f.variable) for f in flags] == [
        ("synthetic-firm-03", "FY2024", "materials_cost")
    ]
    key = ("synthetic-firm-03", "FY2024", "materials_cost")
    chosen = [
        o for o in current(services, Observation, stage="resolved") if (o.firm_id, o.fiscal_year, o.variable) == key
    ]
    assert [o.value for o in chosen] == [truth[key]]
    kept = [o for o in services.store.find(Observation, synthetic=True, history=True) if o.value == Decimal("9999.99")]
    assert kept and kept[0].provenance.locator == "p. 5"
    assert current(services, ControlNote, topic="loop_a")[-1].values["again"] is True


async def test_a_wrong_cell_is_read_again_and_repaired(office):
    """Loop A: the table reader slipped, the page text is right."""
    services, state = office
    truth = add_reports(services, firms=2)
    await go(services, state, (*READ, "M12.2"))
    key = ("synthetic-firm-01", "FY2025", "employee_cost")
    row = next(o for o in current(services, Observation, stage="raw") if (o.firm_id, o.fiscal_year, o.variable) == key)
    source = row.provenance.model_copy(update={"box": None})
    services.store.add([row.revise(value=row.value * 10, stage="verified", provenance=source)])
    await go(services, state, ("M12.3", "M12.5", *CHECK))
    assert any(f.severity == "reject" and f.fiscal_year == "FY2025" for f in current(services, QualityFlag))
    await go(services, state, EXTRACT + CHECK, loop=1)
    chosen = [
        o for o in current(services, Observation, stage="resolved") if (o.firm_id, o.fiscal_year, o.variable) == key
    ]
    assert [o.value for o in chosen] == [truth[key]]
    assert not [f for f in current(services, QualityFlag) if f.severity == "reject"]


async def test_value_that_is_not_printed_is_rejected(office):
    services, state = office
    add_reports(services, firms=1)
    await go(services, state, (*READ, "M12.2"))
    rows = current(services, Observation, stage="raw")
    services.store.add(
        [
            rows[0].revise(value=Decimal("123.45")),
            rows[1].revise(unit="INR lakh"),
            rows[2].revise(
                provenance=rows[2].provenance.model_copy(update={"quote": f"invented words {rows[2].value}"})
            ),
            rows[3].revise(provenance=rows[3].provenance.model_copy(update={"box": rows[4].provenance.box})),
        ]
    )
    await go(services, state, ("M12.5",))
    reasons = sorted(f.message for f in current(services, QualityFlag, check="span"))
    assert len(reasons) == 4 and len(current(services, Observation, stage="raw")) == 4


async def test_foreign_filing_is_converted_with_a_dated_rate(office):
    services, state = office
    file(services, (RECORDED / "sec_edgar.json").read_bytes(), "omega", "application/json", "xbrl_facts")

    def series(code, values):
        rows = [{"indicator": {"id": code}, "date": str(y), "value": v} for y, v in values.items()]
        return json.dumps([{"lastupdated": "2026-12-16"}, rows]).encode()

    file(
        services,
        series("PA.NUS.FCRF", {2022: 78.0, 2023: 82.0, 2024: 84.0, 2025: 86.0}),
        None,
        "application/json",
        "price_series",
    )
    file(
        services,
        series("FP.WPI.TOTL", {2022: 100.0, 2023: 100.0, 2024: 110.0, 2025: 121.0}),
        None,
        "application/json",
        "price_series",
    )
    await go(services, state, ("M12.1", "M12.5", "M11.1", "M11.2", "M11.3"))
    rows = [o for o in current(services, Observation, stage="resolved") if o.variable == "net_sales"]
    got = {o.fiscal_year: float(o.value) for o in rows}
    # A year that ends in December 2024 lies mostly in FY2025.
    rate, factor = 0.75 * 84 + 0.25 * 86, 1.0
    assert got["FY2025"] == pytest.approx(455e6 * rate * factor / 1e7, rel=1e-6)
    older = (0.75 * 82 + 0.25 * 84) * (0.75 * 110 + 0.25 * 121) / (0.75 * 100 + 0.25 * 110)
    assert got["FY2024"] == pytest.approx(410e6 * older / 1e7, rel=1e-6)
    note = current(services, ControlNote, topic="normalisation")[-1]
    assert (
        note.values["series"]["PA.NUS.FCRF"]["last_updated"] == "2026-12-16"
        and note.values["price_base"] == "FY2025 prices"
    )


async def test_sources_that_disagree_go_to_a_person(office):
    services, state = office
    rows = industry(1, years=YEARS)
    for scale in (1, 3):
        changed = {k: (v * scale if isinstance(v, Decimal) else v) for k, v in rows[1].items()}
        file(services, annual_report("Synthetic Firm 01", changed, rows[0]), "synthetic-firm-01")
    await go(services, state, READ + EXTRACT + CHECK)
    assert "conflict" in {i.kind for i in current(services, ReviewItem)}
