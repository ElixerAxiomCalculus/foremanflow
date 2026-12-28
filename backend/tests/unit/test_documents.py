"""Reading synthetic documents, indexing them and finding them again."""

import httpx
import pytest

from app.acquisition.m08_documents.document_classifier import document_type, fiscal_period, statement_basis
from app.acquisition.m08_documents.layout_parser import parse
from app.acquisition.m08_documents.ocr_fallback import is_scan
from app.contracts import (
    Chunk,
    DocumentLabel,
    Edge,
    Fact,
    Firm,
    ParsedDocument,
    RawDocument,
    ReviewItem,
    RunState,
    SectionMap,
)
from app.core.clock import utc_now
from app.core.context import Context
from app.core.runner import Job, Runner
from app.nlp.names import normalise_name
from app.repository.search import fuse, search
from app.repository.vault import raw_path, save_raw
from tests.fixtures.pdf import Sheet, annual_report, money, pdf
from tests.fixtures.synthetic import industry
from tests.web import add_site, connect

PROSE = (
    "The company manufactures ball bearings at its own plant.",
    "Predictive maintenance runs on every grinding line.",
)
STEP5 = ("M09.1", "M08.2", "M08.3", "M08.1", "M08.4", "M08.5", "M09.4")


@pytest.fixture
def library(make_services):
    services = make_services(settings={"small_models_enabled": False})
    state = RunState(id="r1", run_id="r1", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(state)
    rows = industry(2)

    def put(data: bytes, firm="synthetic-firm-01", **changes):
        options = {
            "mime": "application/pdf",
            "doc_type": "annual_report",
            "synthetic": True,
            "licence": "test",
        } | changes
        file = RawDocument(
            firm_id=firm,
            origin="test",
            fetched_at=utc_now(),
            sha256=save_raw(services.settings, data),
            size=len(data),
            **options,
        )
        services.store.add([file])
        return file

    put(annual_report("Synthetic Firm 01", rows[1], rows[0], prose=PROSE))
    return services, state, put


async def read_all(services, state, steps=STEP5):
    out = {a: await Runner(services).execute(Job(a, 5), state) for a in steps}
    assert all(s["status"] in ("ok", "partial") for s in out.values()), out
    return out


async def test_annual_report_is_read_and_mapped(library):
    services, state, _ = library
    await read_all(services, state)
    find = services.store.find
    doc = find(ParsedDocument, synthetic=True)[0]
    table = next(t for t in doc.tables if t.page == 5)
    before, now = industry(2)[:2]
    want = ["Revenue from operations", "24", money(now["net_sales"]), money(before["net_sales"])]
    assert [c.text for c in table.rows[1]] == want
    assert table.rows[1][2].box is not None and not doc.checks
    label = find(DocumentLabel, synthetic=True)[0]
    assert (label.doc_type, label.period, label.basis) == ("annual_report", "FY2025", "standalone")
    sections = find(SectionMap, synthetic=True)[0].sections
    assert (sections["balance_sheet"], sections["profit_and_loss"], sections["notes"]) == ([4], [5], [6])
    pages = {c.page for c in find(Chunk, synthetic=True)}
    assert 3 in pages and not pages & {4, 5}


async def test_index_finds_the_right_text(library):
    services, state, _ = library
    await read_all(services, state)
    ctx = Context(services, services.registry.get("M09.4").manifest, "co1", "r1", synthetic=True)
    hits = search(ctx, ctx.read(Chunk), "predictive maintenance on grinding lines")
    assert "Predictive maintenance" in hits[0][0].text
    assert not search(ctx, ctx.read(Chunk), "predictive maintenance", firm_id="someone-else")


async def test_reading_twice_adds_nothing(library):
    services, state, _ = library
    await read_all(services, state)
    before = len(services.store.find(Chunk, synthetic=True))
    again = RunState(id="r2", run_id="r2", company_id="co1", synthetic=True, offline=True)
    services.store.save_run(again)
    await read_all(services, again)
    assert len(services.store.find(Chunk, synthetic=True)) == before


async def test_damaged_vault_file_is_reported(library):
    services, state, put = library
    file = put(b"%PDF-1.4 other", firm="b")
    raw_path(services.settings, file.sha256).write_bytes(b"changed")
    out = await read_all(services, state, ("M09.1",))
    assert out["M09.1"]["problems"][0]["code"] == "vault"


async def test_unreadable_file_does_not_stop_the_others(library):
    services, state, put = library
    put(b"%PDF-1.4 broken", firm="b")
    out = await read_all(services, state, ("M08.2",))
    assert out["M08.2"]["status"] == "partial" and len(services.store.find(ParsedDocument, synthetic=True)) == 1


GOLDEN = [
    (
        "Consolidated balance sheet and statement of profit and loss for the year ended 2024. Notes to accounts.",
        "annual_report",
    ),
    ("Deep groove ball bearing 6205. Bore 25 mm, dynamic load rating 14.8 kN, limiting speed 18000 rpm.", "datasheet"),
    (
        "The global bearing market size was USD 100 billion with a CAGR of 6 percent over the forecast period.",
        "market_report",
    ),
    ("Synthetic Alpha said in a statement today that it announced a new plant, a news agency reported.", "news"),
    ("About us. Our products. Contact. Careers. We manufacture products at our plants.", "company_page"),
    (
        "Investor presentation: Q4 results highlights, revenue growth, EBITDA margin and outlook.",
        "investor_presentation",
    ),
]


@pytest.mark.parametrize(("text", "expected"), GOLDEN)
def test_document_types(services, text, expected):
    assert document_type(text, services.config.load("document_types")["rules"])[0] == expected


async def test_unclear_document_goes_to_review(library):
    services, state, put = library
    put(b"Lorem ipsum dolor sit amet.", firm="b", mime="text/plain", doc_type="unknown")
    await read_all(services, state)
    items = services.store.find(ReviewItem, run_id="r1", company_id="co1", synthetic=True)
    assert [i.kind for i in items] == ["document_type"]


def test_period_and_basis():
    assert (
        fiscal_period("for the year ended March 31, 2024 and year ended March 31, 2024; year ended March 31, 2023")
        == "FY2024"
    )
    assert fiscal_period("Annual Report 2023-24") == "FY2024" and fiscal_period("nothing") is None
    assert statement_basis("standalone standalone consolidated") == "standalone" and statement_basis("") == "unknown"


async def test_scanned_page_is_read_by_ocr(library):
    pdfium = pytest.importorskip("pypdfium2")
    import io

    services, state, put = library
    sheet = Sheet()
    sheet.title("Revenue from operations 1234.50", 18)
    image = pdfium.PdfDocument(pdf([sheet]))[0].render(scale=2).to_pil()
    scan = io.BytesIO()
    image.save(scan, "PDF")
    put(scan.getvalue(), firm="scan")
    await read_all(services, state, ("M08.2", "M08.3"))
    doc = next(d for d in services.store.find(ParsedDocument, synthetic=True) if d.firm_id == "scan")
    assert doc.pages[0].ocr and "1234.50" in doc.pages[0].text and not is_scan(doc.pages[0], 80)


def test_rank_fusion():
    assert fuse([["a", "b", "c"], ["b", "c", "d"]])[0] == "b"


async def test_facts_without_their_quote_are_flagged(library, context):
    services, state, _ = library
    await read_all(services, state, ("M08.2",))
    doc = services.store.find(ParsedDocument, synthetic=True)[0]
    base = {
        "subject": "s",
        "topic": "t",
        "statement": "x",
        "source_ref": doc.document_id,
        "document_id": doc.document_id,
        "tier": 2,
        "synthetic": True,
    }
    good, bad = Fact(quote=PROSE[0], **base), Fact(quote="never printed", **base)
    services.store.add([good, bad])
    note = (await services.registry.get("M09.3").run(None, context("M09.3"))).records[0]
    assert note.values["unsupported"] == [bad.id]


async def test_entities_join_only_when_sure(services, context):
    rows = [
        ("a", "Synthetic Alpha Bearings Ltd", {"cin": "X1"}),
        ("b", "SYNTHETIC ALPHA BEARING LIMITED", {}),
        ("c", "Totally Other Name", {"cin": "X1"}),
        ("d", "Synthetic Alpha Bearings Ltd.", {"cin": "X2"}),
        ("e", "Omega Rollers 1", {}),
        ("f", "Omega Rollers 2", {}),
        ("g", "Synthetic Alfa Berings", {}),
    ]
    services.store.add([Firm(firm_id=i, name=n, identifiers=k, country="IN", synthetic=True) for i, n, k in rows])
    result = await services.registry.get("M10.1").run(None, context("M10.1"))
    joined = {(r.source, r.target) for r in result.records if isinstance(r, Edge)}
    assert {("a", "b"), ("a", "c")} <= joined
    assert ("a", "d") not in joined and ("e", "f") not in joined
    assert any("g" in r.subject for r in result.records if isinstance(r, ReviewItem))


def test_name_normaliser():
    assert normalise_name("The Synthetic-Alpha & Co. (India) Pvt. Ltd.") == "synthetic alpha and india"


async def test_page_is_crawled_and_kept(services, context):
    from app.contracts import FetchJob

    add_site(services)
    services.config.load("sources")["sources"]["site"] = services.fetcher.table["sources"]["site"]
    text = (
        "<html><body><article><h1>Plants</h1>"
        + "<p>We manufacture ball bearings in our own plant.</p>" * 10
        + "</article></body></html>"
    )
    connect(services, lambda r: httpx.Response(200, text=text, headers={"content-type": "text/html"}))
    job = FetchJob(
        question="plants",
        topic="technology",
        source_id="site",
        url="https://synthetic.example.com/plants",
        status="allowed",
        company_id="co1",
        run_id="run1",
        synthetic=True,
    )
    services.store.add([job])
    result = await services.registry.get("M07.2").run(None, context("M07.2", offline=False))
    assert [r.record_type for r in result.records] == ["RawDocument", "FetchJob"] and result.records[1].status == "done"


@pytest.mark.parametrize(
    ("table", "count"),
    [("", 0), ("<table></table>", 0), ("<table><tr><th>Plants</th></tr><tr><td>4</td></tr></table>", 1)],
)
def test_web_page_is_read_with_or_without_a_table(table, count):
    page = f"<html><body><article><p>We make ball bearings in our own plant.</p>{table}</article></body></html>"
    parts = parse(page.encode(), "text/html", 30, {}, None)
    assert "ball bearings" in parts["pages"][0].text
    assert (len(parts["tables"]), parts["checks"]) == (count, [])


@pytest.mark.models
async def test_layout_model_reads_the_same_cells(make_services):
    from app.nlp.docling_reader import read_layout

    services = make_services()
    rows = industry(1)
    data = annual_report("Synthetic Firm 01", rows[1], rows[0], ruled=False)
    tables, headings = read_layout(data, [5], services.settings.resolve(services.settings.hf_home) / "docling")
    assert [c.text for c in tables[0].rows[1]] == ["Revenue from operations", "24", "95.12", "91.53"]
    assert tables[0].page == 5 and tables[0].rows[1][2].box and headings[5]
