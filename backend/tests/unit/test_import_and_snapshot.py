import pytest

from app.contracts import (
    Claim,
    Firm,
    Observation,
    PanelSnapshot,
    RawDocument,
    SlotRef,
    SourceTier,
    Task,
    Verdict,
    utc_now,
)
from app.repository.vault import save_raw
from tests.fixtures.synthetic import industry, panel_csv

TASK = Task(run_id="run1")
HEAD = "firm,fiscal_year,variable,value,unit,basis,source_file,page,note\n"


def store_file(services, data, kind="panel_template", mime="text/csv"):
    sha = save_raw(services.settings, data)
    doc = RawDocument(
        origin="synthetic",
        fetched_at=utc_now(),
        sha256=sha,
        size=len(data),
        mime=mime,
        doc_type=kind,
        synthetic=True,
    )
    services.store.add([doc])


async def run(services, context, agent_id):
    ctx = context(agent_id)
    result = await services.registry.get(agent_id).run(TASK, ctx)
    services.store.add([ctx.adopt(r) for r in result.records])
    return result


async def test_panel_import_and_frozen_snapshot(services, context):
    store_file(services, panel_csv(industry(8)))
    assert (await run(services, context, "M07.4")).status == "ok"
    assert len(services.store.find(Firm)) == 8
    await run(services, context, "M09.5")
    await run(services, context, "M09.5")
    first, second = services.store.find(PanelSnapshot, run_id="run1")
    assert first.snapshot_id == second.snapshot_id and len(first.rows) == 16
    assert (services.settings.data_path / "snapshots" / first.file).exists()
    assert (await run(services, context, "M09.2")).status == "ok"


async def test_bad_rows_are_reported_not_repaired(services, context):
    rows = [
        "Synthetic A,FY2025,net_sales,100,INR crore,standalone,r.pdf,12,",
        "Synthetic A,FY2025,net_sales,abc,INR crore,standalone,r.pdf,12,",
        "Synthetic A,FY2025,mystery,1,INR crore,standalone,r.pdf,12,",
        "Synthetic A,FY2025,employee_cost,1,INR crore,standalone,,,",
        "Synthetic A,FY2025,employee_cost,1,bags,standalone,r.pdf,1,",
    ]
    store_file(services, (HEAD + "\n".join(rows)).encode())
    result = await run(services, context, "M07.4")
    assert result.status == "partial" and len(result.problems) == 4
    assert len(services.store.find(Observation)) == 1


async def test_vendor_export_uses_the_column_map(services, context):
    data = b"Company Name,Year,Net sales (Rs. crore),Raw material cost (Rs. crore)\nSynthetic B,2025,50,20\n"
    store_file(services, data, "prowess")
    await run(services, context, "M07.4")
    got = {(o.variable, str(o.value), o.provenance.tier) for o in services.store.find(Observation)}
    assert got == {("net_sales", "50", 1), ("materials_cost", "20", 1)}


async def test_open_web_values_never_reach_the_panel(services, context):
    store_file(services, panel_csv(industry(6)))
    await run(services, context, "M07.4")
    old = services.store.find(Observation, firm_id="synthetic-firm-01")
    services.store.add(
        [o.revise(provenance=o.provenance.model_copy(update={"tier": SourceTier.OPEN_WEB})) for o in old]
    )
    await run(services, context, "M09.5")
    snapshot = services.store.find(PanelSnapshot, run_id="run1")[-1]
    assert "synthetic-firm-01" not in {r["firm_id"] for r in snapshot.rows}


@pytest.mark.parametrize(
    ("text", "value", "path", "decision"),
    [
        ("Sales are {value}.", "₹80.0 crore", "rows/0/net_sales", "pass"),
        ("Sales are {value}.", "₹81.0 crore", "rows/0/net_sales", "rewrite"),
        ("Sales are {value}.", "₹80.0 crore", "rows/0/nothing", "rewrite"),
        ("Sales are 80 or {value}.", "₹80.0 crore", "rows/0/net_sales", "rewrite"),
    ],
)
async def test_number_checker(services, context, text, value, path, decision):
    snapshot = PanelSnapshot(
        company_id="co1",
        run_id="run1",
        synthetic=True,
        snapshot_id="s",
        inputs=[],
        outputs=["net_sales"],
        rows=[{"net_sales": 80.0}],
        unit="INR crore",
    )
    ref = SlotRef(record_id=snapshot.id, path=path, value=value, format="money")
    claim = Claim(
        company_id="co1",
        run_id="run1",
        synthetic=True,
        key="c1",
        claim_type="position",
        section="position",
        template_id="t",
        text=text.replace("{value}", "{c1.value}"),
        slots={"value": ref},
        references=[snapshot.id],
    )
    slots = {"value": ["money", "PanelSnapshot", "rows/*/net_sales"]}
    spec = {"type": "position", "section": "position", "text": "Sales are {value}.", "slots": slots}
    services.config.load("templates/claims")["templates"]["t"] = spec
    services.store.add([snapshot, claim])
    await run(services, context, "M22.1")
    assert services.store.find(Verdict, run_id="run1")[-1].decision == decision


async def test_a_broken_workbook_is_reported_and_the_next_file_is_read(services, context):
    store_file(services, b"PK\x03\x04" + bytes(400), "prowess", "application/zip")
    store_file(services, panel_csv(industry(2)))
    result = await run(services, context, "M07.4")
    assert result.status == "partial" and [p.code for p in result.problems] == ["unreadable"]
    assert len(services.store.find(Firm)) == 2
