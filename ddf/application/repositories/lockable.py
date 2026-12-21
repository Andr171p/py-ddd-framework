from typing import Protocol

from uuid import UUID

from ddf.domain.models import Entity


class LockableRepository[EntityT: Entity](Protocol):
    async def read_for_update(self, uid: UUID, *, skip_locked: bool = False) -> EntityT | None: ...

    async def read_for_share(self, uid: UUID) -> EntityT | None: ...
