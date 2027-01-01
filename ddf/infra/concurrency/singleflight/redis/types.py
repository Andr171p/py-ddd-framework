from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class FlightStatus(StrEnum):
    PENDING = "pending"
    LOST = "lost"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"


@dataclass(frozen=True, slots=True)
class Flight:
    id: UUID
    leader: bool


@dataclass(frozen=True, slots=True)
class Result:
    status: FlightStatus
    value: bytes = b""
