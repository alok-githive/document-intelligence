"""Store extracted contract records in DuckDB."""

from pathlib import Path

import duckdb

from .schemas import ContractExtraction

DEFAULT_DATABASE_PATH = Path("data/processed/contracts.duckdb")


def initialize_database(database_path: str | Path = DEFAULT_DATABASE_PATH) -> None:
    """Create the database folder and contracts table if needed."""
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with duckdb.connect(str(path)) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS contracts (
                document_id VARCHAR PRIMARY KEY,
                parties VARCHAR[] NOT NULL,
                effective_date DATE,
                expiration_date DATE,
                expiration_perpetual BOOLEAN NOT NULL
            )
        """)


def save_contract(
    result: ContractExtraction,
    database_path: str | Path = DEFAULT_DATABASE_PATH,
) -> None:
    """Insert a contract, or update its fields if its document ID exists."""
    with duckdb.connect(str(database_path)) as connection:
        connection.execute(
            """
            INSERT INTO contracts (
                document_id, parties, effective_date, expiration_date, expiration_perpetual
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (document_id) DO UPDATE SET
                parties = EXCLUDED.parties,
                effective_date = EXCLUDED.effective_date,
                expiration_date = EXCLUDED.expiration_date,
                expiration_perpetual = EXCLUDED.expiration_perpetual
            """,
            [
                result.document_id,
                result.parties,
                result.effective_date,
                result.expiration_date,
                result.expiration_perpetual,
            ],
        )


def get_contract(
    document_id: str,
    database_path: str | Path = DEFAULT_DATABASE_PATH,
) -> ContractExtraction | None:
    """Return a saved contract, or None when the database or record is absent."""
    path = Path(database_path)
    if not path.is_file():
        return None

    with duckdb.connect(str(path)) as connection:
        row = connection.execute(
            """
            SELECT document_id, parties, effective_date, expiration_date, expiration_perpetual
            FROM contracts
            WHERE document_id = ?
            """,
            [document_id],
        ).fetchone()

    if row is None:
        return None
    return ContractExtraction(
        document_id=row[0],
        parties=row[1],
        effective_date=row[2],
        expiration_date=row[3],
        expiration_perpetual=row[4],
    )
