"""HTTP endpoints for uploading and extracting contracts."""

import logging
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException, UploadFile

from . import tracing
from .schemas import ContractExtraction
from .storage import DEFAULT_DATABASE_PATH, get_contract, initialize_database, save_contract

logger = logging.getLogger(__name__)
UPLOAD_DIRECTORY = Path("data/raw/uploads")
EXTRACTION_DIRECTORY = Path("data/processed/extractions")
DATABASE_PATH = DEFAULT_DATABASE_PATH

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Configure tracing at startup and flush pending spans on shutdown."""
    provider = tracing.setup_tracing()
    try:
        yield
    finally:
        provider.force_flush()


app = FastAPI(lifespan=lifespan)


@app.get("/health")
def health():
    """Confirm that the API server is running."""
    return {"status": "ok"}


@app.get("/contracts/{document_id}", response_model=ContractExtraction)
def get_contract_data(document_id: str):
    """Retrieve an existing extraction without processing the PDF again."""
    try:
        result = get_contract(document_id, DATABASE_PATH)
    except Exception as exc:
        logger.exception("Could not retrieve contract %s", document_id)
        raise HTTPException(status_code=500, detail="Could not retrieve the contract.") from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Contract not found.")
    return result


@app.post("/upload_contract", response_model=ContractExtraction, status_code=201)
def post_contract_data(
    file: UploadFile,
    parser: Literal["docling", "llamaparse", "openai_pdf"] = "llamaparse",
    disable_cache: bool = False,
):
    """Save a PDF, extract its fields, and persist and return the result.

    parser chooses what the model reads: Docling text, LlamaParse text, or the
    PDF itself (openai_pdf). Set disable_cache to make LlamaParse parse the
    file again instead of reusing a saved result (charged again).
    """
    if not file.filename or Path(file.filename).suffix.lower() != ".pdf":
        raise HTTPException(status_code=415, detail="Please upload a PDF file.")

    if file.file.read(5) != b"%PDF-":
        raise HTTPException(status_code=400, detail="The file has no PDF header.")
    file.file.seek(0)

    document_id = uuid4().hex
    pdf_path = UPLOAD_DIRECTORY / f"{document_id}.pdf"

    try:
        UPLOAD_DIRECTORY.mkdir(parents=True, exist_ok=True)
        with pdf_path.open("xb") as destination:
            shutil.copyfileobj(file.file, destination)

        # Load the model client only when processing a valid upload.
        from .extraction import extract_contract, save_extraction

        result = extract_contract(
            document_id, str(pdf_path), parser=parser, disable_cache=disable_cache
        )
        if result is None:
            raise HTTPException(status_code=502, detail="No structured extraction was returned.")

        save_extraction(result, EXTRACTION_DIRECTORY / f"{document_id}.json")
        initialize_database(DATABASE_PATH)
        save_contract(result, DATABASE_PATH)
        return result
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Contract processing failed for %s", document_id)
        raise HTTPException(
            status_code=500,
            detail="Contract processing failed. Check the server logs for details.",
        ) from exc
