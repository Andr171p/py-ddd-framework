import asyncio
from copy import deepcopy
from datetime import UTC, datetime
from uuid import UUID, uuid4

from ddf.application.state import State
from ddf.application.state.exceptions import StateAlreadyExistsError, StateConflictError, StateNotFoundError


class InMemoryStateStore[T]:
    """Реализация работает в рамках одного event loop. Значения должны поддерживать deepcopy."""

    def __init__(self) -> None:
        self._states: dict[str, State[T]] = {}
        self._timers: dict[str, asyncio.TimerHandle] = {}

    def _remove(self, key: str) -> None:
        self._states.pop(key, None)
        if timer := self._timers.pop(key, None):
            timer.cancel()

    def _active(self, key: str) -> State[T] | None:
        state = self._states.get(key)

        if state and state.expires_at is not None and state.expires_at <= datetime.now(UTC):
            self._remove(key)
            return None

        return state

    def _check(self, key: str, revision: UUID) -> State[T]:
        if (state := self._active(key)) is None:
            raise StateNotFoundError()

        if state.revision != revision:
            raise StateConflictError()

        return state

    async def get(self, key: str) -> State[T] | None:
        return deepcopy(self._active(key))

    async def add(self, key: str, value: T, *, expires_at: datetime | None = None) -> State[T]:
        if self._active(key) is not None:
            raise StateAlreadyExistsError()

        state = State(value=value, revision=uuid4(), expires_at=expires_at)
        saved = deepcopy(state)

        if expires_at is not None:
            if expires_at.utcoffset() is None or expires_at <= (now := datetime.now(UTC)):
                raise ValueError("expires_at must be timezone-aware and in the future")

            self._timers[key] = asyncio.get_running_loop().call_later(
                (expires_at - now).total_seconds(), self._remove, key
            )

        self._states[key] = saved
        return state

    async def replace(self, key: str, value: T, *, revision: UUID) -> State[T]:
        current = self._check(key, revision)
        state = State(value=value, revision=uuid4(), expires_at=current.expires_at)
        self._states[key] = deepcopy(state)
        return state

    async def delete(self, key: str, *, revision: UUID) -> None:
        self._check(key, revision)
        self._remove(key)
