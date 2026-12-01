from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.trace import TracerProvider


class ObservabilityRuntime:
    """Owns configured OpenTelemetry providers for the process lifetime."""

    def __init__(self, tracer_provider: TracerProvider, meter_provider: MeterProvider) -> None:
        self.tracer_provider = tracer_provider
        self.meter_provider = meter_provider

        self._closed = False

    def shutdown(self) -> None:
        if self._closed:
            return

        self._closed = True

        try:
            self.tracer_provider.shutdown()
        finally:
            self.meter_provider.shutdown()
