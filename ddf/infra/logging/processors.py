from typing import Any

from collections.abc import MutableMapping

from opentelemetry import trace


def add_trace_context(
    logger: Any,
    method_name: str,
    event_dict: MutableMapping[str, Any],
) -> MutableMapping[str, Any]:
    context = trace.get_current_span().get_span_context()

    if context.is_valid:
        event_dict["trace_id"] = f"{context.trace_id:032x}"
        event_dict["span_id"] = f"{context.span_id:016x}"
        event_dict["trace_sampled"] = context.trace_flags.sampled

    return event_dict
