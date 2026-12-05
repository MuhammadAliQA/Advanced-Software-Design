from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Room:
    number: str
    type: str


class RoomCatalog(Protocol):
    """Rooms ochiq kontrakti: mehmonxona sotadigan xonalar. P07 dan ma'lumotlar bazasidan keladi."""

    def all(self) -> list[Room]: ...
