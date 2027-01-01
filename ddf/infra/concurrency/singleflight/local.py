import asyncio
from contextvars import ContextVar
from functools import partial

from ddf.application.concurrency.singleflight import Operation
from ddf.application.concurrency.singleflight.exceptions import SingleFlightError

from . import metrics

_running: ContextVar[frozenset[object]] = ContextVar("singleflight_tasks", default=frozenset())


class LocalSingleFlight[T]:
    """Объединяет вызовы одного ключа в пределах event loop. Создавайте один экземпляр на приложение."""

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task[T]] = {}
        self._closed = False

    async def run(self, key: str, operation: Operation[T]) -> T:
        """Разделяет результат между участниками. Отмена участника не прерывает общую задачу."""

        if self._closed:
            raise SingleFlightError("SingleFlight is closed")

        task = self._tasks.get(key)
        leader = task is None or task.done()

        if task is None or task.done():
            # Регистрация должна завершиться до запуска даже с eager_task_factory.
            # noinspection PyArgumentList
            task = asyncio.create_task(self._execute(operation), eager_start=False)
            self._tasks[key] = task
            task.add_done_callback(partial(self._discard, key))
        elif task in _running.get():
            raise SingleFlightError("Recursive SingleFlight call")

        metrics.calls.add(1, {"backend": "local", "role": "leader" if leader else "follower"})
        return await asyncio.shield(task)

    @staticmethod
    async def _execute(operation: Operation[T]) -> T:
        token = _running.set(_running.get() | {asyncio.current_task()})

        try:
            return await operation()
        finally:
            _running.reset(token)

    def _discard(self, key: str, task: asyncio.Task[T]) -> None:
        if self._tasks.get(key) is task:
            del self._tasks[key]

        if not task.cancelled():
            task.exception()

    async def aclose(self) -> None:
        """Отменяет незавершённые операции и прекращает приём вызовов."""

        self._closed = True
        tasks = list(self._tasks.values())

        for task in tasks:
            task.cancel()

        await asyncio.gather(*tasks, return_exceptions=True)
