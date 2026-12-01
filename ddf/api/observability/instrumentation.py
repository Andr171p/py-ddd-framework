from fastapi import FastAPI

from ddf.infra.observability.runtime import ObservabilityRuntime

DEFAULT_EXCLUDED_URLS = r"/health/(?:live|ready|startup)$"


def instrument_fastapi(
    app: FastAPI,
    *,
    runtime: ObservabilityRuntime | None,
    excluded_urls: str | None = DEFAULT_EXCLUDED_URLS,
) -> None:
    """Attach FastAPI auto-instrumentation when a runtime is present."""

    if runtime is None:
        return

    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    except ImportError as exc:
        raise RuntimeError(
            "FastAPI instrumentation requires the 'observability' extra. "
            "Install with: uv sync --extra observability"
        ) from exc

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=runtime.tracer_provider,
        meter_provider=runtime.meter_provider,
        excluded_urls=excluded_urls,
        exclude_spans=["send", "receive"],
    )


__all__ = ["instrument_fastapi"]
