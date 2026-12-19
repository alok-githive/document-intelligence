"""Pydantic models for extracted contract data."""

from datetime import date

from pydantic import BaseModel


class ContractFields(BaseModel):
    """Fields the model extracts from contract text."""

    parties: list[str]
    effective_date: date | None
    expiration_date: date | None
    expiration_perpetual: bool


class ContractExtraction(ContractFields):
    """Extracted fields stored under the application's document ID."""

    document_id: str
