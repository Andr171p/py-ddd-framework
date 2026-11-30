from typing import Protocol

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MultipartPart:
    part_number: int
    etag: str


@dataclass(frozen=True, slots=True)
class UploadedMultipartPart(MultipartPart):
    size_bytes: int


@dataclass(frozen=True, slots=True)
class CompletedMultipartUpload:
    etag: str | None = None
    version_id: str | None = None


class MultipartStorage(Protocol):
    async def create_multipart_upload(self, storage_key: str, content_type: str) -> str: ...

    async def create_upload_part_url(
        self,
        storage_key: str,
        upload_id: str,
        part_number: int,
        expires_in: int = 3600,
    ) -> str: ...

    async def complete_multipart_upload(
        self,
        storage_key: str,
        upload_id: str,
        parts: Sequence[MultipartPart],
    ) -> CompletedMultipartUpload: ...

    async def abort_multipart_upload(self, storage_key: str, upload_id: str) -> None: ...

    async def list_multipart_parts(self, storage_key: str, upload_id: str) -> list[UploadedMultipartPart]: ...


__all__ = ["CompletedMultipartUpload", "MultipartPart", "MultipartStorage", "UploadedMultipartPart"]
