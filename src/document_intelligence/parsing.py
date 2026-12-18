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


def save_markdown(doc, output_path):
    """save_markdown"""
    doc.save_as_markdown(filename=output_path)
