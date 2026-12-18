"""Parse contract PDFs and save their Markdown representation."""

from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
from docling.datamodel.base_models import InputFormat
from docling.document_converter import DocumentConverter, PdfFormatOption

from document_intelligence.tracing import trace_operation

@trace_operation("parse_document")
def parse_document(pdf_path):
    """Parse a PDF using Docling with the PDFium backend."""
    converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(
                backend=PyPdfiumDocumentBackend
            )
        }
    )
    return converter.convert(pdf_path).document


def save_markdown(doc, output_path):
    """save_markdown"""
    doc.save_as_markdown(filename=output_path)
