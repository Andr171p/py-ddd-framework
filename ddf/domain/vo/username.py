from dataclasses import dataclass
from unicodedata import normalize


@dataclass(frozen=True, slots=True)
class Username:
    """Каноническое публичное имя без префикса '@'."""

    value: str

    def __post_init__(self) -> None:
        value = normalize("NFKC", self.value.strip()).casefold()
        if not value or not value[0].isalnum() or not value[-1].isalnum():
            raise ValueError("Username must start and end with a letter or digit.")

        if any(not char.isalnum() and char not in "._-" for char in value):
            raise ValueError("Invalid character in username.")

        object.__setattr__(self, "value", value)

    def __str__(self) -> str:
        return self.value
