from __future__ import annotations

from app.acquisition.m06_retrieval_planning.request_deduplicator import canonical
from app.contracts import FetchJob, RawDocument, SourceTier
from app.core.context import Context
from app.core.fetching import Fetched
from app.repository.vault import save_raw


def store_answer(ctx: Context, job: FetchJob, answer: Fetched, doc_type: str) -> RawDocument:
    """Vault file plus its fetch details."""
    keep = {k: v for k, v in answer.headers.items() if k.lower() in ("etag", "last-modified", "content-type")}
    return RawDocument(
        firm_id=job.firm_id,
        origin=canonical(job.url, job.params),
        fetched_at=ctx.clock.now(),
        sha256=save_raw(ctx.settings, answer.content),
        size=len(answer.content),
        mime=answer.mime,
        licence=answer.licence,
        doc_type=doc_type,
        tier=SourceTier(answer.tier),
        title=job.question,
        headers=keep,
        options={"source_id": job.source_id, "topic": job.topic},
    )
