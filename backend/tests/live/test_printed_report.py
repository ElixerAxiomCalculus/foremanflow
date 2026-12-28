"""Compares Timken's newest annual XBRL figures with the words of its printed 10-K. Three requests."""

import json
import re
from datetime import UTC, datetime

import pytest
from lxml import html

from app.contracts import RawDocument
from app.core.config import read_yaml
from app.core.settings import BACKEND_ROOT, Settings
from app.domain.m12_finance.structured_reader import read_facts

pytestmark = pytest.mark.live
CIK = "0000098362"
CORE = {"net_sales", "net_fixed_assets", "operating_profit", "total_assets", "finance_cost", "capital_expenditure"}


async def test_xbrl_figures_are_printed_in_the_10k(make_services):
    own = Settings()
    names = ("sec_contact_name", "sec_contact_email")
    if not own.configured(*names):
        pytest.skip("the SEC contact is still dummy")
    fetcher = make_services(settings={n: getattr(own, n) for n in names}).fetcher
    listing = json.loads((await fetcher.get(f"https://data.sec.gov/submissions/CIK{CIK}.json", "sec_edgar")).content)
    filings = listing["filings"]["recent"]
    at = filings["form"].index("10-K")
    number, name = filings["accessionNumber"][at], filings["primaryDocument"][at]
    folder = f"https://www.sec.gov/Archives/edgar/data/{int(CIK)}/{number.replace('-', '')}"
    page = html.fromstring((await fetcher.get(f"{folder}/{name}", "sec_edgar")).content)
    printed = set(re.findall(r"\d[\d,]*\.\d", page.text_content()))
    answer = await fetcher.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json", "sec_edgar")
    table = read_yaml(BACKEND_ROOT / "config" / "variables.yaml")
    now = datetime.now(UTC)
    file = RawDocument(firm_id="timken", origin="sec", fetched_at=now, sha256="0" * 64, size=1, mime="application/json")
    rows = read_facts(json.loads(answer.content), file, table["variables"], table["xbrl"])
    newest = {
        o.variable: f"{abs(o.value) / 10**6:,.1f}"
        for o in rows
        if o.provenance.locator.endswith(filings["reportDate"][at]) and o.provenance.source_ref.endswith(number)
    }
    assert newest.keys() >= CORE
    # Printed only as its two parts, current and long-term.
    newest.pop("borrowings", None)
    assert {k: v for k, v in newest.items() if v not in printed} == {}
