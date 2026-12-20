from typing import Annotated

import hashlib

from pydantic import BaseModel, ConfigDict, PositiveInt, StringConstraints

from .files import ObjectSizeLimitError, read_bytes
from .object_storage import ObjectStorage

NonEmptyStr = Annotated[str, StringConstraints(min_length=1, strip_whitespace=True)]

Sha256 = Annotated[
    str,
    StringConstraints(min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$", to_lower=True),
]


class StoredObjectConflictError(RuntimeError):
    """Сохранённый объект не соответствует ожидаемому размеру или контрольной сумме."""


class StoredObjectRef(BaseModel):
    """Ссылка на объект в ``ObjectStorage`` с опциональными метаданными целостности."""

    model_config = ConfigDict(frozen=True)

    key: NonEmptyStr
    version_id: str | None = None
    size_bytes: PositiveInt | None = None
    sha256: Sha256 | None = None


async def read_verified_bytes(ref: StoredObjectRef, *, storage: ObjectStorage, max_bytes: int) -> bytes:
    """Читает объект из хранилища и проверяет его размер и контрольную сумму.

    Если в ``ref`` задан ``size_bytes``, он используется как строгий лимит чтения
    и не должен превышать ``max_bytes``.

    Примечание: следует использовать для небольших объектов, выгружает все байты в память.
    """

    if max_bytes <= 0:
        raise ValueError("Object size limit must be positive")

    limit = max_bytes

    if ref.size_bytes is not None:
        if ref.size_bytes > max_bytes:
            raise ObjectSizeLimitError("Object exceeds configured limit")

        limit = ref.size_bytes

    if not (content := await read_bytes(storage, ref.key, version_id=ref.version_id, max_bytes=limit)):
        raise StoredObjectConflictError("Empty stored object")

    if ref.size_bytes is not None and len(content) != ref.size_bytes:
        raise StoredObjectConflictError("Stored object size mismatch")

    if ref.sha256 is not None and hashlib.sha256(content).hexdigest() != ref.sha256:
        raise StoredObjectConflictError("Stored object checksum mismatch")

    return content


__all__ = ["StoredObjectConflictError", "StoredObjectRef", "read_verified_bytes"]
