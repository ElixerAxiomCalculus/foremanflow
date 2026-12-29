import io
from decimal import Decimal

import pandas as pd
import pytest

from app.contracts import CompletenessReport, ControlNote, Figure, RawDocument, StageDecision, Task, utc_now
from app.intake.m03_company_intake.field_validator import validate
from app.intake.m03_company_intake.form import open_fields
from app.intake.m03_company_intake.intake_interviewer import next_step, question_for, read_quote
from app.nlp.quantities import convert_money, parse_number, parse_quantity, unit_in_header
from app.repository.vault import save_raw
from tests.conftest import make_profile
from tests.doubles import FakeOllama

TASK = Task(run_id="run1")


@pytest.mark.parametrize(
    ("text", "value"),
    [("1,23,456.70", "123456.70"), ("(45.2)", "-45.2"), ("₹ 12", "12"), ("-", None), ("nil", None), ("12a", None)],
)
def test_printed_numbers(text, value):
    assert parse_number(text) == (Decimal(value) if value else None)


@pytest.mark.parametrize(
    ("text", "unit"),
    [
        ("(₹ in lakhs)", "INR lakh"),
        ("Rs. in crores", "INR crore"),
        ("(In millions of US $)", "USD million"),
        ("Note", None),
    ],
)
def test_unit_headers(text, unit):
    assert unit_in_header(text) == unit


def test_quantities_and_scales():
    found = parse_quantity("our sales were about ₹ 512.4 crore")
    assert (found.value, found.unit) == (Decimal("512.4"), "INR crore")
    assert convert_money(Decimal(250), "INR lakh", "INR crore") == Decimal("2.5")
    with pytest.raises(ValueError, match="without a rate"):
        convert_money(Decimal(1), "USD million", "INR crore")


async def test_chat_reply_becomes_a_proposal(make_services, context):
    message = "Last year we sold goods worth 210 crore and paid staff 33.7 crore"
    reply = (
        '{"matches": [{"field_id": "net_sales", "quote": "210 crore"},'
        '{"field_id": "employee_cost", "quote": "33.7 crore"}]}'
    )
    services = make_services(ollama=FakeOllama([reply]))
    services.store.add([make_profile(figures=[])])
    from app.core.context import Context

    ctx = Context(services, services.registry.get("M03.1").manifest, "co1", "run1", True)
    result = await services.registry.get("M03.1").run(Task(run_id="run1", params={"message": message}), ctx)
    values = result.records[0].values
    assert [(p["field_id"], p["value"], p["unit"]) for p in values["proposed"]] == [
        ("net_sales", "210", "INR crore"),
        ("employee_cost", "33.7", "INR crore"),
    ]
    assert all(p["needs_confirmation"] for p in values["proposed"])
    assert values["next"]["field_id"] == "materials_cost"


async def test_invented_quote_falls_back_to_the_form(make_services):
    bad = '{"matches": [{"field_id": "net_sales", "quote": "999 crore"}]}'
    services = make_services(ollama=FakeOllama([bad, bad]))
    from app.core.context import Context

    ctx = Context(services, services.registry.get("M03.1").manifest, "co1", "run1", True)
    result = await services.registry.get("M03.1").run(Task(run_id="r", params={"message": "we sell bearings"}), ctx)
    assert result.records[0].values["proposed"] == [] and result.problems[0].code == "qwen_fallback"


def test_form_asks_required_fields_first(services):
    assert next_step(None, services.config.load("intake"))["field_id"] == "name"


def test_validation_finds_bad_figures(services):
    form, table = services.config.load("intake"), services.config.load("variables")
    assert validate(make_profile(), form, table) == []

    def figure(name, value, unit="INR crore"):
        return Figure(field_id=name, value=value, unit=unit, period="FY2025")

    cases = {
        "mixed currencies": [figure("net_sales", 5), figure("materials_cost", 2, "USD million")],
        "cannot be negative": [figure("net_sales", -5)],
        "unknown money unit": [figure("net_sales", 5, "pounds")],
        "does not add up": [figure("total_income", 100), figure("total_expenses", 80), figure("profit_before_tax", 35)],
        "of sales": [figure("net_sales", 100), figure("materials_cost", 2)],
        "from 0 to 100": [figure("utilisation", 140, "%")],
    }
    for words, figures in cases.items():
        found = validate(make_profile(figures=figures), form, table)
        assert any(words in f["problem"] for f in found), words


