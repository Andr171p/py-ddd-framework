from typing import Protocol

from collections.abc import Awaitable, Callable

type Operation[T] = Callable[[], Awaitable[T]]


class SingleFlight[T](Protocol):
    """Объединяет одновременно выполняемые операции с одинаковым ключом.

    Первый участник запускает операцию, остальные ожидают её результат.
    После завершения следующий вызов инициирует новое выполнение.
    """

    async def run(self, key: str, operation: Operation[T]) -> T:
        """Выполняет операцию или присоединяется к текущему выполнению."""


__all__ = ["Operation", "SingleFlight"]
