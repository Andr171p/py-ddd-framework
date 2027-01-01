from hashlib import sha256
from importlib.resources import files
from math import ceil
from uuid import UUID, uuid4

from redis.asyncio import Redis

from .config import SingleFlightConfig
from .types import Flight, FlightStatus, Result

_SCRIPTS = files(__package__).joinpath("scripts")

_JOIN_LUA = _SCRIPTS.joinpath("join.lua").read_text(encoding="utf-8")
_RENEW_LUA = _SCRIPTS.joinpath("renew.lua").read_text(encoding="utf-8")
_PUBLISH_LUA = _SCRIPTS.joinpath("publish.lua").read_text(encoding="utf-8")
_INSPECT_LUA = _SCRIPTS.joinpath("inspect.lua").read_text(encoding="utf-8")


class RedisCoordination:
    """Атомарные операции над ключами одного слота Redis."""

    def __init__(self, redis: Redis, namespace: str, config: SingleFlightConfig, *, notify: bool) -> None:
        if not namespace.strip() or "{" in namespace or "}" in namespace:
            raise ValueError("namespace must be nonempty and contain no braces")

        self._prefix = f"ddf:sf:{namespace}"
        self.channel = f"{self._prefix}:completed" if notify else ""

        self._lease_ms = ceil(config.lease_ttl.total_seconds() * 1000)
        self._result_ms = ceil(config.result_ttl.total_seconds() * 1000)

        self._join = redis.register_script(_JOIN_LUA)
        self._renew = redis.register_script(_RENEW_LUA)
        self._publish = redis.register_script(_PUBLISH_LUA)
        self._inspect = redis.register_script(_INSPECT_LUA)

    def key(self, key: str) -> str:
        digest = sha256(key.encode()).hexdigest()
        return f"{self._prefix}:{{{digest}}}"

    async def join(self, key: str) -> Flight:
        candidate = uuid4()
        _, raw = await self._join(keys=[f"{key}:active"], args=[candidate.bytes, self._lease_ms])

        flight_id = UUID(bytes=raw)
        return Flight(flight_id, candidate == flight_id)

    async def renew(self, key: str, flight_id: UUID) -> bool:
        return bool(await self._renew(keys=[f"{key}:active"], args=[flight_id.bytes, self._lease_ms]))

    async def publish(self, key: str, flight_id: UUID, result: Result) -> bool:
        return bool(
            await self._publish(
                keys=[f"{key}:active", f"{key}:result:{flight_id.hex}"],
                args=[flight_id.bytes, result.status.value, result.value, self._result_ms, self.channel],
            )
        )

    async def inspect(self, key: str, flight_id: UUID) -> Result:
        reply = await self._inspect(
            keys=[f"{key}:active", f"{key}:result:{flight_id.hex}"],
            args=[flight_id.bytes],
        )

        match reply[0]:
            case 0:
                return Result(FlightStatus.PENDING)
            case -1:
                return Result(FlightStatus.LOST)
            case 1:
                return Result(FlightStatus(reply[1].decode()), reply[2])
            case _:
                raise RuntimeError("Unexpected SingleFlight response")
