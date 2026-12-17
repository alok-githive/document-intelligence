"""pipeline"""

from pathlib import Path
from .extraction import extract_contract, save_extraction

def run_pipeline(file_path, output_path, limit: int = 5):
    """Process at most limit PDFs in filename order; default to five."""
    if limit < 0:
        raise ValueError("limit must be zero or greater")

    in_path = Path(file_path)
    out_path = Path(output_path)

    pdf_files = sorted(
        path for path in in_path.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )

    for pdf_file in pdf_files[:limit]:

        result = extract_contract(
            document_id=pdf_file.stem,
            pdf_path=str(pdf_file)
        )

        if result is not None:
            save_extraction(result, out_path / f"{pdf_file.stem}.json")
