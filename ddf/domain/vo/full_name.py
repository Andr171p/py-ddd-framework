from typing import ClassVar, Self

import re
from dataclasses import dataclass
from unicodedata import normalize

_MIN_PARTS_LEN, _MAX_PARTS_LEN = 2, 3


@dataclass(frozen=True, slots=True)
class FullName:
    """Полное имя пользователя (ФИО)."""

    _PART_RE: ClassVar[re.Pattern[str]] = re.compile(
        r"^[A-Za-zА-Яа-яЁё](?:[A-Za-zА-Яа-яЁё\s'-]{0,62}[A-Za-zА-Яа-яЁё])?$",
    )
    _SPACES_RE: ClassVar[re.Pattern[str]] = re.compile(r"\s+")

    first_name: str
    last_name: str
    middle_name: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("first_name", "last_name", "middle_name"):
            if (raw := getattr(self, field_name)) is None or (
                field_name == "middle_name" and not raw.strip()
            ):
                object.__setattr__(self, field_name, None)
                continue

            cleaned = self._SPACES_RE.sub(" ", normalize("NFC", raw.strip()))
            if not self._PART_RE.fullmatch(cleaned):
                raise ValueError(f"Invalid {field_name}: {raw!r}")

            object.__setattr__(self, field_name, cleaned)

    @classmethod
    def from_string(cls, raw: str) -> Self:
        """Разбирает строку формата 'Фамилия Имя [Отчество]'."""

        parts = normalize("NFC", raw.strip()).split()

        if len(parts) == _MIN_PARTS_LEN:
            return cls(last_name=parts[0], first_name=parts[1])

        if len(parts) == _MAX_PARTS_LEN:
            return cls(last_name=parts[0], first_name=parts[1], middle_name=parts[2])

        raise ValueError(f"Expected 2 or 3 name parts, got {len(parts)}: {raw!r}")

    @property
    def short_name(self) -> str:
        """Возвращает 'Имя Фамилия' (удобно для UI и приветствий)."""

        return f"{self.first_name} {self.last_name}"

    @property
    def initials(self) -> str:
        """Возвращает 'Фамилия И. О.' или 'Фамилия И.'."""

        return (
            f"{self.last_name} {self.first_name[0]}. {self.middle_name[0]}."
            if self.middle_name
            else f"{self.last_name} {self.first_name[0]}."
        )

    def __str__(self) -> str:
        return (
            f"{self.last_name} {self.first_name} {self.middle_name}"
            if self.middle_name
            else f"{self.last_name} {self.first_name}"
        )
