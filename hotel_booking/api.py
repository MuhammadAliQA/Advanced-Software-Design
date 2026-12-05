"""P07/P08 — FastAPI yo'riqchisi.

Endpointlar:
  GET  /rooms/available          — bo'sh xonalar (P08: Redis kesh)
  POST /reservations             — xona bron qilish
  DELETE /reservations/{id}      — bronni bekor qilish
  GET  /stats                    — P08: DB so'rovlari soni va kesh holati
  GET  /openapi.yaml             — API shartnomasi
"""
from __future__ import annotations

import hashlib
import math
import threading
from datetime import date
from pathlib import Path
from typing import Annotated, Callable

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from hotel_booking.api_reads import ReadAnswer, ReadFrom, ReadRouter, ReadYourWrites
from hotel_booking.notifications import NotificationCounts
from hotel_booking.reservations import BookingResult, BookingService, DateRange, Guest
from hotel_booking.rooms import Room

# ------------------------------------------------------------------ #
#  P08: DB so'rovlari global hisoblagichi (thread-xavfsiz)
# ------------------------------------------------------------------ #
_query_lock = threading.Lock()
_db_query_count: int = 0


def increment_query_count() -> None:
    global _db_query_count
    with _query_lock:
        _db_query_count += 1


def get_query_count() -> int:
    with _query_lock:
        return _db_query_count


def reset_query_count() -> None:
    global _db_query_count
    with _query_lock:
        _db_query_count = 0


# ------------------------------------------------------------------ #
#  FastAPI ilovasi
# ------------------------------------------------------------------ #
app = FastAPI(
    title="Hotel Booking API",
    version="1.6.0",
    description="P12c — Hotel booking with a saga, transactional outbox, and version-vector edits",
)

# Bu o'zgaruvchilar main.py tomonidan inject qilinadi
_service: BookingService | None = None
_cache = None   # AvailabilityCache | None
_read_router: ReadRouter | None = None
_own_writes = ReadYourWrites()
_notification_counts_provider: Callable[[], NotificationCounts] | None = None
_saga_provider = None


def set_service(service: BookingService) -> None:
    global _service
    _service = service


def set_cache(cache) -> None:
    global _cache
    _cache = cache


def set_read_router(router: ReadRouter | None) -> None:
    global _read_router
    _read_router = router


def set_read_your_writes(read_your_writes: ReadYourWrites) -> None:
    global _own_writes
    _own_writes = read_your_writes


def set_notification_counts_provider(
    provider: Callable[[], NotificationCounts] | None,
) -> None:
    global _notification_counts_provider
    _notification_counts_provider = provider


def set_saga_provider(provider) -> None:
    global _saga_provider
    _saga_provider = provider


def read_from(
    wanted: ReadFrom,
    work: Callable[[BookingService], object],
) -> ReadAnswer:
    if _read_router is not None:
        return _read_router.run(wanted, work)
    return ReadAnswer(work(get_service()), ReadFrom.PRIMARY)


def get_service() -> BookingService:
    if _service is None:
        raise RuntimeError("Service ulanmagan")
    return _service


# ------------------------------------------------------------------ #
#  Pydantic modellari
# ------------------------------------------------------------------ #
class ReservationRequest(BaseModel):
    guest_name: str
    guest_email: str
    room_number: str
    check_in: date
    check_out: date


class ReservationResponse(BaseModel):
    reservation_id: str
    guest_name: str
    room_number: str
    check_in: date
    check_out: date


class RoomResponse(BaseModel):
    number: str
    type: str


class StatsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    db_query_count: int
    cache_enabled: bool
    notifications_accepted: int = Field(alias="notificationsAccepted")
    notifications_rejected: int = Field(alias="notificationsRejected")
    notifications_completed: int = Field(alias="notificationsCompleted")
    notifications_queued: int = Field(alias="notificationsQueued")


class SpecialRequestEdit(BaseModel):
    machine_id: str = Field(pattern="^[AB]$")
    special_request: str = Field(max_length=500)
    version: dict[str, int]


class SpecialRequestResult(BaseModel):
    special_request: str
    version: dict[str, int]


# ------------------------------------------------------------------ #
#  Endpointlar
# ------------------------------------------------------------------ #

