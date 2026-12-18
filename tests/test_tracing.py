"""Check tracing locally using in-memory spans and mocked registration."""

import inspect

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from document_intelligence import tracing


@pytest.fixture
def recorded_spans(monkeypatch):
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(tracing.trace, "get_tracer", provider.get_tracer)
    yield exporter
    provider.shutdown()


def test_setup_reuses_provider():
    first = tracing.setup_tracing()
    assert tracing.setup_tracing() is first
    tracing.register.assert_called_once_with(
        project_name="document-intelligence",
        endpoint="http://localhost:6006/v1/traces",
        protocol="http/protobuf",
        auto_instrument=True,
    )


def test_decorator_preserves_result_signature_and_nested_context(recorded_spans):
    def original(document_id, *, suffix="-result"):
        """Example processing operation."""
        tracer = tracing.trace.get_tracer("nested-test")
        with tracer.start_as_current_span("model-call"):
            return document_id + suffix

    wrapped = tracing.trace_operation("extract_contract")(original)
    assert wrapped("contract-1", suffix="-done") == "contract-1-done"
    assert inspect.signature(wrapped) == inspect.signature(original)
    assert wrapped.__name__ == original.__name__
    assert wrapped.__doc__ == original.__doc__

    spans = {span.name: span for span in recorded_spans.get_finished_spans()}
    parent = spans["extract_contract"]
    child = spans["model-call"]
    assert child.parent.span_id == parent.context.span_id
    assert child.context.trace_id == parent.context.trace_id
    assert parent.attributes["openinference.span.kind"] == "CHAIN"
    assert parent.end_time >= parent.start_time


def test_raised_exception_is_preserved_and_recorded(recorded_spans):
    @tracing.trace_operation("failing-operation")
    def fail():
        raise ValueError("bad document")

    with pytest.raises(ValueError, match="bad document"):
        fail()

    span, = recorded_spans.get_finished_spans()
    assert span.status.status_code == StatusCode.ERROR
    assert any(event.name == "exception" for event in span.events)
