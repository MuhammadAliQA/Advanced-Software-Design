"""P07/P08 — Ilova kirish nuqtasi.

Ishga tushirish:
  python main.py              -> web ilovasi http://localhost:5080
  python main.py --demo       -> P06 konsoldan namoyish
  python main.py --race       -> P06 poyga namoyishi
"""
from __future__ import annotations

import sys
import threading
import time
import os
from datetime import date, timedelta

import redis
import uvicorn

from hotel_booking.api import (
    app,
    increment_query_count,
    set_notification_counts_provider,
    set_read_router,
    set_read_your_writes,
    set_cache,
    set_saga_provider,
    set_service,
)
from hotel_booking.api_cache import AvailabilityCache
from hotel_booking.api_reads import ReadRouter, ReadYourWrites
from hotel_booking.notifications.broker import RedisStreamBroker
from hotel_booking.notifications.email_service import DurableEmailService
from hotel_booking.notifications.internal import (
    EmailNotificationSender,
)
from hotel_booking.notifications.outbox import OutboxWorkers
from hotel_booking.notifications.relay import OutboxRelay
from hotel_booking.reservations import BookingResult, BookingService, DateRange, Guest
from hotel_booking.reservations.internal import (
    InMemoryReservationStore,
    PostgresReservationStore,
)
from hotel_booking.rooms import Room
from hotel_booking.rooms.internal import InMemoryRoomCatalog, PostgresRoomCatalog
from hotel_booking.payments.internal import PostgresCardCompany
from hotel_booking.saga import PostgresBookingSaga
from hotel_booking.schema import apply_p12c_migrations

# ------------------------------------------------------------------ #
#  Ma'lumotlar bazasi ulanish satri
# ------------------------------------------------------------------ #
DSN = "host=localhost port=5432 dbname=hotel user=hotel password=hotel"
def database_dsn(port: str) -> str:
    return (
        f"host={os.getenv('HOTEL_DB_HOST', 'localhost')} port={port} "
        f"dbname={os.getenv('HOTEL_DB_NAME', 'hotel')} "
        f"user={os.getenv('HOTEL_DB_USER', 'hotel')} "
        f"password={os.getenv('HOTEL_DB_PASSWORD', 'hotel')}"
    )


DSN = os.getenv("HOTEL_DATABASE_DSN", database_dsn(os.getenv("HOTEL_DB_PORT", "5432")))
REPLICA_DSN = database_dsn(os.getenv("HOTEL_REPLICA_PORT", "5433"))


def payments_database_dsn(port: str) -> str:
    return (
        f"host={os.getenv('HOTEL_PAYMENTS_HOST', os.getenv('HOTEL_DB_HOST', 'localhost'))} "
        f"port={port} "
        f"dbname={os.getenv('HOTEL_PAYMENTS_DB_NAME', 'payments')} "
        f"user={os.getenv('HOTEL_PAYMENTS_DB_USER', os.getenv('HOTEL_DB_USER', 'hotel'))} "
        f"password={os.getenv('HOTEL_PAYMENTS_DB_PASSWORD', os.getenv('HOTEL_DB_PASSWORD', 'hotel'))}"
    )


PAYMENTS_DSN = os.getenv(
    "HOTEL_PAYMENTS_DATABASE_DSN",
    payments_database_dsn(os.getenv("HOTEL_PAYMENTS_PORT", "5434")),
)
REDIS_URL = (
    f"redis://{os.getenv('HOTEL_REDIS_HOST', 'localhost')}:"
    f"{os.getenv('HOTEL_REDIS_PORT', '6379')}/0"
)
BROKER_URL = (
    f"redis://{os.getenv('HOTEL_BROKER_HOST', 'localhost')}:"
    f"{os.getenv('HOTEL_BROKER_PORT', '6380')}/0"
)

# ------------------------------------------------------------------ #
#  P06 namoyishlari uchun statik ma'lumotlar
# ------------------------------------------------------------------ #
R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")
MAYA = Guest("Maya", "maya@example.com")
OMAR = Guest("Omar", "omar@example.com")
NORA = Guest("Nora", "nora@example.com")
CATALOG = InMemoryRoomCatalog([R7, R8])


def nov(check_in: int, check_out: int) -> DateRange:
    return DateRange(date(2026, 11, check_in), date(2026, 11, check_out))


def names(rooms: list[Room]) -> str:
    return ", ".join(room.number for room in rooms)


