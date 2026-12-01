"""OpenTelemetry instruments for the transactional outbox."""

from opentelemetry import metrics
from opentelemetry.metrics import CallbackOptions, Observation

meter = metrics.get_meter("ddf.outbox")

events_published = meter.create_counter(
    name="ddf.outbox.events.published",
    unit="{event}",
    description="Outbox events successfully published",
)

publish_failures = meter.create_counter(
    name="ddf.outbox.publish.failures",
    unit="{event}",
    description="Outbox events that reached terminal failure",
)

publish_retries = meter.create_counter(
    name="ddf.outbox.publish.retries",
    unit="{event}",
    description="Outbox publish attempts scheduled for retry",
)

batch_size = meter.create_histogram(
    name="ddf.outbox.batch.size",
    unit="{event}",
    description="Number of events acquired in one processor batch",
)

batch_duration = meter.create_histogram(
    name="ddf.outbox.batch.duration",
    unit="s",
    description="Wall time of one OutboxProcessor.process() call",
)

# Process-local backlog snapshot. Workers / diagnostic loops write values;
# ObservableGauge callbacks only read — never touch the repository.
_pending = 0
_oldest_age_seconds = 0.0


def record_backlog(*, pending: int | None = None, oldest_age_seconds: float | None = None) -> None:
    """Update the snapshot observed by backlog gauges."""

    global _pending, _oldest_age_seconds  # noqa: PLW0603

    if pending is not None:
        if pending < 0:
            raise ValueError("pending must be non-negative")
        _pending = pending

    if oldest_age_seconds is not None:
        if oldest_age_seconds < 0:
            raise ValueError("oldest_age_seconds must be non-negative")
        _oldest_age_seconds = oldest_age_seconds


def _observe_pending(_: CallbackOptions) -> list[Observation]:
    return [Observation(_pending)]


def _observe_oldest_age(_: CallbackOptions) -> list[Observation]:
    return [Observation(_oldest_age_seconds)]


events_pending = meter.create_observable_gauge(
    name="ddf.outbox.events.pending",
    callbacks=[_observe_pending],
    unit="{event}",
    description="Snapshot of unpublished outbox events (process-local)",
)

oldest_event_age = meter.create_observable_gauge(
    name="ddf.outbox.oldest_event.age",
    callbacks=[_observe_oldest_age],
    unit="s",
    description="Age of the oldest pending outbox event (process-local snapshot)",
)
