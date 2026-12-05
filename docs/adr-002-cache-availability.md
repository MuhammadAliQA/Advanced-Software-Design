# ADR-002: Bo'sh xonalar uchun kesh siyosati

**Holat:** Qabul qilingan  
**Sana:** 2026-11-07  
**Muallif:** P08 jamoasi

---

## Kontekst

P07 da har bir `GET /rooms/available` so'rovi PostgreSQL ga har bir xona uchun alohida
so'rov yuboradi. 40 xona va sekundiga 3.3 qidiruv bilan pik vaqtda **133 so'rov/soniya**
ma'lumotlar bazasiga tushadi (docs/capacity.md).

docs/cache-experiment.md dagi o'lchov keshning p95 va o'rtacha vaqtni sezilarli
kamaytirganini ko'rsatdi.

---

## Qaror

**Cache-aside** strategiyasi qo'llaniladi:

| Parametr | Qiymat |
|----------|--------|
| Kesh turi | Redis 8 |
| Kalit | `availability:v{version}:{check_in}:{check_out}` |
| TTL | 30 soniya |
| Invalidatsiya | Har bir POST yoki DELETE muvaffaqiyatli bo'lgandan keyin `availability:version` INCR |
| Haqiqat manbai | PostgreSQL (doim) |

**Muhim qoida:** Bronlash operatsiyasi (`POST /reservations`) **HECH QACHON** keshni
o'qimaydi — to'g'ridan-to'g'ri PostgreSQL dan tekshiradi. Bu ikki marta bronlanishni
oldini oladi.

---

## Versiyalangan kalit

```
availability:version  = 1          (Redis da INCR bilan oshiriladi)
availability:v1:2026-11-12:2026-11-14  = [...xonalar JSON...]  TTL 30s
```

Invalidatsiyadan keyin `version = 2`, eski `v1:...` kalitlar yangi so'rovlarga
mos kelmaydi → avtomatik o'tkazib yuboriladi. Eski kalitlar TTL tugagach o'chiriladi.

---

## Oqibatlar

### Yaxshi
- DB yuklanishi sezilarli kamayadi (1 000 qidiruv = 2 DB so'rov, keshsizda 2 000)
- S1 (p95 ≤ 1 soniya) va S6 (20% kamroq energiya) talablari bajariladi
- Bronlash xavfsiz: PostgreSQL haqiqat manbai bo'lib qoladi

### Qabul qilingan xatarlar
- **Eskirgan natija**: 30 soniyalik TTL ichida qidiruvda band xona ko'rinishi mumkin.
  Lekin bron qilishda 409 oladi — foydalanuvchi xabardor qilinadi.
- **Issiq kalit**: Ommabop sanalar (bayramlar) bitta kalitda ko'p so'rov oladi.
  Hozircha qabul qilinadi; kelajakda: local in-process kesh yoki shard.
- **Redis nosozligi**: `main.py` Redis ulanmasa keshsiz ishlashda davom etadi.
  PostgreSQL to'g'ri ishlashda qoladi.

---

## Muqobil variantlar ko'rib chiqildi

| Variant | Rad etish sababi |
|---------|-----------------|
| Write-through kesh | Murakkab, bronlash ham keshni yozishi kerak |
| Faqat TTL, invalidatsiyasiz | 30 soniya uchun juda ko'p eskirgan natija |
| Kesh yo'q | p95 talabini bajarmasligi mumkin |

---

## ADR-001 bilan bog'liqlik

ADR-001 (Modulli monolit) chegaralarini buzmaymiz:
- `AvailabilityCache` (`hotel_booking/api_cache.py`) — API qatlamida
- Hech bir modul (rooms, reservations, ...) keshni to'g'ridan-to'g'ri chaqirmaydi
