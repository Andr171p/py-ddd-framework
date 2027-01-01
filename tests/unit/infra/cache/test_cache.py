import asyncio
from unittest.mock import patch

import pytest

from ddf.infra.cache import InMemoryCache
from ddf.infra.cache.redis import serializers
from ddf.infra.cache.redis.serializers.msgpack import MsgpackSerializer as LegacyMsgpack
from ddf.infra.cache.redis.serializers.orjson import OrJsonSerializer as LegacyJson
from ddf.infra.cache.redis.serializers.protocol import Serializer as LegacySerializer
from ddf.infra.serialization import MsgpackSerializer, OrJsonSerializer, Serializer


@pytest.mark.parametrize("method", ["exists", "get", "pop"])
async def test_expiration_without_cleanup_task(method):
    cache = InMemoryCache[int](ttl=30)
    with patch("ddf.infra.cache.in_memory.time") as clock:
        clock.monotonic.return_value = 10
        await cache.set("key", 0, ttl=5)
        clock.monotonic.return_value = 14
        assert await cache.exists("key")
        assert await cache.get("key") == 0
        clock.monotonic.return_value = 15
        result = await getattr(cache, method)("key")
        assert result is (False if method == "exists" else None)
        assert "key" not in cache.storage


async def test_stored_none_is_present():
    cache = InMemoryCache[None]()
    await cache.set("key", None)
    assert await cache.exists("key")
    await cache.delete("key")
    assert not await cache.exists("key")


async def test_pop_has_one_winner():
    cache = InMemoryCache[str]()
    await cache.set("key", "value")
    results = await asyncio.gather(*(cache.pop("key") for _ in range(10)))
    assert results.count("value") == 1
    assert not await cache.exists("key")


def test_legacy_imports_reference_shared_serializers():
    assert serializers.Serializer is LegacySerializer is Serializer
    assert serializers.OrJsonSerializer is LegacyJson is OrJsonSerializer
    assert serializers.MsgpackSerializer is LegacyMsgpack is MsgpackSerializer
