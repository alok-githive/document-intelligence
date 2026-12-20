"""Exercise HTTP uploads and persistence without paid model requests."""

import json
from pathlib import Path

import duckdb
import pytest
from fastapi.testclient import TestClient

from document_intelligence.storage import initialize_database, save_contract
from factories import make_record


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key-no-network-requests")
    from document_intelligence import api, extraction

    monkeypatch.setattr(api, "UPLOAD_DIRECTORY", tmp_path / "uploads")
    monkeypatch.setattr(api, "EXTRACTION_DIRECTORY", tmp_path / "extractions")
    monkeypatch.setattr(api, "DATABASE_PATH", tmp_path / "contracts.duckdb")

    def unexpected_extraction(*args, **kwargs):
        pytest.fail("This request should not trigger extraction")

    monkeypatch.setattr(extraction, "extract_contract", unexpected_extraction)
    with TestClient(api.app) as client:
        yield client, api, extraction


def test_health_and_upload_methods(api_client):
    client, _, _ = api_client
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert client.get("/upload_contract").status_code == 405
    operation = client.get("/openapi.json").json()["paths"]["/upload_contract"]["post"]
    assert "multipart/form-data" in operation["requestBody"]["content"]


def test_same_filename_uploads_get_separate_records(api_client, monkeypatch):
    client, api, extraction = api_client
    content = b"%PDF-1.7\nmock PDF; the parser is not called in this test"

    def fake_extract(document_id, pdf_path, **kwargs):
        assert Path(pdf_path).read_bytes() == content
        return make_record(
            document_id, parties=["Company A", "Company B"], effective_date="2020-03-01"
        )

    monkeypatch.setattr(extraction, "extract_contract", fake_extract)
    ids = []
    for _ in range(2):
        response = client.post(
            "/upload_contract",
            files={"file": ("../../contract.PDF", content, "application/pdf")},
        )
        assert response.status_code == 201
        record = response.json()
        ids.append(record["document_id"])
        output_path = api.EXTRACTION_DIRECTORY / f"{record['document_id']}.json"
        assert json.loads(output_path.read_text(encoding="utf-8")) == record

    assert ids[0] != ids[1]
    assert len(list(api.UPLOAD_DIRECTORY.glob("*.pdf"))) == 2
    with duckdb.connect(str(api.DATABASE_PATH), read_only=True) as connection:
        rows = connection.execute("SELECT document_id, parties FROM contracts").fetchall()
        assert sorted(rows) == sorted((doc_id, ["Company A", "Company B"]) for doc_id in ids)


def test_upload_passes_chosen_parser_and_rejects_unknown_ones(api_client, monkeypatch):
    client, _, extraction = api_client
    calls = []

    def fake_extract(document_id, pdf_path, **kwargs):
        calls.append(kwargs)
        return make_record(document_id)

    monkeypatch.setattr(extraction, "extract_contract", fake_extract)
    upload = {"file": ("contract.pdf", b"%PDF-1.7", "application/pdf")}

    assert client.post("/upload_contract", files=upload).status_code == 201
    assert client.post(
        "/upload_contract?parser=openai_pdf&disable_cache=true", files=upload
    ).status_code == 201
    assert calls == [
        {"parser": "llamaparse", "disable_cache": False},
        {"parser": "openai_pdf", "disable_cache": True},
    ]
    assert client.post("/upload_contract?parser=unknown", files=upload).status_code == 422


@pytest.mark.parametrize(
    "filename, content, status",
    [("contract.txt", b"%PDF-1.7", 415), ("contract.pdf", b"not a PDF", 400)],
)
def test_rejects_non_pdf_uploads(api_client, filename, content, status):
    client, api, _ = api_client
    response = client.post(
        "/upload_contract", files={"file": (filename, content, "application/octet-stream")}
    )
    assert response.status_code == status
    assert not api.UPLOAD_DIRECTORY.exists()
    assert not api.DATABASE_PATH.exists()


def test_requires_a_file(api_client):
    client, _, _ = api_client
    assert client.post("/upload_contract").status_code == 422


def test_missing_extraction_is_reported_without_saving_result(api_client, monkeypatch):
    client, api, extraction = api_client
    monkeypatch.setattr(extraction, "extract_contract", lambda *args, **kwargs: None)
    response = client.post(
        "/upload_contract", files={"file": ("contract.pdf", b"%PDF-1.7", "application/pdf")}
    )
    assert response.status_code == 502
    assert not api.EXTRACTION_DIRECTORY.exists()
    assert not api.DATABASE_PATH.exists()


def test_processing_error_is_logged_without_exposing_details(api_client, monkeypatch, caplog):
    client, _, extraction = api_client

    def failing_extract(*args, **kwargs):
        raise RuntimeError("simulated parser failure")

    monkeypatch.setattr(extraction, "extract_contract", failing_extract)
    response = client.post(
        "/upload_contract", files={"file": ("contract.pdf", b"%PDF-1.7", "application/pdf")}
    )
    assert response.status_code == 500
    assert "simulated parser failure" not in response.text
    assert "simulated parser failure" in caplog.text


def test_get_saved_contract(api_client):
    client, api, _ = api_client
    record = make_record(
        "saved-contract", parties=["Company A", "Company B"], effective_date="2020-03-01"
    )
    initialize_database(api.DATABASE_PATH)
    save_contract(record, api.DATABASE_PATH)

    response = client.get("/contracts/saved-contract")
    assert response.status_code == 200
    assert response.json() == record.model_dump(mode="json")


def test_get_unknown_contract(api_client):
    client, api, _ = api_client
    initialize_database(api.DATABASE_PATH)
    response = client.get("/contracts/unknown-id")
    assert response.status_code == 404
    assert response.json() == {"detail": "Contract not found."}


def test_get_before_any_contracts_are_saved(api_client):
    client, api, _ = api_client
    assert client.get("/contracts/unknown-id").status_code == 404
    assert not api.DATABASE_PATH.exists()


def test_get_database_failure_returns_server_error(api_client, monkeypatch):
    client, api, _ = api_client

    def failing_lookup(*args):
        raise RuntimeError("simulated database failure")

    monkeypatch.setattr(api, "get_contract", failing_lookup)
    response = client.get("/contracts/saved-contract")
    assert response.status_code == 500
    assert "simulated database failure" not in response.text
