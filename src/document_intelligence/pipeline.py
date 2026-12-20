"""pipeline"""

import time
from pathlib import Path
from . import tracing
from .extraction import extract_contract, save_extraction
from .storage import DEFAULT_DATABASE_PATH, initialize_database, save_contract, get_contract

def run_pipeline(
    file_path,
    output_path,
    limit: int = 1,
    force: bool = False,
    *,
    database_path: str | Path = DEFAULT_DATABASE_PATH,
    parser: str = "llamaparse",
):
    """Process up to limit PDFs, save results, and return counts and failure details."""
    if limit < 0:
        raise ValueError("limit must be zero or greater")

    in_path = Path(file_path)
    out_path = Path(output_path)

    pdf_files = sorted(
        path for path in in_path.iterdir()
        if path.is_file() and path.suffix.lower() == ".pdf"
    )

    initialize_database(database_path)
    tracing.setup_tracing()

    summary = {"attempted": 0, "succeeded": 0, "failed": 0, "skipped": 0, "failures": []}

    for pdf_file in pdf_files:
        if summary["succeeded"] + summary["failed"] >= limit:
            break

        summary["attempted"] += 1
        start_time = None
        try:
            print(f"Now processing file {pdf_file.stem}")

            # check if we have already processed the file
            if not force:
                already_processed = get_contract(pdf_file.stem, database_path)
                if already_processed is not None:
                    summary["skipped"] += 1
                    continue

            start_time = time.perf_counter()
            result = extract_contract(
                document_id=pdf_file.stem,
                pdf_path=str(pdf_file),
                parser=parser,
            )
            if result is None:
                reason = "No structured extraction was returned."
                summary["failed"] += 1
                summary["failures"].append({"document_id": pdf_file.stem, "error": reason})
                print(f"Processing failed for file {pdf_file.stem} because {reason}")
                continue

            save_extraction(result, out_path / f"{pdf_file.stem}.json")
            save_contract(result, database_path)
            summary["succeeded"] += 1
            print(f"Successfully processed file {pdf_file.stem}")

        except Exception as e:
            summary["failed"] += 1
            summary["failures"].append({"document_id": pdf_file.stem, "error": str(e)})
            print(f"Processing failed for file {pdf_file.stem} because {e}")
        finally:
            if start_time is not None:
                elapsed_seconds = time.perf_counter() - start_time
                print(f"Processing time for file {pdf_file.stem}: {elapsed_seconds:.2f} seconds")

    print(
        f"Batch complete: {summary['attempted']} attempted, "
        f"{summary['succeeded']} succeeded, {summary['failed']} failed."
    )
    return summary
