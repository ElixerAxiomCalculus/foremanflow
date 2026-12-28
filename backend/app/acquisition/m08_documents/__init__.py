from app.acquisition.m08_documents.chunker_embedder import ChunkerEmbedder
from app.acquisition.m08_documents.document_classifier import DocumentClassifier
from app.acquisition.m08_documents.layout_parser import LayoutParser
from app.acquisition.m08_documents.ocr_fallback import OcrFallback
from app.acquisition.m08_documents.section_finder import SectionFinder

AGENTS = [DocumentClassifier, LayoutParser, OcrFallback, SectionFinder, ChunkerEmbedder]
