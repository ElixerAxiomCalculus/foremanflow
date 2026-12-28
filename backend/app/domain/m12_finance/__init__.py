from app.domain.m12_finance.notes_extractor import NotesExtractor
from app.domain.m12_finance.related_party_extractor import RelatedPartyExtractor
from app.domain.m12_finance.span_verifier import SpanVerifier
from app.domain.m12_finance.statement_extractor import StatementExtractor
from app.domain.m12_finance.structured_reader import StructuredReader

AGENTS = [StructuredReader, StatementExtractor, NotesExtractor, RelatedPartyExtractor, SpanVerifier]
