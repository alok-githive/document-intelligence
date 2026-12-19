"""Verify reported model usage and recording without making model requests."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from document_intelligence.metrics import collect_metrics, save_metrics
from document_intelligence.schemas import ContractExtraction, ContractFields


def make_response(response_id="resp_1", usage=True, parsed=None):
    return SimpleNamespace(
        id=response_id,
        model="reported-model-version",
        usage=(
            SimpleNamespace(input_tokens=120, output_tokens=30, total_tokens=150)
            if usage else None
        ),
        output_parsed=parsed,
    )


def test_collects_reported_counts_and_model():
    metrics = collect_metrics("contract-1", make_response())
    assert metrics.document_id == "contract-1"
    assert metrics.response_id == "resp_1"
    assert metrics.model == "reported-model-version"
    assert (metrics.input_tokens, metrics.output_tokens, metrics.total_tokens) == (120, 30, 150)
    assert metrics.recorded_at.utcoffset().total_seconds() == 0


def test_missing_usage_remains_unknown_and_reported_zero_is_preserved():
    metrics = collect_metrics("contract-1", make_response(usage=False))
    assert (metrics.input_tokens, metrics.output_tokens, metrics.total_tokens) == (None, None, None)

    response = make_response()
    response.usage = SimpleNamespace(input_tokens=0, output_tokens=0, total_tokens=0)
    metrics = collect_metrics("contract-1", response)
    assert (metrics.input_tokens, metrics.output_tokens, metrics.total_tokens) == (0, 0, 0)


def test_saved_usage_preserves_multiple_requests_for_same_document(tmp_path):
    path = tmp_path / "nested" / "metrics.jsonl"
    first = collect_metrics("契約-1", make_response(response_id="resp_1"))
    second = collect_metrics("契約-1", make_response(response_id="resp_2", usage=False))
    save_metrics(first, path)
    save_metrics(second, path)

    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows == [first.model_dump(mode="json"), second.model_dump(mode="json")]


@pytest.mark.parametrize("has_result", [True, False])
def test_extraction_records_usage_even_without_parsed_result(tmp_path, monkeypatch, has_result):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import extraction

    fields = (
        ContractFields(
            parties=["Company A"],
            effective_date=None,
            expiration_date=None,
            expiration_perpetual=False,
        )
        if has_result else None
    )
    record = (
        ContractExtraction(document_id="contract-1", **fields.model_dump())
        if has_result else None
    )
    response = make_response(parsed=fields)
    parse_response = Mock(return_value=response)
    monkeypatch.setattr(
        extraction, "client", SimpleNamespace(responses=SimpleNamespace(parse=parse_response))
    )
    monkeypatch.setattr(
        extraction, "parse_document",
        lambda path: SimpleNamespace(export_to_markdown=lambda: "mock contract text"),
    )
    metrics_path = tmp_path / "metrics.jsonl"

    result = extraction.extract_contract("contract-1", "unused.pdf", metrics_path=metrics_path)

    assert result == record
    assert parse_response.call_count == 1
    row = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert row["document_id"] == "contract-1"
    assert row["total_tokens"] == 150
    assert row["response_id"] == response.id


def test_metrics_write_failure_keeps_extracted_contract(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import extraction

    fields = ContractFields(
        parties=[], effective_date=None, expiration_date=None, expiration_perpetual=False
    )
    record = ContractExtraction(document_id="contract-1", **fields.model_dump())
    monkeypatch.setattr(
        extraction, "client",
        SimpleNamespace(responses=SimpleNamespace(parse=Mock(return_value=make_response(parsed=fields)))),
    )
    monkeypatch.setattr(
        extraction, "parse_document",
        lambda path: SimpleNamespace(export_to_markdown=lambda: "mock contract text"),
    )

    def fail_write(*args):
        raise OSError("simulated write failure")

    monkeypatch.setattr(extraction, "save_metrics", fail_write)
    assert extraction.extract_contract(
        "contract-1", "unused.pdf", metrics_path=tmp_path / "unused.jsonl"
    ) == record
    assert "Could not save model usage for contract-1" in caplog.text
