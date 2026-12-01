"""OpenTelemetry instruments for the realtime subsystem.

Instruments are created once at import time via the API-only meter. Without a
configured MeterProvider they are no-ops; with SDK providers they export as-is.
"""

from opentelemetry import metrics

meter = metrics.get_meter("ddf.realtime")

active_connections = meter.create_up_down_counter(
    name="ddf.realtime.connections.active",
    unit="{connection}",
    description="Number of active WebSocket connections",
)

connections_accepted = meter.create_counter(
    name="ddf.realtime.connections.accepted",
    unit="{connection}",
    description="WebSocket connections accepted after admission",
)

connections_rejected = meter.create_counter(
    name="ddf.realtime.connections.rejected",
    unit="{connection}",
    description="WebSocket connections rejected before accept",
)

connections_closed = meter.create_counter(
    name="ddf.realtime.connections.closed",
    unit="{connection}",
    description="WebSocket connections that finished their lifecycle",
)

connection_duration = meter.create_histogram(
    name="ddf.realtime.connection.duration",
    unit="s",
    description="Duration of an accepted WebSocket session",
)

messages_sent = meter.create_counter(
    name="ddf.realtime.messages.sent",
    unit="{message}",
    description="Outbound WebSocket frames successfully sent",
)

messages_received = meter.create_counter(
    name="ddf.realtime.messages.received",
    unit="{message}",
    description="Inbound WebSocket frames accepted for handling",
)

queue_overflows = meter.create_counter(
    name="ddf.realtime.queue.overflows",
    unit="{event}",
    description="Outbound queue overflow events by OverflowPolicy",
)
