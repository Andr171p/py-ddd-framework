import re
from enum import StrEnum
from urllib.parse import quote


class ContentDisposition(StrEnum):
    """Позволяет открыть файл в браузере или вьюевере.

    - ``INLINE`` - показать файл в браузере;
    - ``ATTACHMENT`` - принудительно скачать.
    """

    INLINE = "inline"
    ATTACHMENT = "attachment"


def build_content_disposition(disposition: ContentDisposition, filename: str) -> str:
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    filename = re.sub(r"[\x00-\x1f\x7f]", "", filename)
    filename = filename.strip() or "download"

    fallback = re.sub(r"[^a-zA-Z0-9._ -]", "_", filename)
    encoded = quote(filename, safe="")

    return f"{disposition.value}; filename=\"{fallback}\"; filename*=UTF-8''{encoded}"