# ------------------------------------------------------------------ #
#  P06 demo
# ------------------------------------------------------------------ #
def run_demo() -> None:
    store = InMemoryReservationStore()
    email = EmailNotificationSender()
    service = BookingService(CATALOG.all(), store, email)

    print(f"Bo'sh xonalar 12-14 noy: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Maya R7 ni 12-14 noyabr: {service.reserve(MAYA, R7, nov(12, 14))}")
    print(f"Omar R7 ni 13-15 noyabr: {service.reserve(OMAR, R7, nov(13, 15))}")
    print(f"Nora R7 ni 14-16 noyabr: {service.reserve(NORA, R7, nov(14, 16))}")
    print(f"Omar R8 ni 15-15 noyabr: {service.reserve(OMAR, R8, nov(15, 15))}")
    print(f"Bo'sh xonalar 12-14 noy: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Maya R101 ni bekor qildi: {service.cancel('R101')}")
    print(f"Bo'sh xonalar 12-14 noy: {names(service.find_free_rooms(nov(12, 14)))}")
    print(f"Yuborilgan tasdiqnomalar: {email.sent}")


# ------------------------------------------------------------------ #
#  P06 poyga namoyishi
# ------------------------------------------------------------------ #
def run_race() -> None:
    store = InMemoryReservationStore()
    service = BookingService(
        CATALOG.all(), store, EmailNotificationSender(), slow_step_seconds=0.5
    )
    stay = nov(12, 14)
    results: dict[str, BookingResult] = {}

    print("Maya va Omar R7 ni 12-14 noyabr uchun bir vaqtda bron qilmoqda...")
    maya_req = threading.Thread(
        target=lambda: results.update(Maya=service.reserve(MAYA, R7, stay))
    )
    omar_req = threading.Thread(
        target=lambda: results.update(Omar=service.reserve(OMAR, R7, stay))
    )
    maya_req.start()
    time.sleep(0.1)
    omar_req.start()
    maya_req.join()
    omar_req.join()

    print(f"Maya: {results['Maya']}")
    print(f"Omar: {results['Omar']}")
    confirmed = store.count_confirmed(R7, stay)
    print(f"R7 12-14 noyabr uchun tasdiqlangan bronlar: {confirmed}")
    print(
        "Ikki marta bron! Ikkalasi ham tekshirishni saqlashdan oldin bajardi."
        if confirmed > 1
        else "Faqat bir mehmon R7 ga ega."
    )


# ------------------------------------------------------------------ #
#  P07/P08 web ilovasi
# ------------------------------------------------------------------ #
def run_web() -> None:
    apply_p12c_migrations(DSN, PAYMENTS_DSN)

    # PostgreSQL omborlarini ulash
    pg_store = PostgresReservationStore(DSN, on_query=increment_query_count)
    pg_catalog = PostgresRoomCatalog(DSN)
    rooms = pg_catalog.all()

    email = EmailNotificationSender(
        send_seconds=float(os.getenv("HOTEL_EMAIL_SECONDS", "0"))
    )
    broker = RedisStreamBroker(redis.from_url(BROKER_URL, decode_responses=True))
    email_service = DurableEmailService(DSN, broker, email)
    outbox_workers = OutboxWorkers(OutboxRelay(DSN, broker), email_service)
    outbox_workers.start()
    saga = PostgresBookingSaga(
        DSN,
        PostgresCardCompany(PAYMENTS_DSN),
        crash_after_charge=os.getenv("HOTEL_SAGA_CRASH_AFTER_CHARGE") == "1",
    )
    saga.recover()
    service = BookingService(
        rooms,
        pg_store,
        email,
        slow_step_seconds=float(os.getenv("HOTEL_SLOW_STEP", "0")),
        committer=saga,
    )
    set_service(service)
    set_notification_counts_provider(email_service.counts)
    set_saga_provider(saga)
    set_read_your_writes(
        ReadYourWrites(
            timedelta(seconds=float(os.getenv("HOTEL_READ_YOUR_WRITES_SECONDS", "5")))
        )
    )
    replica_store = PostgresReservationStore(REPLICA_DSN, on_query=increment_query_count)
    set_read_router(
        ReadRouter(
            primary=lambda: service,
            replica=lambda: BookingService(rooms, replica_store, email),
        )
    )

    # P08: Redis keshini ulash
    try:
        redis_client = redis.from_url(REDIS_URL, decode_responses=True)
        redis_client.ping()
        cache = AvailabilityCache(redis_client)
        set_cache(cache)
        print("Redis ulandi - kesh yoqilgan")
    except Exception as e:
        print(f"Redis ulanmadi ({e}) - keshsiz ishlaydi")

    port = int(os.getenv("HOTEL_API_PORT", "5080"))
    print(f"Web ilovasi http://localhost:{port} da ishlamoqda")
    try:
        uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
    finally:
        outbox_workers.close()
        broker.close()


# ------------------------------------------------------------------ #
#  Kirish nuqtasi
# ------------------------------------------------------------------ #
if __name__ == "__main__":
    if "--race" in sys.argv:
        run_race()
    elif "--demo" in sys.argv:
        run_demo()
    else:
        run_web()
