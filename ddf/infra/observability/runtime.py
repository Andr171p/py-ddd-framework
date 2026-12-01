from typing import Protocol


class _Shutdownable(Protocol):
    def shutdown(self) -> None: ...


class ObservabilityRuntime:
    """Owns configured OpenTelemetry providers for the process lifetime."""

    def __init__(self, tracer_provider: _Shutdownable, meter_provider: _Shutdownable) -> None:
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
