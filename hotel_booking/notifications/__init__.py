"""Notifications: mehmonlarga xabar berish. Ochiq kontrakt: Confirmation va NotificationSender."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Confirmation:
    """Notifications o'z xabari: endi Reservation klassiga ehtiyoj yo'q."""
    reservation_id: str
    guest_email: str
    room_number: str
    check_in: date
    check_out: date


class NotificationSender(Protocol):
    def send_confirmation(self, confirmation: Confirmation) -> None: ...


@dataclass(frozen=True)
class NotificationCounts:
    accepted: int
    rejected: int
    completed: int
    queued: int


__all__ = [
    "Confirmation",
    "NotificationCounts",
    "NotificationSender",
]
