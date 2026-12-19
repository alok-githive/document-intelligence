"""Verify pipeline persistence with mocked extraction."""

import json

import duckdb
import pytest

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
        expiration_perpetual=True,
    )

    def fake_extract(document_id, pdf_path):
        attempted.append(pdf_path)
        return record if document_id == "a" else None

    monkeypatch.setattr(pipeline, "extract_contract", fake_extract)
    summary = pipeline.run_pipeline(input_path, output_path, limit=2, database_path=database_path)

    assert summary == {
        "attempted": 2,
        "succeeded": 1,
        "failed": 1,
        "skipped": 0,
        "failures": [{"document_id": "b", "error": "No structured extraction was returned."}],
    }

    assert attempted == [str(input_path / "a.PDF"), str(input_path / "b.pdf")]
    assert json.loads((output_path / "a.json").read_text(encoding="utf-8")) == (
        record.model_dump(mode="json")
    )
    assert not (output_path / "b.json").exists()
    with duckdb.connect(str(database_path), read_only=True) as connection:
        assert connection.execute("SELECT * FROM contracts").fetchall() == [
            ("a", ["Company A"], None, None, True)
        ]


@pytest.mark.parametrize("failure_stage", ["extraction", "json", "database"])
def test_batch_reports_failures_and_continues(tmp_path, monkeypatch, failure_stage):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import pipeline

    input_path = tmp_path / "pdfs"
    input_path.mkdir()
    for name in ["a.pdf", "b.pdf", "c.pdf"]:
        (input_path / name).touch()
    output_path = tmp_path / "json"
    database_path = tmp_path / "contracts.duckdb"
    attempted = []
    save_json = pipeline.save_extraction
    save_database = pipeline.save_contract

    def fake_extract(document_id, pdf_path):
        attempted.append(document_id)
        if document_id == "a" and failure_stage == "extraction":
            raise RuntimeError("extraction failed")
        if document_id == "b":
            return None
        return ContractExtraction(
            document_id=document_id, parties=[], effective_date=None, expiration_date=None,
            expiration_perpetual=False,
        )

    def failing_json_save(result, path):
        if result.document_id == "a" and failure_stage == "json":
            raise OSError("json failed")
        save_json(result, path)

    def failing_database_save(result, path):
        if result.document_id == "a" and failure_stage == "database":
            raise RuntimeError("database failed")
        save_database(result, path)

    monkeypatch.setattr(pipeline, "extract_contract", fake_extract)
    monkeypatch.setattr(pipeline, "save_extraction", failing_json_save)
    monkeypatch.setattr(pipeline, "save_contract", failing_database_save)
    summary = pipeline.run_pipeline(input_path, output_path, limit=3, database_path=database_path)

    assert attempted == ["a", "b", "c"]
    assert summary == {
        "attempted": 3,
        "succeeded": 1,
        "failed": 2,
        "skipped": 0,
        "failures": [
            {"document_id": "a", "error": f"{failure_stage} failed"},
            {"document_id": "b", "error": "No structured extraction was returned."},
        ],
    }
    assert (output_path / "c.json").is_file()
    with duckdb.connect(str(database_path), read_only=True) as connection:
        assert connection.execute("SELECT document_id FROM contracts").fetchall() == [("c",)]


