from typing import Protocol

from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ObjectVersion:
    key: str
    version_id: str
    is_delete_marker: bool = False


class VersionedStorage(Protocol):
    async def list_object_versions(self, *, prefix: str) -> AsyncIterator[ObjectVersion]: ...

    async def delete(self, storage_key: str, *, version_id: str | None = None) -> None: ...


__all__ = ["ObjectVersion", "VersionedStorage"]
