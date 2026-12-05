"""P07/P08 — API testlari (FastAPI test client bilan).

Jami: 14 test (12 asosiy + 2 kesh testi)
Ishga tushirish: python -m pytest test_api.py -v
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from threading import Barrier, Thread
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from hotel_booking.api import (
    app,
    reset_query_count,
    set_cache,
    set_notification_counts_provider,
    set_saga_provider,
    set_read_router,
    set_read_your_writes,
    set_service,
)
from hotel_booking.api_cache import AvailabilityCache
from hotel_booking.api_reads import ReadFrom, ReadRouter, ReadYourWrites
from hotel_booking.notifications.internal import EmailNotificationSender
from hotel_booking.reservations import BookingService, DateRange, Guest
from hotel_booking.reservations.booking import ReservationCommitResult
from hotel_booking.reservations.internal import InMemoryReservationStore
from hotel_booking.rooms import Room
from hotel_booking.rooms.internal import InMemoryRoomCatalog

R7 = Room("R7", "Standard")
R8 = Room("R8", "Deluxe")


@pytest.fixture(autouse=True)
def fresh_service():
    """Har bir test uchun toza xotira ombori va keshsiz xizmat."""
    store = InMemoryReservationStore()
    catalog = InMemoryRoomCatalog([R7, R8])
    service = BookingService(catalog.all(), store, EmailNotificationSender())
    set_service(service)
    set_cache(None)   # Kesh o'chirilgan — faqat kesh testlari o'z keshini qo'yadi
    set_read_router(None)
    set_read_your_writes(ReadYourWrites())
    set_notification_counts_provider(None)
    set_saga_provider(None)
    reset_query_count()
    yield store


@pytest.fixture
def client():
    return TestClient(app)


# ------------------------------------------------------------------ #
#  Asosiy API testlari (P07)
# ------------------------------------------------------------------ #

def test_qidiruv_200_qaytaradi(client):
    """GET /rooms/available → 200, R7 va R8 ro'yxatda."""
    r = client.get("/rooms/available?check_in=2026-11-12&check_out=2026-11-14")
    assert r.status_code == 200
    numbers = {room["number"] for room in r.json()}
    assert numbers == {"R7", "R8"}