def test_zero_limit_returns_empty_summary_without_extraction(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import pipeline

    input_path = tmp_path / "pdfs"
    input_path.mkdir()
    (input_path / "contract.pdf").touch()

    def unexpected_extraction(*args, **kwargs):
        pytest.fail("A zero limit must not trigger extraction")

    monkeypatch.setattr(pipeline, "extract_contract", unexpected_extraction)
    summary = pipeline.run_pipeline(
        input_path,
        tmp_path / "json",
        limit=0,
        database_path=tmp_path / "contracts.duckdb",
    )
    assert summary == {
        "attempted": 0, "succeeded": 0, "failed": 0, "skipped": 0, "failures": []
    }


@pytest.mark.parametrize(
    "limit, force, expected_calls, expected_counts",
    [
        (1, False, ["c"], (3, 0, 1, 2)),
        (2, False, ["c", "d"], (4, 1, 1, 2)),
        (1, True, ["a"], (1, 1, 0, 0)),
    ],
)
def test_limit_counts_processing_after_skips(
    tmp_path, monkeypatch, limit, force, expected_calls, expected_counts
):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import pipeline

    input_path = tmp_path / "pdfs"
    input_path.mkdir()
    for name in ["a.pdf", "b.pdf", "c.pdf", "d.pdf"]:
        (input_path / name).touch()
    database_path = tmp_path / "contracts.duckdb"
    pipeline.initialize_database(database_path)
    for document_id in ["a", "b"]:
        pipeline.save_contract(
            ContractExtraction(
                document_id=document_id, parties=[], effective_date=None, expiration_date=None,
                expiration_perpetual=False,
            ),
            database_path,
        )
    calls = []

    def fake_extract(document_id, pdf_path):
        calls.append(document_id)
        if document_id == "c":
            return None
        return ContractExtraction(
            document_id=document_id, parties=[], effective_date=None, expiration_date=None,
            expiration_perpetual=False,
        )

    monkeypatch.setattr(pipeline, "extract_contract", fake_extract)
    summary = pipeline.run_pipeline(
        input_path,
        tmp_path / "json",
        limit=limit,
        force=force,
        database_path=database_path,
    )

    assert calls == expected_calls
    assert tuple(summary[key] for key in ["attempted", "succeeded", "failed", "skipped"]) == (
        expected_counts
    )


def test_all_existing_contracts_are_skipped_without_extraction(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import pipeline

    input_path = tmp_path / "pdfs"
    input_path.mkdir()
    database_path = tmp_path / "contracts.duckdb"
    pipeline.initialize_database(database_path)
    for document_id in ["a", "b"]:
        (input_path / f"{document_id}.pdf").touch()
        pipeline.save_contract(
            ContractExtraction(
                document_id=document_id, parties=[], effective_date=None, expiration_date=None,
                expiration_perpetual=False,
            ),
            database_path,
        )

    def unexpected_extraction(*args, **kwargs):
        pytest.fail("Existing contracts must not trigger extraction")

    monkeypatch.setattr(pipeline, "extract_contract", unexpected_extraction)
    summary = pipeline.run_pipeline(
        input_path, tmp_path / "json", database_path=database_path
    )
    assert summary == {
        "attempted": 2, "succeeded": 0, "failed": 0, "skipped": 2, "failures": []
    }


def test_elapsed_times_cover_success_and_failures_but_not_skips(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import pipeline

    input_path = tmp_path / "pdfs"
    input_path.mkdir()
    for name in ["a.pdf", "b.pdf", "c.pdf", "d.pdf"]:
        (input_path / name).touch()
    database_path = tmp_path / "contracts.duckdb"
    pipeline.initialize_database(database_path)
    saved = ContractExtraction(
        document_id="d", parties=[], effective_date=None, expiration_date=None,
        expiration_perpetual=False,
    )
    pipeline.save_contract(saved, database_path)

    def fake_extract(document_id, pdf_path):
        if document_id == "b":
            return None
        if document_id == "c":
            raise RuntimeError("simulated extraction failure")
        return saved.model_copy(update={"document_id": document_id})

    readings = iter([100.0, 103.0, 200.0, 205.0, 300.0, 307.0])
    monkeypatch.setattr(pipeline, "extract_contract", fake_extract)
    monkeypatch.setattr(pipeline.time, "perf_counter", lambda: next(readings))
    summary = pipeline.run_pipeline(
        input_path, tmp_path / "json", limit=4, database_path=database_path
    )

    output = capsys.readouterr().out
    assert "Processing time for file a: 3.00 seconds" in output
    assert "Processing time for file b: 5.00 seconds" in output
    assert "Processing time for file c: 7.00 seconds" in output
    assert "Processing time for file d:" not in output
    assert summary["succeeded"] == 1
    assert summary["failed"] == 2
    assert summary["skipped"] == 1
