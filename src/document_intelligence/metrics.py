"""Collect and save model usage separately from extracted contract fields."""

from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from openai.types.responses import Response
from pydantic import BaseModel, Field

DEFAULT_METRICS_PATH = Path("data/processed/metrics.jsonl")
_write_lock = Lock()


class ExtractionMetrics(BaseModel):
    """Usage reported for one model response; unavailable counts remain null."""

    document_id: str
    response_id: str
    model: str
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def collect_metrics(document_id: str, response: Response) -> ExtractionMetrics:
    """Read token counts from the response without another model request."""
    usage = response.usage
    return ExtractionMetrics(
        document_id=document_id,
        response_id=response.id,
        model=response.model,
        input_tokens=usage.input_tokens if usage is not None else None,
        output_tokens=usage.output_tokens if usage is not None else None,
        total_tokens=usage.total_tokens if usage is not None else None,
    )


def save_metrics(
    metrics: ExtractionMetrics,
    output_path: str | Path = DEFAULT_METRICS_PATH,
) -> None:
    """Append one UTF-8 JSON line, preserving records from earlier requests."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _write_lock:
        with path.open("a", encoding="utf-8") as file:
            file.write(metrics.model_dump_json() + "\n")
