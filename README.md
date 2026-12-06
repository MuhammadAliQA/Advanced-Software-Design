# Mehmonxona bronlash tizimi — shaxsiy qo‘llanma

Bu README loyihani o‘zim tez tushunish, ishga tushirish va tekshirish uchun yozilgan. Loyiha Python’da mehmonxona xonalarini qidirish va bronlash API’si bo‘lib, oddiy CRUD’dan tashqari ma’lumotlar bazasi izchilligi, parallel bronlar, qayta yuboriladigan so‘rovlar, read-replica va saga/outbox kabi arxitektura mavzularini ham namoyish qiladi.

> **Holati:** 2026-12-06 kuni 53 ta pytest testi (Docker integratsiyasi bilan), 10 ta unittest va 3 ta import-chegara tekshiruvi muvaffaqiyatli o‘tgan. Docker Desktop va Compose orqali PostgreSQL hamda Redis xizmatlari ishlatiladi.

## Mundarija

- [Nima qiladi](#nima-qiladi)
- [Arxitektura va bosqichlar](#arxitektura-va-bosqichlar)
- [Loyihaning tuzilishi](#loyihaning-tuzilishi)
- [Talablar](#talablar)
- [Ishga tushirish](#ishga-tushirish)
- [API](#api)
- [Test va tekshiruvlar](#test-va-tekshiruvlar)
- [Docker xizmatlari va portlar](#docker-xizmatlari-va-portlar)
- [Sozlamalar](#sozlamalar)
- [Nosozliklarni aniqlash](#nosozliklarni-aniqlash)
- [Cheklovlar va eslatmalar](#cheklovlar-va-eslatmalar)

## Nima qiladi

- Berilgan kirish/chiqish sanalari oralig‘ida bo‘sh xonalarni topadi.
- Bron yaratadi, bronni ID orqali ko‘rsatadi va bekor qiladi.
- Noto‘g‘ri sanalarni, band xonalarni va mavjud bo‘lmagan bron/xonalarni rad etadi.
- Bitta xona va tunlar uchun ikki marta tasdiqlangan bron bo‘lishining oldini oladi.
- Bir xil `Idempotency-Key` va bir xil so‘rov tanasini takror yuborganda avvalgi natijani qaytaradi; shu kalitni boshqa so‘rov bilan ishlatishni rad etadi.
- Xona mavjudligi natijasini Redis’da keshlaydi; bron yaratilganda yoki bekor qilinganda keshni bekor qiladi.
- Yangi bronni qisqa muddat davomida o‘sha brauzerga primary bazadan ko‘rsatadi; boshqa mos o‘qishlar PostgreSQL read-replica’dan foydalanishi mumkin.
- P12c bosqichida to‘lovni alohida PostgreSQL bazasida yuritiladigan saga bilan muvofiqlashtiradi va tasdiqnoma voqealarini transactional outbox hamda Redis Streams orqali yetkazadi.
- Maxsus so‘rovlarni version vector bilan tahrirlaydi; eskirgan yoki parallel tahrir to‘qnashuvlarini bildiradi.

Boshlang‘ich ma’lumotlar bazasida `R7` (Standard) va `R8` (Deluxe) xonalari yaratiladi. Bronlash sanasida chiqish sanasi kirish sanasidan keyin bo‘lishi shart. Bron depoziti har tun uchun 120 EUR; bu o‘quv loyihasidagi demonstratsion to‘lov oqimi.

## Arxitektura va bosqichlar

| Bosqich | Mazmuni |
|---|---|
| P03 | Talablar, dizayn yozuvlari va UML/Draw.io diagrammalari |
| P04 | `BookingService`, xona bronlash qoidalari va saqlash/xabarnoma interfeyslari |
| P05 | Sifat atributlari, manfaatdor tomonlar va bounded contextlar |
| P06 | `rooms`, `reservations`, `payments`, `notifications` modullariga ajratilgan modular monolith |
| P07 | FastAPI, PostgreSQL va OpenAPI |
| P08 | Redis availability keshi, statistika va o‘lchov ssenariylari |
| P09 | PostgreSQL exclusion constraint bilan parallel bronlardan himoya |
| P10 | Xabarnomalarni navbat/outbox worker orqali asinxron yetkazish |
| P11 | `Idempotency-Key` yordamida xavfsiz retry |
| P12 | PostgreSQL streaming read-replica, `Hotel-Read-From` va read-your-writes |
| P12b | Ikki PostgreSQL bazasi orasidagi ikki fazali commit (2PC) |
| P12c | Booking saga, kompensatsiya/recovery, transactional outbox, Redis Streams va version-vector tahrirlari |

Web ilova `main.py` orqali production’ga mo‘ljallanmagan mahalliy demonstratsiya sifatida ishga tushadi. Modullar orasidagi import qoidalari `pyproject.toml` dagi Import Linter kontraktlari bilan tekshiriladi.

## Loyihaning tuzilishi

```text
.
├── main.py                    # Web, --demo va --race ishga tushirishlari
├── hotel_booking/
│   ├── api.py                 # FastAPI endpointlari va HTTP javoblari
│   ├── api_cache.py           # Availability Redis keshi
│   ├── api_reads.py           # Primary/replica va read-your-writes
│   ├── api_retry.py           # Idempotent so‘rovlar bilan bog‘liq yordamchi kod
│   ├── reservations/          # Booking qoidalari, domen va PostgreSQL store
│   ├── rooms/                 # Xonalar katalogi
│   ├── payments/              # To‘lov kontrakti va demonstratsion provider
│   ├── notifications/         # Outbox, Redis broker, relay va email worker
│   ├── saga.py                # Booking saga va recovery
│   ├── transactions.py        # Ikki fazali commit koordinatsiyasi
│   └── schema.py              # P12c migratsiyalarini qo‘llash
├── db/                        # PostgreSQL boshlang‘ich sxemalari va migratsiyalar
├── docs/                      # Talablar, ADR, diagramma, API va tajribalar
│   └── requests/              # API uchun namuna JSON so‘rovlari
├── tools/                     # Race, burst va o‘lchov skriptlari
├── test_*.py                  # Unit, API, 2PC va P12c integratsion testlar
├── docker-compose.yml         # PostgreSQL, replica va Redis xizmatlari
├── pyproject.toml             # Python bog‘liqliklari, pytest va import lint
├── requirements.txt           # pip orqali o‘rnatish ro‘yxati
└── uv.lock                    # uv lockfile
```

Qo‘shimcha o‘qish: `docs/requirements.md`, `docs/design-notes.md`, `docs/diagrams.drawio`, `docs/openapi.yaml`, `docs/api-check.md` va `docs/adr-*.md`.

## Talablar

- Windows va PowerShell (buyruqlar quyida shu muhit uchun yozilgan).
- Python 3.12 yoki yangiroq.
- Docker Desktop, Linux konteynerlari va Docker Compose.
- Bog‘liqlik o‘rnatish uchun internet (yoki oldindan to‘ldirilgan Python/uv keshi).

## Ishga tushirish

PowerShell’da loyiha ildiz papkasiga o‘ting.

### 1. Python muhitini tayyorlash

`uv` o‘rnatilgan bo‘lsa:

```powershell
uv sync
```

Yoki standart `venv` va pip bilan:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

PowerShell skript ishga tushirishni cheklasa, virtual muhitni faollashtirmasdan ham interpreter’ni to‘liq yo‘li bilan chaqirish mumkin: `.\.venv\Scripts\python.exe`.

### 2. Docker xizmatlarini ishga tushirish

Docker Desktop ochiq, engine tayyor bo‘lgach:

```powershell
docker compose up -d --wait
docker compose ps
```

`db`, `payments`, `replica`, `cache`, `broker` servislarining holati `healthy` bo‘lishini kuting.

### 3. Web API’ni ishga tushirish

```powershell
python main.py
```

API: <http://localhost:5080>
Swagger UI: <http://localhost:5080/docs>
OpenAPI YAML: <http://localhost:5080/openapi.yaml>

Jarayonni to‘xtatish uchun `Ctrl+C`. `docker compose down` konteynerlarni to‘xtatadi, lekin named volume’lardagi ma’lumotlarni saqlaydi. **`docker compose down -v` volume’larni ham o‘chiradi** — bunda mahalliy DB ma’lumotlari yo‘qoladi.

### Xotiradagi namoyishlar

Web servis yoki Docker talab qilmaydi:

```powershell
python main.py --demo
python main.py --race
```

`--demo` qidirish, bronlash, rad etish, bekor qilish va tasdiqnoma oqimini xotirada ko‘rsatadi. `--race` ikki parallel so‘rovdan faqat bittasi yutishini xotiradagi xizmatda namoyish qiladi; HTTP orqali parallel so‘rov tajribalari `tools/race_http.py` va `tools/race_load.py` da.

## API

| Method | Yo‘l | Vazifasi | Odatdagi javoblar |
|---|---|---|---|
| `GET` | `/rooms/available?check_in=YYYY-MM-DD&check_out=YYYY-MM-DD` | Bo‘sh xonalarni qidirish | `200`, noto‘g‘ri sana `400` |
| `POST` | `/reservations` | Yangi bron va depozit oqimi | `201`, band `409`, mablag‘ yetarli emas `402`, xizmat/recovery muammosi `503` |
| `GET` | `/reservations/{reservation_id}` | Bron tafsilotlarini ko‘rish | `200`, topilmasa `404` |
| `DELETE` | `/reservations/{reservation_id}` | Bronni bekor qilish | `204`, topilmasa `404` |
| `PUT` | `/reservations/{reservation_id}/special-request` | Version vector bilan maxsus so‘rovni tahrirlash | `200`, to‘qnashuv `409`, topilmasa `404` |
| `GET` | `/sagas/stuck` | Qo‘lda/recovery’da qolgan saga’larni ko‘rish | `200` yoki saga ulanmagan bo‘lsa `503` |
| `GET` | `/stats` | DB query, cache va notification hisoblagichlari | `200` |
| `GET` | `/docs` | Interaktiv API hujjati | `200` |
| `GET` | `/openapi.yaml` | YAML API shartnomasi | `200` |

Bron yaratish uchun PowerShell misoli (sanalarni kerak bo‘lsa o‘zgartiring):

```powershell
curl.exe -i -X POST http://localhost:5080/reservations `
  -H "Content-Type: application/json" `
  --data-raw '{"guest_name":"Ali","guest_email":"ali@example.com","room_number":"R7","check_in":"2027-01-12","check_out":"2027-01-14"}'
```

Qidiruv misoli:

```powershell
curl.exe -i "http://localhost:5080/rooms/available?check_in=2027-01-12&check_out=2027-01-14"
```

Xuddi shu `Idempotency-Key` va body bilan retry:

```powershell
curl.exe -i -X POST http://localhost:5080/reservations `
  -H "Content-Type: application/json" `
  -H "Idempotency-Key: ali-bron-001" `
  --data-raw '{"guest_name":"Ali","guest_email":"ali@example.com","room_number":"R7","check_in":"2027-01-12","check_out":"2027-01-14"}'
```

Bir kalit bilan boshqa body yuborilsa `422` qaytadi. Yozuvdan so‘ng API `HttpOnly` cookie beradi: shu cookie saqlangan mijozning bron o‘qishi besh soniya davomida primary’dan boradi; `Hotel-Read-From` header javob manbasini bildiradi. Availability keshidan javob qaytsa, u DB o‘qishi bo‘lmagani uchun bu header bo‘lmasligi mumkin.

So‘rov JSON namunalari `docs/requests/` ichida. P12c versiya vektori formati va to‘qnashuv javoblarini `docs/openapi.yaml` yoki `/docs` dan ko‘ring.

## Test va tekshiruvlar

### Tezkor lokal testlar

```powershell
python -m pytest -q
python -m unittest -v
lint-imports
```

Oddiy `pytest` chaqiruvi `HOTEL_P12C_TESTS=1` bo‘lmasa, Docker-backed 7 ta testni ataylab skip qiladi.

### Docker integratsion testlar

Avval Compose xizmatlarini sog‘lom holatga keltiring, so‘ng:

```powershell
$env:HOTEL_P12C_TESTS = "1"
python -m pytest -v test_p12c_integration.py
Remove-Item Env:HOTEL_P12C_TESTS
```

Yoki to‘liq suite’ni, integratsion testlarni ham qo‘shib, bir marta yugurtiring:

```powershell
$env:HOTEL_P12C_TESTS = "1"
python -m pytest -q
Remove-Item Env:HOTEL_P12C_TESTS
```

Testlar alohida guest, bron va Redis stream identifikatorlaridan foydalanib, test ma’lumotlarini yakunda tozalaydi. Testlar o‘rtasida DB sxemasi yoki xona holati buzilgan bo‘lsa, servislar holatini `docker compose ps` va loglarni `docker compose logs db payments replica broker` bilan tekshiring.

### Boshqa namoyish vositalari

```powershell
python tools/burst.py
python tools/measure.py
python tools/race_http.py
python tools/race_load.py
python tools/commit_cost.py
```

`race_http.py` va `race_load.py` ishlayotgan web API’ga murojaat qiladi. Ular band port, to‘qnash kelishi mumkin bo‘lgan test bronlari yoki mahalliy DB holatiga ta’sir qilishi mumkin; kerak bo‘lsa `tools/` ichidagi sozlamalarni avval ko‘ring. Tajriba natijalari va izohlar `docs/` ichida.

## Docker xizmatlari va portlar

| Xizmat | Vazifasi | Host porti |
|---|---|---:|
| `db` | Mehmonxona PostgreSQL primary | `5432` |
| `replica` | Asinxron PostgreSQL read-replica | `5433` |
| `payments` | To‘lovlar uchun alohida PostgreSQL | `5434` |
| `cache` | Availability keshi uchun Redis | `6379` |
| `broker` | Outbox xabarlari/Redis Streams uchun Redis | `6380` |

PostgreSQL tasvirlari 18, Redis tasvirlari 8 versiyasidan foydalanadi. Ma’lumotlar `hotel-data`, `replica-data`, `payments-data` va `broker-data` named volume’larda saqlanadi. Sxema yangi volume yaratilganda `db/` dagi SQL fayllar orqali yuklanadi; web jarayon ishga tushganda `hotel_booking/schema.py` P12c migratsiyalarini idempotent tarzda qo‘llaydi.

Port band bo‘lsa, Compose va `main.py` uchun bir xil qiymatni berish kerak. Masalan, primary PostgreSQL host portini o‘zgartirish:

```powershell
$env:HOTEL_DB_PORT = "5442"
docker compose up -d --wait
python main.py
```

To‘lov bazasi porti uchun `HOTEL_PAYMENTS_PORT` ishlatiladi. Replica/cache/broker portlari Compose faylida hozircha statik berilgan; ularni ham almashtirsangiz tegishli ilova `HOTEL_*_PORT` qiymatlarini moslang.

## Sozlamalar

| O‘zgaruvchi | Standart | Ta’siri |
|---|---:|---|
| `HOTEL_API_PORT` | `5080` | FastAPI tinglaydigan port |
| `HOTEL_DATABASE_DSN` | hosil qilingan PostgreSQL DSN | Primary ulanish satrini to‘liq almashtiradi |
| `HOTEL_DB_HOST`, `HOTEL_DB_PORT`, `HOTEL_DB_NAME`, `HOTEL_DB_USER`, `HOTEL_DB_PASSWORD` | localhost / Compose qiymatlari | Hotel DB ulanishi |
| `HOTEL_REPLICA_PORT` | `5433` | Read-replica host porti |
| `HOTEL_PAYMENTS_DATABASE_DSN` | hosil qilingan DSN | Payments DB ulanish satrini to‘liq almashtiradi |
| `HOTEL_PAYMENTS_HOST`, `HOTEL_PAYMENTS_PORT`, `HOTEL_PAYMENTS_DB_NAME`, `HOTEL_PAYMENTS_DB_USER`, `HOTEL_PAYMENTS_DB_PASSWORD` | localhost / Compose qiymatlari | Payments DB ulanishi |
| `HOTEL_REDIS_HOST`, `HOTEL_REDIS_PORT` | `localhost`, `6379` | Availability Redis |
| `HOTEL_BROKER_HOST`, `HOTEL_BROKER_PORT` | `localhost`, `6380` | Redis Streams broker |
| `HOTEL_EMAIL_SECONDS` | `0` | Demonstratsion email yuborish kechikishi |
| `HOTEL_SLOW_STEP` | `0` | Booking oqimidagi test/demo kechikishi |
| `HOTEL_READ_YOUR_WRITES_SECONDS` | `5` | Primary’dan o‘qish cookie oynasi |
| `HOTEL_SAGA_CRASH_AFTER_CHARGE` | o‘chiq | `1` bo‘lsa saga recovery/crash ssenariysini sinash uchun uzilish nuqtasini yoqadi |

Parol va boshqa maxfiy qiymatlarni faqat mahalliy environment variable yoki xavfsiz secret store’da saqlang; README yoki git’ga haqiqiy maxfiy qiymat kiritmang. Portni Compose uchun o‘zgartirsangiz, appni ishga tushiradigan ayni PowerShell sessiyasida ham shu o‘zgaruvchini saqlang.

## Nosozliklarni aniqlash

**Docker daemon ulanmayapti**

1. Docker Desktop’ni oching va Linux engine tayyor bo‘lishini kuting.
2. `docker info` va `docker compose ps` bilan tekshiring.
3. Compose’ni qayta uyg‘oting: `docker compose up -d --wait`.

**P12c testlari ishlamayapti yoki skip bo‘lyapti**

- `HOTEL_P12C_TESTS` qiymati aynan `1` ekanini tekshiring.
- `db`, `payments`, `replica`, `broker` servislarining `healthy` holatini kuting.
- Asosiy portlar boshqa dastur tomonidan band emasligini tekshiring.
- Test ulanish portlari `test_p12c_integration.py` ichida Compose host portlari bilan mos bo‘lishi kerak; zarur bo‘lsa `HOTEL_P12C_TEST_DATABASE_DSN`, `HOTEL_P12C_TEST_PAYMENTS_DSN` yoki `HOTEL_P12C_TEST_BROKER_URL` orqali o‘rnating.
- `docker compose logs --tail 100 db payments replica broker` bilan loglarni ko‘ring.

**Replica ishga tushmayapti**

Primary va replica bir xil recovery-parametrlarni talab qiladi. Joriy Compose konfiguratsiyasi replica’da `max_prepared_transactions=10` ni belgilaydi. Logda mavjud volume yoki WAL/recovery xatosi ko‘rinsa, logni o‘qing va ma’lumotni o‘chirmasdan sababini aniqlang; volume’ni ko‘r-ko‘rona o‘chirmang.

**PostgreSQL porti band**

`docker compose ps` va `Get-NetTCPConnection -LocalPort 5432` bilan port egasini aniqlang. Keyin yuqoridagi `HOTEL_DB_PORT` yo‘riqnomasini qo‘llang. Payments uchun `5434` ni alohida tekshiring.

## Cheklovlar va eslatmalar

- Bu o‘quv/demonstratsion loyiha; autentifikatsiya, real email provayderi va haqiqiy karta/to‘lov tarmog‘i integratsiyasi taqdim etilmaydi.
- Lokal email va to‘lov komponentlari arxitektura oqimini sinash uchun mo‘ljallangan; loyiha real mijoz yoki moliyaviy ma’lumot bilan ishlab chiqarishga chiqarilmasin.
- Docker’ga bog‘liq testlar real PostgreSQL va Redis servislarisiz to‘liq bajarilmaydi.
- Read-replica asinxron: boshqa qurilmadagi o‘qish darhol eng yangi yozuvni ko‘rmasligi mumkin. Read-your-writes cookie qisqa muddatga primary’dan o‘qishni majbur qiladi.
- `docs/*-experiment.md` dagi unumdorlik/lag raqamlari muallifning mahalliy muhitida olingan o‘lchovlar; production kafolati emas.
- `docs/diagrams.drawio` ni diagrams.net / Draw.io bilan ochish mumkin.
