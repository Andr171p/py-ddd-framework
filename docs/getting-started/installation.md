# Установка

Нужен **Python 3.14 или новее**. DDF использует `uuid.uuid7` и синтаксис обобщений `class Cache[T]`. Имя пакета в зависимостях — `py-ddd-framework`, в коде — `ddf`. Для примеров понадобится [uv](https://docs.astral.sh/uv/).

## Подключить к сервису

Запустите команды из каталога приложения, где находится `pyproject.toml`. Для отдельной песочницы сначала выполните `uv init --python 3.14 ddf-demo` и `cd ddf-demo`.

=== "Из Git"

    ```shell
    uv add "py-ddd-framework @ git+https://github.com/Andr171p/py-ddd-framework.git"
    ```

    При выборе зависимостей uv фиксирует конкретный коммит в `uv.lock`. Добавьте этот файл в репозиторий сервиса. В CI используйте `uv sync --locked`, чтобы случайное изменение ветки не поменяло состав сборки.

=== "Из соседней рабочей копии"

    ```shell
    uv add --editable ../py-ddd-framework
    ```

    Удобно, если вы меняете DDF и сразу проверяете правку в сервисе. Путь должен существовать на каждой машине, которая собирает проект. Перед передачей изменений команде верните доступный всем источник зависимости.

Проверьте окружение.

```shell
uv run python -c "from ddf.domain.models import Entity; print(Entity().id.version)"
```

Ожидаемый результат — `7`. Этого набора достаточно для [первого сценария](quickstart.md).

## Выбрать интеграции

Базовая установка включает FastAPI, Pydantic, клиент Redis, orjson, MessagePack, PyJWT и API OpenTelemetry. Дополнительные наборы зависимостей выбирайте по коду, который будет импортировать сервис.

| Дополнение | Когда подключать |
|---|---|
| `sqlalchemy` | Асинхронный PostgreSQL через SQLAlchemy 2 и asyncpg, включая реализации репозиториев и outbox |
| `s3` | Работа с объектным хранилищем через aiobotocore |
| `redis` | Обмен сообщениями через FastStream и Redis. Для `RedisCache`, `RedisStateStore` и `RedisSingleFlight` хватает базовой установки |
| `rabbit` | Обмен сообщениями через FastStream и RabbitMQ |
| `mongo` | [Документы MongoDB](../features/mongo.md) через PyMongo |
| `ai` | Только сторонние библиотеки OpenAI и Markdown. [Модуль маршрутизации удалён](../features/ai-routing.md) |
| `observability` | Сервис сам настраивает SDK OpenTelemetry, экспорт через OTLP и инструментирование FastAPI |

Например, для сервиса загрузки файлов с PostgreSQL, S3 и очередью RabbitMQ запись в `pyproject.toml` выглядит так. Сохраните остальные зависимости проекта.

```toml
[project]
dependencies = [
    "py-ddd-framework[sqlalchemy,s3,rabbit,observability]",
]

[tool.uv.sources]
py-ddd-framework = { git = "https://github.com/Andr171p/py-ddd-framework.git" }
```

После редактирования выполните `uv sync` и проверьте изменения в `uv.lock`. Подключение дополнений устанавливает клиентские библиотеки. Адреса серверов, учётные данные, таблицы и миграции задаёт сервис.

## Разрабатывать сам DDF

В корне **репозитория DDF** находятся группы `dev`, `test` и `docs`. В отличие от дополнений пакета, эти группы нужны разработчикам библиотеки.

```shell
uv sync --all-groups --all-extras
uv run --all-groups --all-extras pytest tests/unit
```

Для локального просмотра сайта и проверки внутренних ссылок достаточно группы `docs`.

```shell
uv run --group docs mkdocs serve
```

Остановите сервер и соберите статический сайт. Флаг `--strict` останавливает сборку при предупреждениях MkDocs.

```shell
uv run --group docs mkdocs build --strict
```
