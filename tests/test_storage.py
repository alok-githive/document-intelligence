"""Check persistent storage and updates without making model requests."""

from datetime import date

import duckdb

from document_intelligence.schemas import ContractExtraction
from document_intelligence.storage import get_contract, initialize_database, save_contract


def test_record_round_trip_and_reinitialization(tmp_path):
    database_path = tmp_path / "nested" / "contracts.duckdb"
    initialize_database(database_path)
    record = ContractExtraction(
        document_id="contract-'1",
        parties=["O'Brien Corp.", "Second Company"],
        effective_date=date(2020, 3, 1),
        expiration_date=None,
        expiration_perpetual=True,
    )

    save_contract(record, database_path)
    initialize_database(database_path)

    with duckdb.connect(str(database_path), read_only=True) as connection:
        assert connection.execute("SELECT * FROM contracts").fetchall() == [
            (record.document_id, record.parties, record.effective_date, None, True)
        ]

    assert get_contract(record.document_id, database_path) == record
    assert get_contract("missing-id", database_path) is None
    assert get_contract("' OR 1=1 --", database_path) is None


def test_saving_existing_id_updates_only_that_contract(tmp_path):
    database_path = tmp_path / "contracts.duckdb"
    initialize_database(database_path)
    original = ContractExtraction(
        document_id="contract-1",
        parties=["Old Party"],
        effective_date=date(2020, 1, 1),
        expiration_date=None,
        expiration_perpetual=True,
    )
    other = original.model_copy(update={"document_id": "contract-2"})
    save_contract(original, database_path)
    save_contract(other, database_path)

    updated = ContractExtraction(
        document_id="contract-1",
        parties=[],
        effective_date=None,
        expiration_date=date(2025, 2, 28),
        expiration_perpetual=False,
    )
    save_contract(updated, database_path)

    with duckdb.connect(str(database_path), read_only=True) as connection:
        assert connection.execute(
            "SELECT * FROM contracts ORDER BY document_id"
        ).fetchall() == [
            (updated.document_id, [], None, updated.expiration_date, False),
            (other.document_id, other.parties, other.effective_date, None, True),
        ]


def test_get_contract_from_missing_database_does_not_create_it(tmp_path):
    database_path = tmp_path / "missing.duckdb"
    assert get_contract("contract-1", database_path) is None
    assert not database_path.exists()
