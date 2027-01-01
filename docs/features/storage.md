# Файлы и объектное хранилище

В DIOS Media браузер загружает видео напрямую в хранилище. API проверяет права, создаёт сеанс загрузки и выдаёт временные ссылки. Позже обработчик читает конкретную версию файла. У этих операций разные требования к памяти и надёжности.

| Задача | Что передать в прикладную функцию | Что учитывать |
| --- | --- | --- |
| Записать небольшое изображение | `ObjectStorage.upload` | Для однократного создания по ключу есть `upload_if_absent`. Если ключ занят, метод вернёт `False` |
| Выдать доступ на несколько минут | `ObjectStorage.create_upload_url` или `create_download_url` | Доступ по ссылке сохраняется независимо от сеанса пользователя |
| Обработать видео на сервере | `download_stream`, `download_to` или `local_object` | Путь к файлу потребуется инструментам, которые читают разные участки видео |
| Возобновить загрузку с устройства | `MultipartStorage` | Приложение хранит идентификатор загрузки, владельца и план частей |
| Найти старые версии | `VersionedStorage` | Для удаления конкретной версии нужен её `version_id` |

## Подключить S3

Установите набор зависимостей `s3`. Передайте через окружение `S3_ACCESS_KEY`, `S3_SECRET_KEY` и `S3_BUCKET`. Адрес `S3_ENDPOINT_URL` по умолчанию указывает на `http://localhost:9000`. Для выдачи ссылок нужен адрес, доступный клиенту. Регион и способ адресации задают `S3_REGION` и `S3_ADDRESSING_STYLE` (`path`, `virtual` или `auto`).

Один `S3Client` реализует все три контракта. Создайте его один раз при запуске приложения и закройте при остановке. Вызов `close` асинхронный.

```python
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ddf.infra.s3 import S3Client, S3Config


@asynccontextmanager
async def open_storage() -> AsyncIterator[S3Client]:
    client = S3Client(S3Config())
    try:
        yield client
    finally:
        await client.close()
```

В приложении достаточно запросить один нужный контракт. Например, для скачивания отчёта достаточно `ObjectStorage`. Ключ и версию берите из записи, доступ к которой уже проверен.

```python
from ddf.application.storage import (
    ContentDisposition, ObjectStorage, StoredObjectRef, build_content_disposition,
)


async def report_url(storage: ObjectStorage, ref: StoredObjectRef) -> str:
    return await storage.create_download_url(
        ref.key,
        expires_in=120,
        version_id=ref.version_id,
        content_type="application/pdf",
        content_disposition=build_content_disposition(
            ContentDisposition.ATTACHMENT, "Итоги месяца.pdf"
        ),
    )
```

`ATTACHMENT` предлагает сохранить файл. `INLINE` подходит для просмотра в браузере. Функция удаляет компоненты пути и управляющие символы, формирует запасное имя и вариант в UTF-8. Не пишите подписанные ссылки в журнал запросов.

## Выбрать способ чтения

=== "Небольшой документ"

    `read_bytes` собирает результат в памяти. По умолчанию ограничение составляет 16 МиБ. Если известны размер и контрольная сумма, используйте `read_verified_bytes`.

    ```python
    from ddf.application.storage import ObjectStorage, StoredObjectRef, read_verified_bytes


    async def read_manifest(storage: ObjectStorage, ref: StoredObjectRef) -> bytes:
        return await read_verified_bytes(ref, storage=storage, max_bytes=512 * 1024)
    ```

    `StoredObjectRef` содержит ключ и необязательные `version_id`, `size_bytes`, `sha256`. Для последнего поля укажите 64 шестнадцатеричных символа. Значение берите из доверенного описания объекта. Если размер известен, он становится дополнительным строгим пределом.

    Превышение лимита вызывает `ObjectSizeLimitError`. Пустое содержимое, меньший размер или несовпадение суммы вызывают `StoredObjectConflictError` из `ddf.application.storage.verification`. Отклоните повреждённый документ до разбора. Слепой повтор чтения той же версии вряд ли исправит содержимое.

=== "Большой поток"

    ```python
    from contextlib import aclosing
    from ddf.application.storage import ObjectStorage, StoredObjectRef


    async def first_bytes(storage: ObjectStorage, ref: StoredObjectRef) -> bytes:
        stream = storage.download_stream(ref.key, version_id=ref.version_id)
        async with aclosing(stream):
            chunk = await anext(stream, b"")
            return chunk[:32]
    ```

    Даже если нужен только заголовок, читается первый блок. `aclosing` закрывает поток при раннем выходе. Для передачи данных дальше используйте `async for chunk in stream`. На запись доступны `upload_stream` для асинхронного источника и `upload_file` для локального пути.

