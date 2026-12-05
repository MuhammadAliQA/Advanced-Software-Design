# API tekshiruvi (P07)

Ilova ishlamoqda: `python main.py`
Barcha buyruqlar Windows PowerShell / cmd da ishlaydi.

Agar host'da 5432 portini boshqa PostgreSQL ishlatayotgan bo'lsa, Compose primary
uchun bo'sh port tanlang va appni shu port bilan ishga tushiring:
```powershell
$env:HOTEL_DB_PORT = "5434"
docker compose up -d
python main.py
```

---

## 1. Bo'sh xonalarni qidirish → 200

```
curl.exe http://localhost:5080/rooms/available?check_in=2026-11-12^&check_out=2026-11-14
```

**Kutilgan javob:**
```json
[
  {"number": "R7", "type": "Standard"},
  {"number": "R8", "type": "Deluxe"}
]
```

---

## 2. Maya R7 ni bron qiladi → 201

```
curl.exe -X POST http://localhost:5080/reservations -H "Content-Type: application/json" -d @docs/requests/maya-r7.json
```

**Kutilgan javob:**
```json
{"reservation_id": "R101", "guest_name": "Maya", "room_number": "R7", "check_in": "2026-11-12", "check_out": "2026-11-14"}
```

---

## 3. Omar R7 ni bron qilmoqchi — band → 409

```
curl.exe -X POST http://localhost:5080/reservations -H "Content-Type: application/json" -d @docs/requests/omar-r7.json
```

**Kutilgan javob (409):**
```json
{"detail": "R7 bu muddatga band"}
```

---

## 4. Noto'g'ri sanalar → 400

```
curl.exe "http://localhost:5080/rooms/available?check_in=2026-11-14&check_out=2026-11-12"
```

**Kutilgan javob (400):**
```json
{"detail": "check_out kirish sanasidan keyin bo'lishi kerak"}
```

---

## 5. R7 bron qilingandan keyin qidiruv — faqat R8 ko'rinadi → 200

```
curl.exe http://localhost:5080/rooms/available?check_in=2026-11-12^&check_out=2026-11-14
```

**Kutilgan javob:**
```json
[{"number": "R8", "type": "Deluxe"}]
```

---

## 6. Maya R101 ni bekor qiladi → 204

```
curl.exe -X DELETE http://localhost:5080/reservations/R101
```

**Kutilgan javob:** 204 (bo'sh tanasi)

---

## 7. Mavjud bo'lmagan bronni bekor qilish → 404

```
curl.exe -X DELETE http://localhost:5080/reservations/R999
```

**Kutilgan javob (404):**
```json
{"detail": "Bron R999 topilmadi"}
```

---

## 8. P08: Statistika → 200

```
curl.exe http://localhost:5080/stats
```

**Kutilgan javob:**
```json
{
  "db_query_count": 5,
  "cache_enabled": true,
  "notificationsAccepted": 0,
  "notificationsRejected": 0,
  "notificationsCompleted": 0,
  "notificationsQueued": 0
}
```
Counter qiymatlari jarayon ishlashi davomida o'zgaradi.

---

## 9. Qayta ishga tushirgandan keyin tekshirish

Ilova to'xtatildi (`Ctrl+C`) va qayta ishga tushirildi.
Maya ning R101 broni bazada saqlanib qoldi:

```
curl.exe http://localhost:5080/rooms/available?check_in=2026-11-12^&check_out=2026-11-14
```

Javob: faqat R8 ko'rinadi (R7 hali ham band).

---

## 10. P11: xavfsiz retry

Bir xil kalit va bir xil body bilan qayta yuborish bir xil `reservation_id` va 201 qaytaradi:

```powershell
curl.exe -i -X POST http://localhost:5080/reservations `
  -H "Content-Type: application/json" `
  -H "Idempotency-Key: booking-maya-001" `
  --data-binary "@docs/requests/maya-r7.json"
```

Xuddi shu kalit bilan boshqa xona/sana body yuborilsa, javob 422 bo'ladi.

## 11. P12: booking page va read-your-writes

Cookie jar bilan Maya o'z booking page'ini primary'dan oladi; cookie'siz o'quvchi replica'dan javob oladi:

```powershell
curl.exe -i -c maya-cookies.txt -X POST http://localhost:5080/reservations `
  -H "Content-Type: application/json" --data-binary "@docs/requests/maya-r8.json"
curl.exe -i -b maya-cookies.txt http://localhost:5080/reservations/R101
```

`Hotel-Read-From` header qaysi database javob berganini ko'rsatadi. Yozuvdan 5 soniya o'tgach
cookie o'qishni replica'ga yo'naltiradi; Redis cache hit esa database header'ini bermaydi.

Booking page javobi:
```json
{"id":"R101","guestName":"Maya","room":"R7","checkIn":"2026-11-12","checkOut":"2026-11-14","status":"Confirmed"}
```

## Docker-backed checks

Docker Desktop orqali 2026-12-05 da PostgreSQL 18, streaming replica va Redis 8 bilan
API, persistence, idempotency, exclusion constraint, replica read/fallback va bounded
queue tekshirildi. Bu muhitda 5432 portini lokal PostgreSQL ishlatgani uchun Compose
primary `HOTEL_DB_PORT=5434` bilan ishga tushirildi. Cache va replica o'lchovlari:
`docs/cache-experiment.md`, `docs/replica-lag.md`, `docs/queue-trace.md`.

Parallel bronlarni 100 mustaqil juftlik bilan ham tekshirish:
```powershell
$env:HOTEL_RACE_PAIRS = "100"
$env:HOTEL_RACE_BATCH_SIZE = "10"
python tools/race_load.py
```
Har juftlikda aynan bitta 201 va bitta 409, ma'lumotlar bazasida bitta confirmed
bron kutiladi; vosita test bronlarini yakunda bekor qiladi.
