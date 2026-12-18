"""Verify pipeline persistence with mocked extraction."""

import json

import duckdb

from document_intelligence.schemas import ContractExtraction


def test_pipeline_saves_successful_results_to_json_and_database(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import pipeline

    input_path = tmp_path / "pdfs"
    input_path.mkdir()
    for name in ["a.PDF", "b.pdf", "ignored.txt"]:
        (input_path / name).touch()
    (input_path / "folder.pdf").mkdir()
    output_path = tmp_path / "json"
    database_path = tmp_path / "contracts.duckdb"
    attempted = []
    record = ContractExtraction(
        document_id="a",
        parties=["Company A"],
        effective_date=None,
        expiration_date=None,
    )

    def fake_extract(document_id, pdf_path):
        attempted.append(pdf_path)
        return record if document_id == "a" else None

    monkeypatch.setattr(pipeline, "extract_contract", fake_extract)
    pipeline.run_pipeline(input_path, output_path, database_path=database_path)

    assert attempted == [str(input_path / "a.PDF"), str(input_path / "b.pdf")]
    assert json.loads((output_path / "a.json").read_text(encoding="utf-8")) == (
        record.model_dump(mode="json")
    )
    assert not (output_path / "b.json").exists()
    with duckdb.connect(str(database_path), read_only=True) as connection:
        assert connection.execute("SELECT * FROM contracts").fetchall() == [
            ("a", ["Company A"], None, None)
        ]