=== "Временный файл"

    ```python
    from collections.abc import Awaitable, Callable
    from pathlib import Path
    from ddf.application.storage import ObjectStorage, StoredObjectRef, local_object


    async def inspect_audio(
        storage: ObjectStorage,
        ref: StoredObjectRef,
        probe: Callable[[Path], Awaitable[float]],
    ) -> float:
        async with local_object(
            storage, ref.key, version_id=ref.version_id, max_bytes=512 * 1024**2
        ) as path:
            return await probe(path)
    ```

    `local_object` удаляет временный каталог при выходе. Дождитесь внешнего процесса до выхода из блока. Оцените свободное место с учётом числа параллельных задач. Если файл должен остаться на диске, вызовите `download_to`. При прерывании скачивания там может остаться неполная копия.

## Загрузить запись по частям

Для небольшого файла достаточно `create_upload_url`. В S3 это подписанный запрос `PUT`, клиенту нужно передать согласованный `Content-Type`. Затем API проверяет результат через `get_metadata`. Если при обрыве связи терять всю передачу слишком дорого, выберите загрузку по частям.

В `dio.media.srv/src/application/uploads/commands.py` функция `initialize_multipart_upload` создаёт загрузку по временному ключу. Сервис явно обрабатывает случай, когда созданную загрузку не удалось закрепить за сеансом.

```mermaid
sequenceDiagram
    participant C as Браузер
    participant A as API
    participant S as Хранилище
    C->>A: Начать загрузку
    A->>S: create_multipart_upload
    S-->>A: upload_id
    A->>A: Сохранить владельца, ключ и upload_id
    loop Для каждой части
        C->>A: Получить ссылку
        A-->>C: Временный URL части
        C->>S: PUT части
    end
    C->>A: Завершить
    A->>S: list_multipart_parts
    A->>A: Сверить номера и размеры с планом
    A->>S: complete_multipart_upload
    S-->>A: etag и version_id
```

После обрыва запросите `list_multipart_parts` и выдайте новые ссылки через `create_upload_part_url` только на недостающие или неверные части. Перед завершением проверьте владельца сеанса и зафиксированный при старте план загрузки. Номера начинаются с единицы.

```python
from ddf.application.storage import CompletedMultipartUpload, MultipartPart, MultipartStorage


async def finish_upload(
    storage: MultipartStorage,
    key: str,
    upload_id: str,
    sizes: tuple[int, ...],
) -> CompletedMultipartUpload:
    uploaded = await storage.list_multipart_parts(key, upload_id)
    ordered = sorted(uploaded, key=lambda part: part.part_number)
    actual = [(part.part_number, part.size_bytes) for part in ordered]
    if not sizes or actual != list(enumerate(sizes, start=1)):
        raise ValueError("Загружены не все части или изменился размер")
    return await storage.complete_multipart_upload(
        key, upload_id, [MultipartPart(p.part_number, p.etag) for p in ordered]
    )
```

`etag` из ответа каждой части нужен для сборки. Для проверки SHA-256 всего объекта используйте отдельно рассчитанную сумму.

!!! warning "Сбой между S3 и PostgreSQL"

    Откат SQL-транзакции не удалит уже загруженные части. Если загрузку отменили, вызовите `abort_multipart_upload`. Для периодической уборки переберите `list_multipart_uploads(prefix=...)` через `async for`, сверяя время начала и активные сеансы. При потере ответа на завершение сначала проверьте наличие готового объекта по уникальному ключу. Повторный запуск новой загрузки может создать лишнюю версию.

## Версии и удаление

Если ключ переиспользуется, между получением метаданных и обработкой содержимое может поменяться. Сохраните `version_id` из `CompletedMultipartUpload` или `ObjectMeta` вместе с ключом. Передайте его в чтение и генерацию ссылки. Если хранилище не возвращает версии, выдавайте новый ключ каждому объекту.

Метод `list_object_versions(prefix=...)` выдаёт `ObjectVersion` с полями `key`, `version_id` и `is_delete_marker`. Отметка удаления сама является записью истории. При очистке учитывайте её отдельно и проверяйте точное совпадение ключа, так как префикс может охватывать соседние файлы. Удаление конкретной версии выполняется через `delete(key, version_id=...)`.
