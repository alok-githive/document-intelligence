.PHONY: dev phoenix

dev:
	PYTHONPATH=src uv run --no-sync uvicorn document_intelligence.api:app --reload

phoenix:
	uvx --python 3.12 arize-phoenix serve
