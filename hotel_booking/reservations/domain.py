from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum

from hotel_booking.rooms import Room


# Qolish muddati: kirish kuni kiritiladi, chiqish kuni kiritilmaydi (yarim ochiq).
@dataclass(frozen=True)
class DateRange:
    check_in: date
    check_out: date

    def is_valid(self) -> bool:
        return self.check_out > self.check_in

    # Ikki qolish muddati kamida bir kechani bo'lishganda kesishadi.
    def overlaps(self, other: DateRange) -> bool:
        return self.check_in < other.check_out and other.check_in < self.check_out


@dataclass(frozen=True)
class Guest:
    name: str
    email: str


class ReservationStatus(Enum):
    PENDING = "Pending"
    CONFIRMED = "Confirmed"
    CANCELLED = "Cancelled"


class Reservation:
    def __init__(self, reservation_id: str, guest: Guest, room: Room, stay: DateRange) -> None:
        self.id = reservation_id
        self.guest = guest
        self.room = room
        self.stay = stay
        self.status = ReservationStatus.CONFIRMED
        self.special_request = ""
        self.version_vector: dict[str, int] = {}

    # Bron xona va muddatni band qiladimi?
    def blocks(self, room: Room, stay: DateRange) -> bool:
        return (
            self.status in (ReservationStatus.PENDING, ReservationStatus.CONFIRMED)
            and self.room.number == room.number
            and self.stay.overlaps(stay)
        )

    def cancel(self) -> bool:
        if self.status == ReservationStatus.CANCELLED:
            return False
        self.status = ReservationStatus.CANCELLED
        return True