@pytest.mark.parametrize(
    ("statuses", "stage"), [(["actual"], "operating"), (["plan"], "plan_only"), (["actual", "plan"], "new_line")]
)
async def test_stage_table(services, context, statuses, stage):
    figures = [Figure(field_id="net_sales", value=9, unit="INR crore", period="FY2025", status=s) for s in statuses]
    services.store.add([make_profile(figures=figures)])
    result = await services.registry.get("M03.4").run(TASK, context("M03.4"))
    assert isinstance(result.records[0], StageDecision) and result.records[0].stage == stage


async def test_completeness_names_what_is_missing(services, context):
    services.store.add([make_profile(figures=make_profile().figures[:2])])
    report = (await services.registry.get("M03.5").run(TASK, context("M03.5"))).records[0]
    assert isinstance(report, CompletenessReport)
    assert report.missing_required == ["employee_cost", "net_fixed_assets", "power_fuel"]
    assert "frontier" in report.locked and 0 < report.score < 1


async def test_statement_file_is_mapped_for_confirmation(services, context):
    sheet = pd.DataFrame(
        [
            ["Synthetic statement (₹ in lakhs)", "", ""],
            ["Particulars", "2024-25", "2023-24"],
            ["Revenue from operations", "21,000.0", "19,500.0"],
            ["Employee benefits expense", "3,370", "3,100"],
            ["Unrelated words", "1", "2"],
        ]
    )
    buffer = io.BytesIO()
    sheet.to_excel(buffer, header=False, index=False)
    sha = save_raw(services.settings, buffer.getvalue())
    file = RawDocument(
        company_id="co1",
        origin="synthetic",
        fetched_at=utc_now(),
        sha256=sha,
        size=1,
        mime="xlsx",
        doc_type="company_statement",
        synthetic=True,
    )
    services.store.add([file, make_profile()])
    note = (await services.registry.get("M03.2").run(TASK, context("M03.2"))).records[0]
    assert isinstance(note, ControlNote)
    got = {(p["field_id"], p["period"]): (p["value"], p["unit"]) for p in note.values["proposed"]}
    assert got == {
        ("net_sales", "FY2025"): ("21000.0", "INR lakh"),
        ("net_sales", "FY2024"): ("19500.0", "INR lakh"),
        ("employee_cost", "FY2025"): ("3370", "INR lakh"),
        ("employee_cost", "FY2024"): ("3100", "INR lakh"),
    }


@pytest.mark.parametrize(
    ("field", "quote", "value"),
    [
        ("products", "We make flight software", ["flight software"]),
        ("products", "flight software and satellite ground control software",
         ["flight software", "satellite ground control software"]),
        ("products", "Our main products are ball bearings, housings", ["ball bearings", "housings"]),
        ("products", "design software", ["design software"]),
        ("location", "in Bengaluru", "Bengaluru"),
        ("location", "We are based in Navi Mumbai.", "Navi Mumbai"),
        ("markets", "for the aerospace market", ["aerospace"]),
        ("name", "We are called OrbiLekh", "OrbiLekh"),
        ("name", "The Software Company", "The Software Company"),
        ("business", "We write software", "services"),
        ("business", "we manufacture pumps", "goods"),
        ("listed", "we are not listed", "no"),
        ("stage", "no such word", None),
    ],
)  # fmt: skip
def test_chat_values_are_clean(services, field, quote, value):
    found = read_quote(field, quote, services.config.load("intake"), "INR crore")
    assert (found["value"] if found else None) == value


@pytest.mark.parametrize(
    ("message", "period"),
    [
        ("Net sales in FY2026 were 48 crore rupees", "FY2026"),
        ("For 2025-26 we had sales of Rs 48 crore", "FY2026"),
        ("Sales were 48 crore, against 40 crore in FY2025, for FY2026", None),
        ("Sales are 48 crore", None),
    ],
)
def test_chat_figure_carries_its_year(services, message, period):
    found = read_quote("net_sales", "48 crore", services.config.load("intake"), "INR crore", message)
    assert (found["value"], found["period"]) == ("48", period)


def test_services_are_not_asked_about_factories(services):
    form = services.config.load("intake")
    goods, sells = make_profile(), make_profile(attributes={"business": "services"})
    hidden = set(open_fields(goods, form)) - set(open_fields(sells, form)) - {"business"}
    assert {"steel_share", "machine_age", "shifts", "units_sold", "rejection_rate"} <= hidden
    assert "headcount" in open_fields(sells, form)


@pytest.mark.parametrize(
    ("step", "question"),
    [
        ({"label": "Net sales", "unit": "INR crore"}, "What are your net sales (in INR crore)?"),
        ({"label": "Main location", "unit": None}, "What is your main location?"),
        ({"label": "What the company sells", "unit": None, "ask": "Goods or services?"}, "Goods or services?"),
    ],
)
def test_chat_questions_are_good_english(step, question):
    assert question_for(step) == question
