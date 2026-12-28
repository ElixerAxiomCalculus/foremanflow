from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

import filetype
from fastapi import APIRouter, File, Form, UploadFile
from pydantic import BaseModel

from app.api.deps import Limit, Offset, Runs, Svc, company_or_404
from app.contracts import RawDocument, RunState, SourceTier, new_id, utc_now
from app.core.errors import InvalidField, TooLarge, WrongType
from app.core.ids import slug
from app.repository.vault import save_raw

router = APIRouter(tags=["imports"])
MAX_BYTES = 60_000_000
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PRIVATE = ("company_statement", "product_lines")
PANEL = ("panel_template", "prowess", "capitaline")
DocKind = Literal[
    "panel_template",
    "prowess",
    "capitaline",
    "company_statement",
    "product_lines",
    "annual_report",
    "investor_presentation",
    "datasheet",
    "news",
    "papers",
    "market_report",
    "trade_data",
    "price_series",
    "company_page",
    "golden_figures",
    "golden_peers",
    "peer_list",
]


class ImportSaved(BaseModel):
    document_id: str
    sha256: str
    kind: str
    status: str
    records: int
    problems: list[dict[str, Any]]


class ImportSummary(BaseModel):
    document_id: str
    kind: str
    firm: str | None
    status: str
    records: int
    problems: list[dict[str, Any]]
    private: bool
    synthetic: bool
    saved_at: datetime


class ImportList(BaseModel):
    imports: list[ImportSummary]
    total: int


def real_type(data: bytes, name: str) -> str:
    """Type from the content, never from the name alone."""
    kind = filetype.guess_mime(data)
    ending = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if kind == "application/pdf":
        return kind
    if kind in (XLSX, "application/zip") and ending == "xlsx":
        return XLSX
    if kind is None and ending in ("csv", "html", "htm", "json", "txt"):
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise WrongType("text files must be UTF-8") from error
        return {"csv": "text/csv", "json": "application/json", "txt": "text/plain"}.get(ending, "text/html")
    raise WrongType("only PDF, XLSX, CSV, HTML, JSON and TXT files are accepted")


def reading_of(document_id: str) -> str:
    """Run id under which a file was read at its upload."""
    return f"import-{document_id}"


@router.get("/imports")
def list_imports(
    svc: Svc, company_id: str | None = None, kind: DocKind | None = None, limit: Limit = 50, offset: Offset = 0
) -> ImportList:
    """Shared files, and with a company_id also the private files of that company."""
    synthetic = company_or_404(svc, company_id).synthetic if company_id else None
    found, total = svc.store.import_page(company_id, synthetic, kind, limit, offset)
    read = svc.store.last_results([reading_of(d.id) for d in found])
    rows = []
    for d in found:
        done = read.get(reading_of(d.id), {"status": "stored", "count": 0, "problems": []})
        rows.append(
            ImportSummary(
                document_id=d.id,
                kind=d.doc_type,
                firm=d.title or None,
                status=done["status"],
                records=done["count"],
                problems=done["problems"][:50],
                private=d.company_id is not None,
                synthetic=d.synthetic,
                saved_at=d.created_at,
            )
        )
    return ImportList(imports=rows, total=total)


@router.post("/imports", status_code=201)
def upload(
    svc: Svc,
    runs: Runs,
    file: Annotated[UploadFile, File()],
    kind: Annotated[DocKind, Form()],
    firm: Annotated[str | None, Form(max_length=200)] = None,
    company_id: Annotated[str | None, Form()] = None,
    period: Annotated[str | None, Form(pattern=r"^FY20\d\d$")] = None,
    publisher: Annotated[str | None, Form(max_length=200)] = None,
    published: Annotated[date | None, Form()] = None,
    source: Annotated[str | None, Form(max_length=500)] = None,
    synthetic: Annotated[bool, Form()] = False,
) -> ImportSaved:
    """Store a report or export under a generated name."""
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise TooLarge("the file is larger than 60 MB", limit=MAX_BYTES)
    if not data:
        raise InvalidField("the file is empty")
    if kind in PRIVATE and not company_id:
        raise InvalidField("this kind of file needs a company_id")
    if company_id:
        synthetic = company_or_404(svc, company_id).synthetic
    mime = real_type(data, file.filename or "")
    sha = save_raw(svc.settings, data)
    private = kind in PRIVATE
    document = RawDocument(
        firm_id=slug(firm) if firm else None,
        origin=source or f"upload:{sha[:12]}",
        fetched_at=utc_now(),
        sha256=sha,
        size=len(data),
        mime=mime,
        doc_type=kind,
        period=period,
        publisher=publisher,
        published=published,
        title=firm or "",
        tier=SourceTier.OPEN_WEB if kind in ("news", "company_page") else SourceTier.DOCUMENT,
        licence="supplied by the user",
        synthetic=synthetic,
        company_id=company_id if private else None,
        id=new_id(),
    )
    svc.store.add([document])
    if kind not in PANEL:
        return ImportSaved(document_id=document.id, sha256=sha, kind=kind, status="stored", records=0, problems=[])
    state = RunState(run_id=reading_of(document.id), company_id=None, synthetic=synthetic)
    summary = runs.run_agent("M07.4", state, {"document_id": document.id})
    return ImportSaved(
        document_id=document.id,
        sha256=sha,
        kind=kind,
        status=summary["status"],
        records=summary["count"],
        problems=summary["problems"][:50],
    )
