"""Build contract records for tests.

Tests pass only the fields they check; everything else uses the defaults below.
When the schema gains a field, add its default here instead of editing every test.
"""

from document_intelligence.schemas import ContractExtraction, ContractFields

DEFAULT_FIELDS = {
    "parties": [],
    "effective_date": None,
    "expiration_date": None,
    "expiration_perpetual": False,
}


def make_fields(**overrides) -> ContractFields:
    """Return model-facing fields with defaults, replacing any given values."""
    # Pydantic ignores unknown keyword arguments, so a misspelled field
    # would otherwise silently fall back to its default.
    unknown = overrides.keys() - ContractFields.model_fields.keys()
    if unknown:
        raise TypeError(f"Unknown contract fields: {sorted(unknown)}")
    return ContractFields(**(DEFAULT_FIELDS | overrides))


def make_record(document_id="contract-1", **overrides) -> ContractExtraction:
    """Return a stored record: the given document ID plus fields from make_fields."""
    return ContractExtraction(document_id=document_id, **make_fields(**overrides).model_dump())
