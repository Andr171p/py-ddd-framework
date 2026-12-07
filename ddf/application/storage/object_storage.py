from typing import BinaryIO, Protocol

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ObjectMeta:
    size: int
    content_type: str
    last_modified: datetime
    checksum: str | None = None
    version_id: str | None = None


class AsyncReadable(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


class AsyncByteStream(AsyncIterator[bytes], Protocol):
    async def aclose(self) -> None: ...


class ObjectStorage(Protocol):
    async def upload(self, file: bytes | BinaryIO, storage_key: str, content_type: str) -> None: ...

    async def upload_if_absent(self, file: bytes, storage_key: str, content_type: str) -> bool:
        """Создаёт объект, только если он ещё не существует.

        True - объект создан.
        False - объект уже существует.
        """

    async def delete(self, storage_key: str, *, version_id: str | None = None) -> None: ...

    async def create_upload_url(
        self,
        storage_key: str,
        content_type: str,
        checksum: str | None = None,
        expires_in: int = 3600,
    ) -> str: ...

    async def create_download_url(
        self,
        storage_key: str,
        expires_in: int = 3600,
        *,
        content_type: str | None = None,
        content_disposition: str | None = None,
        version_id: str | None = None,
    ) -> str: ...

    async def get_metadata(self, storage_key: str, *, version_id: str | None = None) -> ObjectMeta: ...

    async def upload_stream(
        self,
        file_stream: AsyncReadable,
        storage_key: str,
        content_type: str,
        chunk_size: int = 5 * 1024 * 1024,
    ) -> None: ...

    def download_stream(
        self,
        storage_key: str,
        chunk_size: int = 5 * 1024 * 1024,
        *,
        version_id: str | None = None,
    ) -> AsyncByteStream: ...


__all__ = ["AsyncByteStream", "AsyncReadable", "ObjectMeta", "ObjectStorage"]
