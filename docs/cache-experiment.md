# Kesh tajribasi (P08)

Sana: 2026-12-05
Qidiruv: `GET /rooms/available?check_in=2026-11-12&check_out=2026-11-14`
So'rovlar soni: 1 000

## O'lchov natijalari

Docker Desktop orqali PostgreSQL 18 va Redis 8 bilan, `python main.py` lokal API
jarayonida o'lchandi. Cache-aside natijasidan oldin Redis DB tozalandi; birinchi
so'rov cache miss, qolganlari hit bo'ldi. Har ikkala yugurishda xatolar soni 0.

| Holat | O'rtacha (ms) | p95 (ms) | DB so'rovlari |
|-------|---------------|----------|---------------|
| Keshsiz | 69.4 | 98.1 | 2 000 |
| Cache-aside, TTL 30 s | 5.6 | 5.1 | 2 |

> **Qayta o'lchash:** har bir holatda avval `main.py` ni to'xtating, so'ng kerakli
> Redis holatini tanlang va ilovani qayta ishga tushiring. Redis o'chirilgan paytda
> ilova ishga tushsa, `/stats` `cache_enabled: false` ko'rsatadi.
> 1. `docker compose stop cache`; ilovani qayta ishga tushiring; `python tools/measure.py`.
> 2. `docker compose start cache`; ilovani qayta ishga tushiring; `python tools/measure.py`.

---

## Eskirgan natija (P08, 5-qadam)

**Stsenariy:**

1. Qidiruv: `GET /rooms/available?check_in=2026-11-12&check_out=2026-11-14`
   → Javob: R7, R8 (keshga yozildi)

2. Maya R7 ni bron qildi: `POST /reservations` (maya-r7.json)
   → 201, R101; **kesh invalidatsiya qilinmagan (6-qadamdan oldin)**

3. Yana qidiruv: `GET /rooms/available?check_in=2026-11-12&check_out=2026-11-14`
   → Javob: R7, R8 — **ESKIRGAN!** (keshdan olindi, R7 hali ko'rinmoqda)

4. Omar R7 ni bron qilmoqchi: `POST /reservations` (omar-r7.json)
   → **409 Conflict** — chunki bronlash PostgreSQL dan o'qiydi, keshdan emas

**Nima yuz berdi:** Kesh eskirgan natija ko'rsatdi, lekin bronlash to'g'ri ishladi.
Bu cache-aside ning klassik muammosi: qidiruvchi R7 ni band emas deb ko'radi,
lekin uni bron qilmoqchi bo'lsa, 409 oladi.

---

## Invalidatsiya (P08, 6-qadam)

Har bir muvaffaqiyatli POST va DELETE dan keyin `availability:version` oshiriladi.
Yangi kalit: `availability:v{version+1}:{ci}:{co}` — eski kesh kalitlari mos kelmaydi.

**Tekshirish:**
1. Qidiruv → kesh to'ladi (kalit `availability:v0:...`)
2. Maya R7 bron qiladi → versiya `v1` ga o'tdi
3. Yana qidiruv → `v1` uchun keshda yo'q → PostgreSQL dan o'qildi → faqat R8
4. `redis-cli keys "availability:*"` → `availability:version = 1`, `availability:v1:...`

---

## Issiq kalit (P08, 7-qadam)

**Stsenariy:** Barcha mehmonlar 31 dek — 2 yanv qidirsa, faqat **bitta Redis kaliti** barcha
1 000 so'rovni oladi: `availability:v{n}:2026-12-31:2027-01-02`.

**Keyingi toriqish:** Kesh issiq kalitni boshqaradi, ammo muvaffaqiyatli bo'lsa,
barcha bronlar `POST /reservations` va PostgreSQL ga boriladi.
Redis ning yechimi: keyingi P da connection pooling yoki read replica.
