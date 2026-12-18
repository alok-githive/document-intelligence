"""Configure Phoenix and provide tracing for synchronous processing functions."""

from functools import cache, wraps

from opentelemetry import trace
from phoenix.otel import register


@cache
def setup_tracing():
    """Configure Phoenix once per Python process and retain its provider."""
    return register(
        project_name="document-intelligence",
        endpoint="http://localhost:6006/v1/traces",
        protocol="http/protobuf",
        auto_instrument=True,
    )


def trace_operation(name):
    """Wrap a synchronous function in a span without configuring tracing on import."""
    def decorator(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            tracer = trace.get_tracer("document-intelligence")
            with tracer.start_as_current_span(
                name,
                attributes={"openinference.span.kind": "CHAIN"},
            ):
                return function(*args, **kwargs)

        return wrapper

    return decorator
