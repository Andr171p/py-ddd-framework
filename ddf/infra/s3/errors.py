from botocore.exceptions import ClientError

_MISSING_OBJECT_CODES = frozenset({"404", "NoSuchKey", "NotFound"})
_MISSING_UPLOAD_CODES = frozenset({"404", "NoSuchUpload"})


def _error_code(exc: ClientError) -> str:
    return exc.response.get("Error", {}).get("Code", "")


def is_missing_object_error(exc: ClientError) -> bool:
    return _error_code(exc) in _MISSING_OBJECT_CODES


def is_missing_upload_error(exc: ClientError) -> bool:
    return _error_code(exc) in _MISSING_UPLOAD_CODES


__all__ = ["is_missing_object_error", "is_missing_upload_error"]
