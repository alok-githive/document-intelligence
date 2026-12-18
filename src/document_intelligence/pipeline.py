"""pipeline"""

from pathlib import Path
from .extraction import extract_contract, save_extraction
from .storage import DEFAULT_DATABASE_PATH, initialize_database, save_contract

def run_pipeline(
    file_path,
    output_path,
    limit: int = 5,
    *,
    database_path: str | Path = DEFAULT_DATABASE_PATH,
):
    """Process up to limit PDFs and save successful results as JSON and in DuckDB."""
    if limit < 0:
        raise ValueError("limit must be zero or greater")

    in_path = Path(file_path)
    out_path = Path(output_path)

    pdf_files = sorted(
        path for path in in_path.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )

    initialize_database(database_path)

    for pdf_file in pdf_files[:limit]:

        result = extract_contract(
            document_id=pdf_file.stem,
            pdf_path=str(pdf_file)
        )

        if result is not None:
            save_extraction(result, out_path / f"{pdf_file.stem}.json")
            save_contract(result, database_path)
