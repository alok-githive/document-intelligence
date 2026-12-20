"""Parse contract PDFs and save their Markdown representation."""

from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter, PdfFormatOption

from document_intelligence.pdf_backend import FormAwarePdfiumDocumentBackend
from document_intelligence.tracing import trace_operation


@trace_operation("parse_document")
def parse_document(pdf_path):
    """Parse a PDF with corrected PDFium geometry and Docling's hybrid OCR."""
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(backend=FormAwarePdfiumDocumentBackend)}
    )
    return converter.convert(pdf_path).document


@trace_operation("parse_with_llamaparse")
def parse_with_llamaparse(pdf_path, disable_cache: bool = False) -> str:
    """Parse a PDF with LlamaParse v2 in the cloud and return Markdown.

    Uses the "agentic" tier, where LlamaIndex's document model reads each page
    (10 credits per page). Needs the optional dependency
    (uv sync --extra llamaparse) and LLAMA_CLOUD_API_KEY. LlamaParse may return
    a saved result for a file it has parsed before; disable_cache=True forces a
    fresh parse, which is charged again.
    """
    from llama_cloud import LlamaCloud  # optional dependency, so imported only when used

    result = LlamaCloud().parsing.parse(
        upload_file=Path(pdf_path),
        tier="agentic",
        version="latest",
        expand=["markdown_full"],
        disable_cache=disable_cache,
    )
    # A failed job is reported in its status, not raised, so check it here
    # rather than sending empty text to the model.
    if result.job.status != "COMPLETED" or not result.markdown_full:
        raise RuntimeError(
            f"LlamaParse job {result.job.id} ended {result.job.status}: {result.job.error_message}"
        )
    return result.markdown_full


def save_markdown(doc, output_path):
    """save_markdown"""
    doc.save_as_markdown(filename=output_path)
