from typing import Any

from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, PositiveInt
from pydantic.alias_generators import to_camel


class EventEnvelope[T = dict[str, Any]](BaseModel):
    """Единый вид 'конверт' всех публичных событий."""

    model_config = ConfigDict(frozen=True, populate_by_name=True, alias_generator=to_camel)

    event_id: UUID
    event_type: str
    version: PositiveInt = 1
    producer: str
    occurred_on: AwareDatetime
    correlation_id: str | None = None
    payload: T