@app.get("/", include_in_schema=False)
def api_home() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get(
    "/rooms/available",
    response_model=list[RoomResponse],
    summary="Bo'sh xonalarni qidirish",
    description="Berilgan muddatga bo'sh bo'lgan xonalar ro'yxatini qaytaradi. "
                "P08: natija 30 soniyaga Redis da keshlanadi.",
)
def search_available_rooms(
    check_in: Annotated[date, Query(description="Kirish sanasi (YYYY-MM-DD)")],
    check_out: Annotated[date, Query(description="Chiqish sanasi (YYYY-MM-DD)")],
    request: Request,
    response: Response,
    service: BookingService = Depends(get_service),
) -> list[RoomResponse]:
    if check_out <= check_in:
        raise HTTPException(status_code=400, detail="check_out kirish sanasidan keyin bo'lishi kerak")

    ci_str = check_in.isoformat()
    co_str = check_out.isoformat()

    # P08: Avval keshni tekshir
    if _cache is not None:
        cached = _cache.get(ci_str, co_str)
        if cached is not None:
            return [RoomResponse(number=r.number, type=r.type) for r in cached]

    # Keshda yo'q — P12: o'qish yo'naltirgichi tanlagan bazadan o'qi.
    stay = DateRange(check_in, check_out)
    answer = read_from(
        _own_writes.choose(request.cookies.get(ReadYourWrites.COOKIE_NAME)),
        lambda read_service: read_service.find_free_rooms(stay),
    )
    rooms = answer.value
    response.headers["Hotel-Read-From"] = answer.source.value

    # P08: Keshga yoz
    if _cache is not None:
        _cache.set(ci_str, co_str, rooms)

    return [RoomResponse(number=r.number, type=r.type) for r in rooms]


