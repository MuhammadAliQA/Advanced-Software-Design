"""P08 — O'lchov vositasi: qidiruv tezligini o'lchaydi.

Ishga tushirish:
  python tools/measure.py

Nima qiladi:
  1. /stats dan oldingi DB so'rovlari sonini oladi
  2. 1 000 ta GET /rooms/available?check_in=2026-11-12&check_out=2026-11-14 yuboradi
  3. O'rtacha vaqt va p95 ni hisoblaydi
  4. /stats dan keyingi DB so'rovlari sonini oladi va farqni ko'rsatadi

Natija docs/cache-experiment.md ga yoziladi.
"""
from __future__ import annotations

import statistics
import time

import httpx

BASE_URL = "http://localhost:5080"
SEARCH_URL = f"{BASE_URL}/rooms/available?check_in=2026-11-12&check_out=2026-11-14"
STATS_URL = f"{BASE_URL}/stats"
N = 1_000


def measure() -> None:
    print(f"O'lchov boshlandi: {N} ta qidiruv so'rovi...")
    print(f"URL: {SEARCH_URL}\n")

    # Oldingi statistikani o'qi
    try:
        before = httpx.get(STATS_URL, timeout=5).json()
        db_before = before["db_query_count"]
        cache_enabled = before["cache_enabled"]
    except Exception as e:
        print(f"XATO: /stats dan o'qib bo'lmadi: {e}")
        print("   Ilova ishlamoqdami? python main.py")
        return

    cache_text = "yoqilgan" if cache_enabled else "o'chirilgan"

    print(f"Kesh holati  : {cache_text}")
    print(f"DB so'rovlari (oldin): {db_before}\n")

    # 1 000 ta so'rov
    latencies: list[float] = []
    errors = 0

    with httpx.Client(timeout=10) as client:
        for i in range(N):
            start = time.perf_counter()
            try:
                r = client.get(SEARCH_URL)
                if r.status_code != 200:
                    errors += 1
            except Exception:
                errors += 1
            elapsed_ms = (time.perf_counter() - start) * 1000
            latencies.append(elapsed_ms)

            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{N} so'rov yuborildi...")

    # Keyingi statistikani o'qi
    after = httpx.get(STATS_URL, timeout=5).json()
    db_after = after["db_query_count"]
    db_used = db_after - db_before

    # Natijalar
    sorted_lat = sorted(latencies)
    avg_ms = statistics.mean(latencies)
    p95_ms = sorted_lat[int(N * 0.95) - 1]
    p99_ms = sorted_lat[int(N * 0.99) - 1]

    print(f"\n{'=' * 50}")
    print(f"NATIJALAR ({N} ta so'rov)")
    print(f"{'=' * 50}")
    print(f"O'rtacha vaqt   : {avg_ms:.1f} ms")
    print(f"p95             : {p95_ms:.1f} ms")
    print(f"p99             : {p99_ms:.1f} ms")
    print(f"Xatolar         : {errors}")
    print(f"DB so'rovlari   : {db_used} ({db_before} -> {db_after})")
    print(f"Kesh holati     : {cache_text}")
    print(f"{'=' * 50}")

    # S1 tekshiruvi
    if p95_ms <= 1000:
        print(f"S1 PASS: p95 = {p95_ms:.1f} ms <= 1 000 ms")
    else:
        print(f"S1 FAIL: p95 = {p95_ms:.1f} ms > 1 000 ms")

    print(f"\ncache-experiment.md uchun:")
    mode = "Cache-aside, TTL 30 s" if cache_enabled else "Keshsiz"
    print(f"| {mode} | {avg_ms:.1f} ms | {p95_ms:.1f} ms | {db_used} |")


if __name__ == "__main__":
    measure()