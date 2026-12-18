.PHONY: dev

dev:
	PYTHONPATH=src uv run --no-sync uvicorn document_intelligence.api:app --reload
