"""Parse contract PDFs and save their Markdown representation."""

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
def parse_with_llamaparse(pdf_path) -> str:
    """Parse a PDF with LlamaParse, where a vision model reads each page, and return Markdown.

    Needs the optional dependency (uv sync --extra llamaparse) and LLAMA_CLOUD_API_KEY.
    LlamaParse charges per page.
    """
    from llama_parse import LlamaParse  # optional dependency, so imported only when used

    llama_parser = LlamaParse(result_type="markdown", parse_mode="parse_page_with_lvm")
    documents = llama_parser.load_data(str(pdf_path))
    return "\n\n".join(document.text for document in documents)


def save_markdown(doc, output_path):
    """save_markdown"""
    doc.save_as_markdown(filename=output_path)