@app.post(
    "/reservations",
    status_code=201,
    response_model=ReservationResponse,
    summary="Xona bron qilish",
    description=(
        "Har bir tun uchun 120 EUR depozit olinadi. Muvaffaqiyatli bo'lsa 201; "
        "mablag' yetarli bo'lmasa 402; xona band bo'lsa 409; database xatosida 503."
    ),
    responses={
        402: {"description": "Depozit rad etildi yoki hisobda mablag' yetarli emas"},
        503: {"description": "Booking holatini aniqlash yoki yakunlash uchun recovery kerak"},
    },
)
def create_reservation(
    body: ReservationRequest,
    response: Response,
    service: BookingService = Depends(get_service),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ReservationResponse:
    if body.check_out <= body.check_in:
        raise HTTPException(status_code=400, detail="check_out kirish sanasidan keyin bo'lishi kerak")

    # Xona katalogdan topiladi
    room = next(
        (r for r in service.rooms if r.number == body.room_number),
        None,
    )
    if room is None:
        raise HTTPException(status_code=404, detail=f"Xona {body.room_number} topilmadi")

    guest = Guest(name=body.guest_name, email=body.guest_email)
    stay = DateRange(body.check_in, body.check_out)
    request_hash = None
    if idempotency_key is not None:
        if not idempotency_key.strip():
            raise HTTPException(status_code=400, detail="Idempotency-Key bo'sh bo'lmasligi kerak")
        if len(idempotency_key) > 255:
            raise HTTPException(status_code=400, detail="Idempotency-Key 255 belgidan oshmasligi kerak")
        canonical_request = "|".join(
            (
                body.guest_name,
                body.guest_email,
                body.room_number,
                body.check_in.isoformat(),
                body.check_out.isoformat(),
            )
        )
        request_hash = hashlib.md5(
            canonical_request.encode("utf-8"), usedforsecurity=False
        ).hexdigest()
    result: BookingResult = service.reserve_idempotently(
        guest,
        room,
        stay,
        idempotency_key=idempotency_key,
        request_hash=request_hash,
    )

    if result.outcome == "InvalidDates":
        raise HTTPException(status_code=400, detail="Noto'g'ri sanalar")
    if result.outcome == "Unavailable":
        raise HTTPException(status_code=409, detail=f"{body.room_number} bu muddatga band")
    if result.outcome == "PaymentDeclined":
        raise HTTPException(status_code=402, detail="DepositDeclined")
    if result.outcome == "NotBooked":
        raise HTTPException(status_code=503, detail="NotBooked")
    if result.outcome == "CommitInDoubt":
        raise HTTPException(status_code=503, detail="CommitInDoubt")
    if result.outcome == "RecoveryRequired":
        raise HTTPException(status_code=503, detail="RecoveryRequired")
    if result.outcome == "RefundStuck":
        raise HTTPException(status_code=503, detail="RefundStuck")
    if result.idempotency_key_reused:
        raise HTTPException(
            status_code=422,
            detail="Idempotency-Key boshqa bron so'rovi uchun ishlatilgan",
        )

    # P08: Muvaffaqiyatli brondan keyin keshni invalidatsiya qil
    if _cache is not None:
        _cache.invalidate()
    response.set_cookie(
        key=ReadYourWrites.COOKIE_NAME,
        value=_own_writes.cookie_value(),
        max_age=max(0, math.ceil(_own_writes.window.total_seconds())),
        httponly=True,
        samesite="lax",
        path="/",
    )

    return ReservationResponse(
        reservation_id=result.reservation_id,
        guest_name=body.guest_name,
        room_number=body.room_number,
        check_in=body.check_in,
        check_out=body.check_out,
    )


@app.put(
    "/reservations/{reservation_id}/special-request",
    response_model=SpecialRequestResult,
    summary="Maxsus so'rovni version vector bilan tahrirlash",
    responses={
        404: {"description": "Bron topilmadi"},
        409: {"description": "Eski yoki bir vaqtdagi tahrir to'qnashuvi"},
    },
)
def edit_special_request(
    reservation_id: str,
    body: SpecialRequestEdit,
    service: BookingService = Depends(get_service),
) -> SpecialRequestResult:
    if any(value < 0 for value in body.version.values()) or set(body.version) - {"A", "B"}:
        raise HTTPException(status_code=422, detail="Version vector faqat A/B ning manfiy bo'lmagan counterlarini oladi")
    result = service.edit_special_request(
        reservation_id, body.machine_id, body.special_request, body.version
    )
    if result is None:
        raise HTTPException(status_code=404, detail=f"Bron {reservation_id} topilmadi")
    outcome, current_version = result
    if outcome == "VersionStale":
        raise HTTPException(
            status_code=409,
            detail={"code": "VersionStale", "currentVersion": current_version},
        )
    if outcome == "EditClash":
        raise HTTPException(
            status_code=409,
            detail={"code": "EditClash", "currentVersion": current_version},
        )
    if outcome != "Accepted":
        raise RuntimeError(f"Unknown special-request edit result: {outcome}")
    reservation = service.find_reservation(reservation_id)
    if reservation is None:
        raise RuntimeError(f"Reservation {reservation_id} disappeared after its edit")
    return SpecialRequestResult(
        special_request=reservation.special_request,
        version=reservation.version_vector,
    )


@app.get("/sagas/stuck", summary="Kompensatsiya kutilayotgan bronlar")
def list_stuck_sagas():
    if _saga_provider is None:
        raise HTTPException(status_code=503, detail="Saga service is not configured")
    return _saga_provider.stuck_runs()


@app.delete(
    "/reservations/{reservation_id}",
    status_code=204,
    summary="Bronni bekor qilish",
    description="Muvaffaqiyatli bo'lsa 204; topilmasa 404.",
)
def cancel_reservation(
    reservation_id: str,
    response: Response,
    service: BookingService = Depends(get_service),
) -> Response:
    cancelled = service.cancel(reservation_id)
    if not cancelled:
        raise HTTPException(status_code=404, detail=f"Bron {reservation_id} topilmadi")

    # P08: Bekor qilishdan keyin keshni invalidatsiya qil
    if _cache is not None:
        _cache.invalidate()

    response.set_cookie(
        key=ReadYourWrites.COOKIE_NAME,
        value=_own_writes.cookie_value(),
        max_age=max(0, math.ceil(_own_writes.window.total_seconds())),
        httponly=True,
        samesite="lax",
        path="/",
    )
    response.status_code = 204
    return response


@app.get(
    "/reservations/{reservation_id}",
    summary="Bron tafsilotlarini ko'rish",
    responses={404: {"description": "Bron topilmadi"}},
)
def read_reservation(
    reservation_id: str,
    request: Request,
    response: Response,
    service: BookingService = Depends(get_service),
) -> JSONResponse:
    def find(read_service: BookingService) -> JSONResponse:
        found = read_service.find_reservation(reservation_id)
        if found is None:
            return JSONResponse(
                status_code=404,
                content={"detail": f"There is no reservation {reservation_id}."},
            )
        return JSONResponse(
            content={
                "id": found.id,
                "guestName": found.guest.name,
                "room": found.room.number,
                "checkIn": found.stay.check_in.isoformat(),
                "checkOut": found.stay.check_out.isoformat(),
                "status": found.status.value,
            }
        )

    answer = read_from(
        _own_writes.choose(request.cookies.get(ReadYourWrites.COOKIE_NAME)),
        find,
    )
    answer.value.headers["Hotel-Read-From"] = answer.source.value
    return answer.value


@app.get(
    "/stats",
    response_model=StatsResponse,
    summary="P08: DB so'rovlari statistikasi",
    description="O'lchov uchun: app ishga tushgandan beri PostgreSQL so'rovlari soni.",
)
def get_stats() -> StatsResponse:
    counts = (
        _notification_counts_provider()
        if _notification_counts_provider is not None
        else NotificationCounts(accepted=0, rejected=0, completed=0, queued=0)
    )
    return StatsResponse(
        db_query_count=get_query_count(),
        cache_enabled=_cache is not None,
        notifications_accepted=counts.accepted,
        notifications_rejected=counts.rejected,
        notifications_completed=counts.completed,
        notifications_queued=counts.queued,
    )


@app.get("/openapi.yaml", include_in_schema=False)
def serve_openapi_yaml() -> PlainTextResponse:
    path = Path(__file__).parent.parent / "docs" / "openapi.yaml"
    return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="application/yaml")
