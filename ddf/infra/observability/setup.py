from typing import TYPE_CHECKING

import os
from contextlib import ExitStack
from uuid import uuid4

from opentelemetry import metrics, trace

from .config import ObservabilityConfig
from .runtime import ObservabilityRuntime

if TYPE_CHECKING:
    from opentelemetry.sdk.resources import Resource

_configured = False

_MISSING_EXTRA = (
    "Observability requires the 'observability' extra "
    "(opentelemetry-sdk, exporters, instrumentations). "
    "Install with: uv sync --extra observability"
)


def configure_observability(config: ObservabilityConfig) -> ObservabilityRuntime | None:
    """Configure global OTel providers when enabled.

    Returns ``None`` when observability is disabled. Raises when enabled but the
    optional ``observability`` extra is not installed.
    """

    global _configured  # noqa: PLW0603

    if not config.enabled:
        return None

    if os.getenv("OTEL_SDK_DISABLED", "").lower() == "true":
        return None

    if _configured:
        raise RuntimeError("Observability is already configured")

    try:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError as exc:
        raise RuntimeError(_MISSING_EXTRA) from exc

    resource = _create_resource()

    with ExitStack() as stack:
        tracer_provider = TracerProvider(resource=resource, shutdown_on_exit=False)
        stack.callback(tracer_provider.shutdown)

        tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))

        meter_provider = MeterProvider(
            resource=resource,
            metric_readers=[PeriodicExportingMetricReader(OTLPMetricExporter())],
            shutdown_on_exit=False,
        )
        stack.callback(meter_provider.shutdown)

        trace.set_tracer_provider(tracer_provider)
        metrics.set_meter_provider(meter_provider)

        if (
            trace.get_tracer_provider() is not tracer_provider
            or metrics.get_meter_provider() is not meter_provider
        ):
            raise RuntimeError("OpenTelemetry providers are already configured")

        runtime = ObservabilityRuntime(tracer_provider=tracer_provider, meter_provider=meter_provider)

        _configured = True
        stack.pop_all()

    return runtime


def _create_resource() -> Resource:
    from opentelemetry.sdk.resources import Resource

    resource = Resource.create()
    service_name = resource.attributes.get("service.name")

    if (
        not isinstance(service_name, str)
        or not service_name.strip()
        or service_name.startswith("unknown_service")
    ):
        raise ValueError("OTEL_SERVICE_NAME must be configured")

    if not resource.attributes.get("service.instance.id"):
        resource = resource.merge(Resource({"service.instance.id": str(uuid4())}))

    return resource
