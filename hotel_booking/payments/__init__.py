"""Payments: depozitlar va to'lovlar holati. Ochiq kontrakt: PaymentStatus va PaymentService."""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Protocol

import psycopg2


class PaymentStatus(Enum):
    PAID = "Paid"
    DECLINED = "Declined"
    REFUNDED = "Refunded"


class PaymentService(Protocol):
    """Simple payment contract used by non-transactional payment flows."""

    def take_deposit(self, reservation_id: str, amount: Decimal) -> PaymentStatus: ...


class TransactionalPaymentService(Protocol):
    """Stages a deposit inside the coordinator-owned payments transaction."""

    def stage_deposit(
        self,
        connection: psycopg2.extensions.connection,
        reservation_id: str,
        guest_email: str,
        amount: Decimal,
    ) -> PaymentStatus: ...


class CardCompany(Protocol):
    """Idempotent charge/refund API owned by an independent card provider."""

    def charge(
        self, request_id: str, reservation_id: str, guest_email: str, amount: Decimal
    ) -> PaymentStatus: ...

    def refund(self, request_id: str, reservation_id: str, amount: Decimal) -> PaymentStatus: ...
