"""Verify how extraction builds model requests, without making model requests."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from factories import make_fields, make_record


def test_model_does_not_supply_document_id(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import extraction

    fields = make_fields(parties=["Company A"])
    parse_response = Mock(
        return_value=SimpleNamespace(id="resp_1", model="m", usage=None, output_parsed=fields)
    )
    monkeypatch.setattr(
        extraction, "client", SimpleNamespace(responses=SimpleNamespace(parse=parse_response))
    )
    monkeypatch.setattr(extraction, "parse_with_llamaparse", lambda path, **kwargs: "mock contract text")

    result = extraction.extract_contract(
        "app-id-123", "unused.pdf", metrics_path=tmp_path / "metrics.jsonl"
    )

    request = parse_response.call_args.kwargs
    assert "document_id" not in request["text_format"].model_fields
    assert "app-id-123" not in request["instructions"]
    assert "expiration_perpetual" in request["text_format"].model_fields
    assert result == make_record("app-id-123", parties=["Company A"])


def test_openai_pdf_sends_the_file_without_a_parser(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import extraction

    pdf_path = tmp_path / "contract.pdf"
    pdf_path.write_bytes(b"%PDF-1.7 test")
    parse_response = Mock(
        return_value=SimpleNamespace(id="resp_1", model="m", usage=None, output_parsed=make_fields())
    )
    monkeypatch.setattr(
        extraction, "client", SimpleNamespace(responses=SimpleNamespace(parse=parse_response))
    )

    def no_parser(*args, **kwargs):
        pytest.fail("openai_pdf must not use a parser")

    monkeypatch.setattr(extraction, "parse_document", no_parser)
    monkeypatch.setattr(extraction, "parse_with_llamaparse", no_parser)

    extraction.extract_contract(
        "c1", str(pdf_path), metrics_path=tmp_path / "metrics.jsonl", parser="openai_pdf"
    )

    content = parse_response.call_args.kwargs["input"][0]["content"]
    assert content == [
        {
            "type": "input_file",
            "filename": "contract.pdf",
            # base64 of b"%PDF-1.7 test"
            "file_data": "data:application/pdf;base64,JVBERi0xLjcgdGVzdA==",
        }
    ]
