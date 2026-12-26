from typing import Any, cast

import asyncio
from collections.abc import Awaitable, Callable, Hashable, Iterable, Mapping
from dataclasses import asdict, fields
from functools import cache

from pydantic import TypeAdapter

from ddf.application.context import get_context_value
from ddf.domain.events import Event

from .envelope import EventEnvelope

_EVENT_FIELDS: frozenset[str] = frozenset(field.name for field in fields(Event))


@cache
def _cached_event_adapter(event_cls: Hashable) -> TypeAdapter[Any]:
    return TypeAdapter(cast(Any, event_cls))


def _get_event_type_adapter(event_cls: type[Event]) -> TypeAdapter[Any]:
    return _cached_event_adapter(cast(Hashable, event_cls))


def get_event_payload(event: Event) -> dict[str, Any]:
    """Получает кастомные поля события (полезная нагрузка)."""

    event_dict = asdict(event)
    return {k: v for k, v in event_dict.items() if k not in _EVENT_FIELDS}


def deserialize_event(event_type: str, payload: Mapping[str, Any]) -> Event:
    """Восстанавливает событие из сохранённого состояния."""

    if (event_cls := Event.get_event_class(event_type)) is None:
        raise ValueError(f"Unknown event type: {event_type!r}. Ensure the event module is imported.")

    return _get_event_type_adapter(event_cls).validate_python(payload)


def serialize_event(event: Event) -> dict[str, Any]:
    """Сериализует полное состояние события в валидный JSON."""

    return _get_event_type_adapter(type(event)).dump_python(event, mode="json")


def serialize_event_payload(event: Event) -> dict[str, Any]:
    dumped = serialize_event(event)
    return {k: v for k, v in dumped.items() if k not in _EVENT_FIELDS}


def build_event_envelope(event: Event, *, producer: str) -> EventEnvelope[dict[str, Any]]:
    raw_corr = get_context_value("correlation_id")
    return EventEnvelope(
        event_id=event.event_id,
        event_type=event.event_type,
        version=event.version,
        producer=producer,
        occurred_on=event.occurred_on,
        correlation_id=str(raw_corr) if raw_corr is not None else None,
        payload=serialize_event_payload(event),
    )


async def run_in_parallel[T](
    items: Iterable[T],
    worker: Callable[[T], Awaitable[None]],
    max_concurrent: int | None = None,
) -> None:
    """
    Параллельно выполняет worker для каждого элемента из массива.
    Безопасно работает с генераторами, не сжирая память.
    """

    if not max_concurrent:
        await asyncio.gather(*(worker(item) for item in items), return_exceptions=False)
        return

    semaphore = asyncio.Semaphore(max_concurrent)

    async def _worker_wrapper(item: T) -> None:
        async with semaphore:
            await worker(item)

    await asyncio.gather(*(_worker_wrapper(item) for item in items), return_exceptions=False)


async def run_in_sequence[T](items: Iterable[T], worker: Callable[[T], Awaitable[None]]) -> None:
    """Последовательно выполняет worker для каждого элемента (FIFO)."""

    for item in items:
        await worker(item)
