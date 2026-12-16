"""save_markdown"""

from docling.document_converter import DocumentConverter

def parse_document(pdf_path):
    """Hello"""
    return DocumentConverter().convert(pdf_path).document


def save_markdown(doc, output_path):
    """save_markdown"""
    doc.save_as_markdown(filename=output_path)

