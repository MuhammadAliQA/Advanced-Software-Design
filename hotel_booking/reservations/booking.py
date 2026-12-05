from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from threading import Lock
from typing import Protocol

from hotel_booking.notifications import Confirmation, NotificationSender
from hotel_booking.reservations.domain import DateRange, Guest, Reservation
from hotel_booking.rooms import Room

logger = logging.getLogger(__name__)


class IdempotencyStore(Protocol):
    def get_idempotency(self, key: str) -> tuple[str, str | None] | None: ...

    def save_idempotent(
        self, reservation: Reservation, key: str, request_hash: str
    ) -> tuple[bool, str, str | None]: ...


class ReservationStore(IdempotencyStore, Protocol):
    """BookingService saqlashdan nima kutadi. Bugun xotirada ro'yxat; P07 dan ma'lumotlar bazasi."""

    def count(self) -> int: ...
    def has_overlap(self, room: Room, stay: DateRange) -> bool: ...
    def room_is_in_service(self, room: Room) -> bool: ...
    def save(self, reservation: Reservation) -> None: ...
    def find(self, reservation_id: str) -> Reservation | None: ...
    def count_confirmed(self, room: Room, stay: DateRange) -> int: ...
    def next_reservation_id(self) -> str: ...
    def cancel_by_id(self, reservation_id: str) -> bool: ...
    def edit_special_request(
        self, reservation_id: str, machine_id: str, text: str, version: dict[str, int]
    ) -> tuple[str, dict[str, int]] | None: ...


@dataclass(frozen=True)
class ReservationCommitResult:
    outcome: str
    reservation_id: str | None = None


class ReservationCommitter(Protocol):
    def commit(
        self,
        reservation: Reservation,
        deposit: Decimal,
        idempotency_key: str | None,
        request_hash: str | None,
    ) -> ReservationCommitResult: ...


class ReservationOverlapError(Exception):
    """The store refused a reservation that overlaps an existing confirmed booking."""


@dataclass(frozen=True)
class BookingResult:
    outcome: str
    reservation_id: str | None = None
    notification_failed: bool = False
    idempotency_key_reused: bool = False

    def __str__(self) -> str:
        return self.outcome if self.reservation_id is None else f"{self.outcome} {self.reservation_id}"


class BookingService:
    """Bronlash qoidasiga ega. Faqat Rooms va Notifications ochiq kontraktlarini ishlatadi."""

    def __init__(
        self,
        rooms: list[Room],
        store: ReservationStore,
        notifications: NotificationSender,
        slow_step_seconds: float = 0,
        committer: ReservationCommitter | None = None,
    ) -> None:
        self.rooms = rooms
        self.store = store
        self.notifications = notifications
        self.slow_step_seconds = slow_step_seconds
        self.committer = committer

    def find_free_rooms(self, stay: DateRange) -> list[Room]:
        return [
            room
            for room in self.rooms
            if self.store.room_is_in_service(room) and not self.store.has_overlap(room, stay)
        ]

    def reserve(self, guest: Guest, room: Room, stay: DateRange) -> BookingResult:
        return self.reserve_idempotently(guest, room, stay)

    def reserve_idempotently(
        self,
        guest: Guest,
        room: Room,
        stay: DateRange,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ) -> BookingResult:
        if idempotency_key is not None and self.committer is None:
            if request_hash is None:
                raise ValueError("request_hash is required with an idempotency key")
            prior = self.store.get_idempotency(idempotency_key)
            if prior is not None:
                prior_hash, reservation_id = prior
                if prior_hash != request_hash:
                    return BookingResult("IdempotencyKeyReused", idempotency_key_reused=True)
                if reservation_id is None:
                    raise RuntimeError("The stored idempotency key has no completed reservation")
                return BookingResult("Accepted", reservation_id)

        if not stay.is_valid():
            return BookingResult("InvalidDates")
        if self.committer is None and self.store.has_overlap(room, stay):
            return BookingResult("Unavailable")

        time.sleep(self.slow_step_seconds)  # 0 odatda; poyga demosi bu qadamni sekinlashtiradi

        reservation = Reservation(self.store.next_reservation_id(), guest, room, stay)
        try:
            if self.committer is not None:
                commit_result = self.committer.commit(
                    reservation,
                    Decimal("120.00") * (stay.check_out - stay.check_in).days,
                    idempotency_key,
                    request_hash,
                )
                if commit_result.outcome == "Unavailable":
                    return BookingResult("Unavailable")
                if commit_result.outcome == "PaymentDeclined":
                    return BookingResult("PaymentDeclined")
                if commit_result.outcome == "NotBooked":
                    return BookingResult("NotBooked")
                if commit_result.outcome == "CommitInDoubt":
                    return BookingResult("CommitInDoubt", commit_result.reservation_id)
                if commit_result.outcome == "RecoveryRequired":
                    return BookingResult("RecoveryRequired", commit_result.reservation_id)
                if commit_result.outcome == "RefundStuck":
                    return BookingResult("RefundStuck", commit_result.reservation_id)
                if commit_result.outcome == "IdempotencyKeyReused":
                    return BookingResult("IdempotencyKeyReused", idempotency_key_reused=True)
                if commit_result.outcome == "IdempotentReplay":
                    return BookingResult("Accepted", commit_result.reservation_id)
                if commit_result.outcome != "Committed":
                    raise RuntimeError(f"Unknown reservation commit outcome: {commit_result.outcome}")
            elif idempotency_key is not None:
                created, stored_hash, stored_id = self.store.save_idempotent(
                    reservation, idempotency_key, request_hash
                )
                if not created:
                    if stored_hash != request_hash:
                        return BookingResult("IdempotencyKeyReused", idempotency_key_reused=True)
                    if stored_id is None:
                        raise RuntimeError("The stored idempotency key has no completed reservation")
                    return BookingResult("Accepted", stored_id)
            elif self.committer is None:
                self.store.save(reservation)
        except ReservationOverlapError:
            return BookingResult("Unavailable")

        if self.committer is None:
            try:
                self.notifications.send_confirmation(
                    Confirmation(
                        reservation.id,
                        guest.email,
                        room.number,
                        stay.check_in,
                        stay.check_out,
                    )
                )
            except Exception:
                logger.exception("Reservation %s was saved but its notification failed", reservation.id)
                return BookingResult("Accepted", reservation.id, notification_failed=True)
        return BookingResult("Accepted", reservation.id)

    def cancel(self, reservation_id: str) -> bool:
        return self.store.cancel_by_id(reservation_id)

    def find_reservation(self, reservation_id: str) -> Reservation | None:
        return self.store.find(reservation_id)

    def edit_special_request(
        self, reservation_id: str, machine_id: str, text: str, version: dict[str, int]
    ) -> tuple[str, dict[str, int]] | None:
        return self.store.edit_special_request(reservation_id, machine_id, text, version)
