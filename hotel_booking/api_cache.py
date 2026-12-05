"""P08 — AvailabilityCache: qidiruv natijalarini Redis da saqlaydi.

Kesh strategiyasi: cache-aside (lazy population).
Kalit formati : availability:v{version}:{check_in}:{check_out}
TTL            : 30 soniya
Versiya kaliti : availability:version  (INCR bilan oshiriladi)

Invalidatsiya qoidasi:
  - Har bir muvaffaqiyatli POST yoki DELETE availability:version ni oshiradi.
  - Shuning uchun eski kesh kalitlari yangi so'rovlarga mos kelmaydi → avtomatik o'tkazib yuboriladi.
  - Bronlash HECH QACHON keshni o'qimaydi — PostgreSQL haqiqat manbai.
"""
from __future__ import annotations

import json

import redis

from hotel_booking.rooms import Room


VERSION_KEY = "availability:version"
TTL_SECONDS = 30


class AvailabilityCache:
    def __init__(self, client: redis.Redis) -> None:
        self._r = client

    # ------------------------------------------------------------------ #
    #  Joriy versiyani o'qish
    # ------------------------------------------------------------------ #
    def _version(self) -> int:
        v = self._r.get(VERSION_KEY)
        return int(v) if v is not None else 0

    def _key(self, check_in: str, check_out: str) -> str:
        return f"availability:v{self._version()}:{check_in}:{check_out}"

    # ------------------------------------------------------------------ #
    #  Keshdan o'qish
    # ------------------------------------------------------------------ #
    def get(self, check_in: str, check_out: str) -> list[Room] | None:
        """Keshda topilsa — xonalar ro'yxati; topilmasa — None (miss)."""
        raw = self._r.get(self._key(check_in, check_out))
        if raw is None:
            return None
        data: list[dict] = json.loads(raw)
        return [Room(number=d["number"], type=d["type"]) for d in data]

    # ------------------------------------------------------------------ #
    #  Keshga yozish
    # ------------------------------------------------------------------ #
    def set(self, check_in: str, check_out: str, rooms: list[Room]) -> None:
        """PostgreSQL dan kelgan natijani 30 soniyaga saqlaydi."""
        payload = json.dumps([{"number": r.number, "type": r.type} for r in rooms])
        self._r.set(self._key(check_in, check_out), payload, ex=TTL_SECONDS)

    # ------------------------------------------------------------------ #
    #  Invalidatsiya — versiyani oshirish
    # ------------------------------------------------------------------ #
    def invalidate(self) -> None:
        """POST yoki DELETE muvaffaqiyatli bo'lgandan keyin chaqiriladi.

        INCR atomik: hech qachon eski versiya bilan yangi kalit mos kelmaydi.
        Muammo: availability:version hech qachon o'chirilmaydi (kichik xotira sarfi).
        """
        self._r.incr(VERSION_KEY)
