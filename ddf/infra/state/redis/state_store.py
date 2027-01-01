from datetime import datetime
from importlib.resources import files
from math import ceil
from uuid import UUID, uuid4

from redis.asyncio import Redis

from ddf.application.state import State
from ddf.application.state.exceptions import StateAlreadyExistsError, StateConflictError, StateNotFoundError
from ddf.infra.serialization import Serializer

_SCRIPTS = files(__package__).joinpath("scripts")

_ADD_LUA = _SCRIPTS.joinpath("add.lua").read_text(encoding="utf-8")
_REPLACE_LUA = _SCRIPTS.joinpath("replace.lua").read_text(encoding="utf-8")
_DELETE_LUA = _SCRIPTS.joinpath("delete.lua").read_text(encoding="utf-8")


def _expiration(raw: bytes) -> datetime | None:
    return datetime.fromisoformat(raw.decode()) if raw else None


def _check_revision(status: int) -> None:
    if status == 0:
        raise StateNotFoundError()
    if status == -1:
        raise StateConflictError()
    if status != 1:
        raise RuntimeError("Unexpected state result")


class RedisStateStore[T]:
    """Redis реализация ``StateStore`` с атомарной проверкой ревизий. Требует decode_responses=False."""

    def __init__(self, redis: Redis, serializer: Serializer[T]) -> None:
        self._redis = redis
        self._serializer = serializer

        self._add_script = redis.register_script(_ADD_LUA)
        self._replace_script = redis.register_script(_REPLACE_LUA)
        self._delete_script = redis.register_script(_DELETE_LUA)

    async def get(self, key: str) -> State[T] | None:
        revision, raw, expires_at = await self._redis.hmget(key, ["revision", "value", "expires_at"])

        if revision is None and raw is None and expires_at is None:
            return None

        if not isinstance(revision, bytes) or not isinstance(raw, bytes) or not isinstance(expires_at, bytes):
            raise ValueError("Expected a complete binary state record (decode_responses=False)")

        return State(
            value=self._serializer.loads(raw),
            revision=UUID(bytes=revision),
            expires_at=_expiration(expires_at),
        )

    async def add(self, key: str, value: T, *, expires_at: datetime | None = None) -> State[T]:
        revision = uuid4()

        if expires_at is not None and expires_at.utcoffset() is None:
            raise ValueError("expires_at must be timezone-aware")

        deadline = ceil(expires_at.timestamp() * 1000) if expires_at else ""
        result = await self._add_script(
            keys=[key],
            args=[
                revision.bytes,
                self._serializer.dumps(value),
                expires_at.isoformat() if expires_at else "",
                deadline,
            ],
        )

        if result == 0:
            raise StateAlreadyExistsError()
        if result == -1:
            raise ValueError("expires_at must be in the future")

        return State(value=value, revision=revision, expires_at=expires_at)

    async def replace(self, key: str, value: T, *, revision: UUID) -> State[T]:
        new_revision = uuid4()

        result = await self._replace_script(
            keys=[key],
            args=[revision.bytes, new_revision.bytes, self._serializer.dumps(value)],
        )
        _check_revision(result[0])

        return State(value=value, revision=new_revision, expires_at=_expiration(result[1]))

    async def delete(self, key: str, *, revision: UUID) -> None:
        result = await self._delete_script(keys=[key], args=[revision.bytes])
        _check_revision(result)