def test_root_redirects_browser_to_api_docs(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/docs"


def test_openapi_yaml_serves_a_valid_versioned_spec(client):
    response = client.get("/openapi.yaml")
    assert response.status_code == 200
    assert response.text.startswith('openapi: "3.1.0"')
    assert 'version: "1.6.0"' in response.text
    assert {"402", "503"}.issubset(app.openapi()["paths"]["/reservations"]["post"]["responses"])


def test_qidiruv_noto_g_ri_sana_400(client):
    """check_out <= check_in bo'lsa 400."""
    r = client.get("/rooms/available?check_in=2026-11-14&check_out=2026-11-12")
    assert r.status_code == 400


def test_bron_qilish_201_qaytaradi(client):
    """POST /reservations → 201, bron ID qaytaradi."""
    r = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    assert r.status_code == 201
    assert "reservation_id" in r.json()


def test_depozit_rad_etilsa_402_qaytaradi(client, fresh_service):
    class DeclinedCommitter:
        def commit(self, reservation, deposit, idempotency_key, request_hash):
            assert deposit == 240
            return ReservationCommitResult("PaymentDeclined")

    set_service(
        BookingService(
            [R7, R8],
            fresh_service,
            EmailNotificationSender(),
            committer=DeclinedCommitter(),
        )
    )
    response = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    assert response.status_code == 402
    assert response.json()["detail"] == "DepositDeclined"
    assert fresh_service.count() == 0


def test_payments_unavailable_returns_503_not_booked(client, fresh_service):
    class UnavailableCommitter:
        def commit(self, reservation, deposit, idempotency_key, request_hash):
            return ReservationCommitResult("NotBooked")

    set_service(
        BookingService(
            [R7, R8],
            fresh_service,
            EmailNotificationSender(),
            committer=UnavailableCommitter(),
        )
    )
    response = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    assert response.status_code == 503
    assert response.json()["detail"] == "NotBooked"
    assert fresh_service.count() == 0


@pytest.mark.parametrize("outcome", ["CommitInDoubt", "RecoveryRequired"])
def test_coordinator_recovery_states_return_503(client, fresh_service, outcome):
    class RecoveryCommitter:
        def commit(self, reservation, deposit, idempotency_key, request_hash):
            return ReservationCommitResult(outcome, reservation.id)

    set_service(
        BookingService(
            [R7, R8],
            fresh_service,
            EmailNotificationSender(),
            committer=RecoveryCommitter(),
        )
    )
    response = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    assert response.status_code == 503
    assert response.json()["detail"] == outcome
    assert fresh_service.count() == 0


def test_band_xonani_bron_qilish_409(client):
    """Allaqachon band bo'lgan xona uchun 409."""
    body = {
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    }
    client.post("/reservations", json=body)
    r = client.post("/reservations", json={**body, "guest_name": "Omar", "guest_email": "omar@example.com"})
    assert r.status_code == 409


def test_bron_noto_g_ri_sana_400(client):
    """check_out <= check_in bilan bron 400."""
    r = client.post("/reservations", json={
        "guest_name": "Omar",
        "guest_email": "omar@example.com",
        "room_number": "R8",
        "check_in": "2026-11-15",
        "check_out": "2026-11-15",
    })
    assert r.status_code == 400


def test_bekor_qilish_204_qaytaradi(client):
    """DELETE /reservations/{id} → 204."""
    res = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    reservation_id = res.json()["reservation_id"]
    r = client.delete(f"/reservations/{reservation_id}")
    assert r.status_code == 204


def test_mavjud_bo_lmagan_bronni_bekor_qilish_404(client):
    """Mavjud bo'lmagan bron ID uchun 404."""
    r = client.delete("/reservations/R999")
    assert r.status_code == 404


def test_bron_qilingan_xona_qidiruvda_ko_rinmaydi(client):
    """R7 bronlangandan keyin qidiruvda faqat R8 ko'rinadi."""
    client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    r = client.get("/rooms/available?check_in=2026-11-12&check_out=2026-11-14")
    numbers = {room["number"] for room in r.json()}
    assert numbers == {"R8"}
    assert "R7" not in numbers


def test_bekor_qilgandan_keyin_xona_qidiruvda_qaytadi(client):
    """R7 bekor qilingandan keyin qidiruvda qayta ko'rinadi."""
    res = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    reservation_id = res.json()["reservation_id"]
    client.delete(f"/reservations/{reservation_id}")
    r = client.get("/rooms/available?check_in=2026-11-12&check_out=2026-11-14")
    numbers = {room["number"] for room in r.json()}
    assert "R7" in numbers


def test_stats_endpoint_qaytaradi(client):
    """GET /stats → 200, db_query_count maydoni bor."""
    r = client.get("/stats")
    assert r.status_code == 200
    data = r.json()
    assert "db_query_count" in data
    assert "cache_enabled" in data


def test_stats_kesh_o_chirilgan_holda(client):
    """Keshsiz holda cache_enabled=false."""
    r = client.get("/stats")
    assert r.json()["cache_enabled"] is False
    assert {
        "notificationsAccepted",
        "notificationsRejected",
        "notificationsCompleted",
        "notificationsQueued",
    }.issubset(r.json())


def test_mavjud_bo_lmagan_xona_404(client):
    """Mavjud bo'lmagan xona raqami uchun 404."""
    r = client.post("/reservations", json={
        "guest_name": "Omar",
        "guest_email": "omar@example.com",
        "room_number": "R99",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    assert r.status_code == 404


# ------------------------------------------------------------------ #
#  P08 kesh testlari (ikkita yangi test)
# ------------------------------------------------------------------ #

def test_kesh_hit_db_dan_o_qimaydi(client):
    """P08 test 1: ikkinchi qidiruvda keshdan olinadi, DB so'rovi ortmaydi.

    Redis ning soxta versiyasi ishlatiladi.
    _version() ham get() ni chaqiradi (VERSION_KEY uchun), shuning uchun
    get() ni kalit bo'yicha farqlaymiz.
    """
    import redis as redis_lib
    fake_redis = MagicMock(spec=redis_lib.Redis)

    cached_data = json.dumps([
        {"number": "R7", "type": "Standard"},
        {"number": "R8", "type": "Deluxe"},
    ]).encode()

    call_count: dict[str, int] = {}

    def smart_get(key):
        call_count[key] = call_count.get(key, 0) + 1
        if key == "availability:version":
            return None          # versiya 0 (hali o'rnatilmagan)
        # availability:v0:... kaliti: birinchi chaqiruvda miss, ikkinchida hit
        n = call_count.get(key, 0)
        return None if n <= 1 else cached_data

    fake_redis.get.side_effect = smart_get
    fake_redis.set = MagicMock()
    fake_redis.incr = MagicMock()

    cache = AvailabilityCache(fake_redis)
    set_cache(cache)

    # Birinchi so'rov — keshda yo'q, DB dan o'qiydi, keshga yoziladi
    r1 = client.get("/rooms/available?check_in=2026-11-12&check_out=2026-11-14")
    assert r1.status_code == 200

    # Ikkinchi so'rov — keshda bor
    r2 = client.get("/rooms/available?check_in=2026-11-12&check_out=2026-11-14")
    assert r2.status_code == 200
    numbers = {room["number"] for room in r2.json()}
    assert numbers == {"R7", "R8"}


def test_bron_keshni_invalidatsiya_qiladi(client):
    """P08 test 2: muvaffaqiyatli POST keshni invalidatsiya qiladi (INCR chaqiriladi)."""
    import redis as redis_lib
    fake_redis = MagicMock(spec=redis_lib.Redis)
    fake_redis.get.return_value = None  # doim miss

    cache = AvailabilityCache(fake_redis)
    set_cache(cache)

    r = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    assert r.status_code == 201
    # INCR chaqirilganini tekshir — invalidatsiya bo'ldi
    fake_redis.incr.assert_called_once_with("availability:version")


def test_idempotent_bron_retry_returns_same_reservation(client, fresh_service):
    body = {
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    }

    first = client.post("/reservations", json=body, headers={"Idempotency-Key": "maya-try-1"})
    retry = client.post("/reservations", json=body, headers={"Idempotency-Key": "maya-try-1"})

    assert first.status_code == retry.status_code == 201
    assert retry.json() == first.json()
    assert fresh_service.count() == 1


def test_reusing_idempotency_key_for_different_request_returns_422(client, fresh_service):
    body = {
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    }
    client.post("/reservations", json=body, headers={"Idempotency-Key": "same-key"})

    changed = client.post(
        "/reservations",
        json={**body, "room_number": "R8"},
        headers={"Idempotency-Key": "same-key"},
    )

    assert changed.status_code == 422
    assert fresh_service.count() == 1


def test_booking_page_reads_replica_unless_write_cookie_is_fresh(fresh_service):
    primary = BookingService([R7, R8], fresh_service, EmailNotificationSender())
    replica_store = InMemoryReservationStore()
    replica = BookingService([R7, R8], replica_store, EmailNotificationSender())
    now = [datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)]
    set_service(primary)
    set_read_your_writes(ReadYourWrites(clock=lambda: now[0]))
    set_read_router(ReadRouter(primary=lambda: primary, replica=lambda: replica))
    client = TestClient(app)
    body = {
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    }
    booked = client.post("/reservations", json=body)
    assert booked.status_code == 201

    own_page = client.get("/reservations/R101")
    other_page = TestClient(app).get("/reservations/R101")
    assert own_page.status_code == 200
    assert own_page.json()["guestName"] == "Maya"
    assert own_page.headers["Hotel-Read-From"] == "primary"
    assert other_page.status_code == 404
    assert other_page.headers["Hotel-Read-From"] == "replica"

    now[0] += timedelta(seconds=5.1)
    expired_cookie_page = client.get("/reservations/R101")
    assert expired_cookie_page.status_code == 404
    assert expired_cookie_page.headers["Hotel-Read-From"] == "replica"


def test_read_router_falls_back_to_primary_on_replica_connection_failure():
    def unavailable_replica():
        import psycopg2

        raise psycopg2.OperationalError("replica is stopped")

    router = ReadRouter(
        primary=lambda: "primary-service",
        replica=unavailable_replica,
    )
    answer = router.run(ReadFrom.REPLICA, lambda service: service)
    assert answer.value == "primary-service"
    assert answer.source is ReadFrom.PRIMARY


def test_booking_page_returns_404_for_missing_reservation(client):
    response = client.get("/reservations/R999")
    assert response.status_code == 404
    assert response.headers["Hotel-Read-From"] == "primary"


def test_reservation_store_refuses_overlap_even_without_service_precheck():
    from hotel_booking.reservations import (
        DateRange,
        Guest,
        Reservation,
        ReservationOverlapError,
    )

    store = InMemoryReservationStore()
    stay = DateRange(date(2026, 11, 12), date(2026, 11, 14))
    store.save(Reservation("R101", Guest("Maya", "maya@example.com"), R7, stay))
    with pytest.raises(ReservationOverlapError):
        store.save(
            Reservation(
                "R102",
                Guest("Omar", "omar@example.com"),
                Room("R7", "Deluxe"),
                stay,
            )
        )


def test_simultaneous_booking_attempts_accept_only_one():
    store = InMemoryReservationStore()
    service = BookingService(
        [R7, R8], store, EmailNotificationSender(), slow_step_seconds=0.05
    )
    gate = Barrier(2)
    stay = DateRange(date(2026, 11, 12), date(2026, 11, 14))
    outcomes = []

    def reserve(guest):
        gate.wait()
        outcomes.append(service.reserve(guest, R7, stay).outcome)

    threads = [
        Thread(target=reserve, args=(Guest("Maya", "maya@example.com"),)),
        Thread(target=reserve, args=(Guest("Omar", "omar@example.com"),)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["Accepted", "Unavailable"]
    assert store.count_confirmed(R7, stay) == 1


def test_special_request_version_vector_accepts_stale_and_records_concurrent_clash(client, fresh_service):
    booked = client.post("/reservations", json={
        "guest_name": "Maya",
        "guest_email": "maya@example.com",
        "room_number": "R7",
        "check_in": "2026-11-12",
        "check_out": "2026-11-14",
    })
    reservation_id = booked.json()["reservation_id"]

    accepted = client.put(
        f"/reservations/{reservation_id}/special-request",
        json={"machine_id": "A", "special_request": "Quiet room", "version": {}},
    )
    assert accepted.status_code == 200
    assert accepted.json()["version"] == {"A": 1}

    stale = client.put(
        f"/reservations/{reservation_id}/special-request",
        json={"machine_id": "A", "special_request": "Old edit", "version": {}},
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "VersionStale"

    clash = client.put(
        f"/reservations/{reservation_id}/special-request",
        json={"machine_id": "B", "special_request": "Ground floor", "version": {"B": 1}},
    )
    assert clash.status_code == 409
    assert clash.json()["detail"]["code"] == "EditClash"
    assert len(fresh_service.clashes) == 1
