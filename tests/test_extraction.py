"""Verify how extraction builds model requests, without making model requests."""

from types import SimpleNamespace
from unittest.mock import Mock

from document_intelligence.schemas import ContractExtraction, ContractFields


def test_model_does_not_supply_document_id(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import extraction

    fields = ContractFields(
        parties=["Company A"], effective_date=None, expiration_date=None, expiration_perpetual=False
    )
    parse_response = Mock(
        return_value=SimpleNamespace(id="resp_1", model="m", usage=None, output_parsed=fields)
    )
    monkeypatch.setattr(
        extraction, "client", SimpleNamespace(responses=SimpleNamespace(parse=parse_response))
    )
    monkeypatch.setattr(
        extraction, "parse_document",
        lambda path: SimpleNamespace(export_to_markdown=lambda: "mock contract text"),
    )

    result = extraction.extract_contract(
        "app-id-123", "unused.pdf", metrics_path=tmp_path / "metrics.jsonl"
    )

    request = parse_response.call_args.kwargs
    assert "document_id" not in request["text_format"].model_fields
    assert "app-id-123" not in request["instructions"]
    assert "expiration_perpetual" in request["text_format"].model_fields
    assert result == ContractExtraction(
        document_id="app-id-123",
        parties=["Company A"],
        effective_date=None,
        expiration_date=None,
        expiration_perpetual=False,
    )
