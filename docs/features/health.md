# Готовность сервиса к работе

В DIOS Media обработчик загрузки зависит от PostgreSQL и S3. Во время сбоя S3 процесс ещё может отвечать, но новая загрузка не завершится. Если перезапускать все процессы из-за недоступного хранилища, к сбою добавится одновременное восстановление пулов соединений.

`create_health_router` разделяет три вопроса. Маршруты скрыты из схемы OpenAPI. Успех возвращает HTTP 200 и `{"status":"up"}`, отказ — HTTP 503 и `{"status":"down"}`.

| Путь | Что проверяет | Как использовать |
|---|---|---|
| `/health/live` | Процесс ответил на HTTP-запрос | Проверка жизнеспособности без обращений к зависимостям |
| `/health/startup` | Вызван `mark_started()` | Дождаться инициализации |
| `/health/ready` | Запуск завершён, остановка не началась и все проверки прошли | Решить, направлять ли на процесс новые запросы |

## Подключение FastAPI

Вариант по мотивам `dio.media.srv/src/api/health.py`. Там база проверяется запросом `SELECT 1`, хранилище — операцией `head_bucket`. Ниже показан сервис, которому для работы достаточно базы.

```python
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from ddf.api.health import HealthCheck, HealthState, create_health_router


def create_app(engine: AsyncEngine) -> FastAPI:
    state = HealthState()

    async def check_database() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        state.mark_started()
        try:
            yield
        finally:
            state.begin_shutdown()
            await engine.dispose()

    app = FastAPI(lifespan=lifespan)
    checks = [HealthCheck("postgres", check_database, timeout=0.5)]
    app.include_router(create_health_router(checks, state))
    return app
```

Если запуск включает прогрев, вызывайте `mark_started()` после него. Чтобы вывести процесс из балансировки заранее, вызовите `begin_shutdown()` до прекращения приёма соединений. Один вызов в конце `lifespan` не даёт балансировщику времени заметить смену состояния.

## Почему проверка показывает неожиданный результат

`HealthCheck.probe` — асинхронная функция без аргументов. Успехом считается обычное завершение, даже если функция вернула `False`. При недоступности зависимости нужно выбросить исключение. У каждой проверки свой таймаут в секундах, по умолчанию одна секунда.

`await check_health(checks)` из `ddf.infra.health` запускает проверки параллельно и возвращает кортеж результатов с полями `name`, `status` и `duration`. Это удобно для внутренней диагностики. Маршрут готовности отдаёт только сводный результат. Пока `state.ready` ложен, он вообще не вызывает зависимости.

Проверяйте только обязательные зависимости. Если при отказе Redis каталог читает данные из PostgreSQL, обязательная проверка Redis выведет из балансировки работающие реплики. Наблюдайте за таким сбоем через [метрики и журналы](observability.md).
