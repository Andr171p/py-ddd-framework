from typing import Protocol

from datetime import datetime
from uuid import UUID

from .types import State


class StateStore[T](Protocol):
    """Хранилище снимков с атомарной проверкой ревизии для каждого ключа.

    Передавайте revision прочитанного снимка при замене и удалении.
    При ``StateConflictError`` перечитайте состояние и заново проверьте условия операции.
    """

    async def get(self, key: str) -> State[T] | None:
        """Возвращает независимый снимок или None, если ключ отсутствует либо истёк."""

    async def add(self, key: str, value: T, *, expires_at: datetime | None = None) -> State[T]:
        """Создаёт снимок до указанного времени с часовым поясом или бессрочно.

        Занятый ключ вызывает ``StateAlreadyExistsError``, некорректный или прошедший срок - ``ValueError``.
        """

    async def replace(self, key: str, value: T, *, revision: UUID) -> State[T]:
        """Заменить значение, обновить ревизию и сохранить срок действия.

        При отсутствии ключа возникает ``StateNotFoundError``,
        при несовпадении ревизии - ``StateConflictError``.
        """

    async def delete(self, key: str, *, revision: UUID) -> None:
        """Удалить снимок только при совпадении ревизии.

        При отсутствии ключа возникает ``StateNotFoundError``,
        при несовпадении ревизии - ``StateConflictError``.
        """
