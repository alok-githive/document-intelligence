"""Keep test runs from exporting spans to a real Phoenix project."""

from unittest.mock import Mock

import pytest


@pytest.fixture(autouse=True)
def isolated_tracing(monkeypatch):
    from document_intelligence import tracing

    tracing.setup_tracing.cache_clear()
    monkeypatch.setattr(tracing, "register", Mock())
    yield
    tracing.setup_tracing.cache_clear()
