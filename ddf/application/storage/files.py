from collections.abc import AsyncIterator
from contextlib import aclosing, asynccontextmanager
from pathlib import Path, PurePosixPath

from anyio import TemporaryDirectory, open_file

from .object_storage import ObjectStorage


class ObjectSizeLimitError(ValueError):
    pass


async def download_to(
    storage: ObjectStorage,
    storage_key: str,
    target: Path,
    *,
    version_id: str | None = None,
    max_bytes: int | None = None,
) -> int:
    """Скачивает объект в локальный файл без загрузки в память.

    Возвращает количество записанных байт.
    """

    size = 0

    stream = storage.download_stream(storage_key, version_id=version_id)

    async with aclosing(stream), await open_file(target, "wb") as file:
        async for chunk in stream:
            size += len(chunk)

            if max_bytes is not None and size > max_bytes:
                raise ObjectSizeLimitError("Object exceeds download size limit")

            await file.write(chunk)

    return size


async def upload_file(storage: ObjectStorage, source: Path, storage_key: str, content_type: str) -> None:
    """Загружает локальный файл потоково."""

    async with await open_file(source, "rb") as file:
        await storage.upload_stream(file, storage_key, content_type)


@asynccontextmanager
async def local_object(
    storage: ObjectStorage,
    storage_key: str,
    *,
    version_id: str | None = None,
    max_bytes: int | None = None,
) -> AsyncIterator[Path]:
    """Предоставляет временную локальную копию объекта."""

    suffix = PurePosixPath(storage_key).suffix

    async with TemporaryDirectory(prefix="ddf-object-") as directory:
        path = Path(directory) / f"object{suffix}"

        await download_to(storage, storage_key, path, version_id=version_id, max_bytes=max_bytes)

        yield path


async def read_bytes(
    storage: ObjectStorage,
    storage_key: str,
    *,
    version_id: str | None = None,
    max_bytes: int = 16 * 1024 * 1024,
) -> bytes:
    """Читает небольшой объект с ограничением размера.

    Выбрасывает ``NotFoundError`` если объекта нет.
    """

    result = bytearray()

    stream = storage.download_stream(storage_key, version_id=version_id)

    async with aclosing(stream):
        async for chunk in stream:
            if len(result) + len(chunk) > max_bytes:
                raise ObjectSizeLimitError("Object exceeds read size limit")

            result.extend(chunk)

    return bytes(result)


__all__ = ["ObjectSizeLimitError", "download_to", "local_object", "read_bytes", "upload_file"]
