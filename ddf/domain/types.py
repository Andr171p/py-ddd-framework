from typing import Final

from enum import Enum


class Unset(Enum):
    TOKEN = 0


# С апгрейда на python 3.15 лучше использовать встроенный ``Sentinel``.
UNSET: Final[Unset] = Unset.TOKEN
