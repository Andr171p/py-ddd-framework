"""OpenTelemetry instruments for rate limiting decisions."""

from opentelemetry import metrics

meter = metrics.get_meter("ddf.rate_limit")

decisions = meter.create_counter(
    name="ddf.rate_limit.decisions",
    unit="{decision}",
    description="Rate limit allow/reject decisions",
)

decision_duration = meter.create_histogram(
    name="ddf.rate_limit.decision.duration",
    unit="s",
    description="Time spent evaluating a rate limit decision",
)
