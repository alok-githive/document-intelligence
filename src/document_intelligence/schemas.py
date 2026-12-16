"""Pydantic models for extracted contract data."""

from datetime import date

from pydantic import BaseModel

class ContractExtraction(BaseModel):
    """Structured information extracted from one contract."""
    document_id: str
    parties: list[str]
    effective_date: date | None
    expiration_date: date | None
