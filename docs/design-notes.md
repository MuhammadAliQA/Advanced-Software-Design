# Dizayn eslatmalari

## P03 talablar va model
- Qoidalar R1–R6 `requirements.md` da; booking oralig'i `[check_in, check_out)`.
- `DateRange`, `Reservation`, `BookingService` va `ReservationStore` domen modelining asosiy qismlari.
- Bron saqlangandan keyin tasdiqnoma yuboriladi; xabar xatosi bronni bekor qilmaydi.

## P04 refaktoring
- BookingService saqlash va xabar yuborishni interfeys/Protocol orqali oladi.
- Qayta tuzish xatti-harakatni o'zgartirmaydi; 8 ta unit/API testi va modul chegaralari tekshiriladi.
- Xabar xatosi saqlangan bronni o'chirmaydi (R6).

## P03 The race
- Dastlabki `check-then-save` oqimida ikki so'rov bir vaqtda xonani bo'sh deb ko'rib, ikkalasi ham saqlashi mumkin edi.
- Bu holat R3 dagi yagona tasdiqlangan bron invariantini buzadi; aniq DB interleaving `docs/interleaving.md` da.
- Hozirgi yechim P09 GiST exclusion constraint; `python main.py --race` va HTTP race vositasi bitta g'olibni tekshiradi.

## What our code breaks
- BookingService konkret saqlash va email implementatsiyalariga bog'liq bo'lsa, storage yoki transport almashishi uchun booking qoidalarini o'zgartirishga to'g'ri keladi.
- Interfeyslar va fake sender bu bog'liqlikni teskari qiladi; Notifications ichki klasslari Reservations modulidan yashirilgan.

## P04 Proof
- Xulq-atvor testlari: bron, clash, adjacent stay, invalid dates, cancel, confirmation, failed notification, SMS.
- `lint-imports`: Reservations faqat public contracts ishlatadi; 3 modul chegarasi saqlangan.

## P06 dizayn eslatmalari
- To'rtta modul: rooms, reservations, payments, notifications
- Modullar orasidagi chegaralar pyproject.toml da, lint-imports tekshiradi
- BookingService faqat ochiq kontraktlarni ishlatadi
- InMemoryReservationStore — xotirada ro'yxat

## P07 dizayn eslatmalari
- FastAPI — HTTP so'rovlari uchun
- PostgreSQL 18 Docker da — bronlar saqlanadi
- PostgresRoomCatalog va PostgresReservationStore — xotiradagi ro'yxat o'rniga
- `/openapi.yaml` — API shartnomasi brauzerda ko'rinadi
- Qayta ishga tushirganda Maya ning broni saqlanib qoladi

## P08 dizayn eslatmalari
- Redis 8 Docker da — qidiruv natijalari keshlanadi
- AvailabilityCache: cache-aside strategiyasi
  - Kalit: `availability:v{version}:{check_in}:{check_out}`
  - TTL: 30 soniya
  - Invalidatsiya: POST yoki DELETE dan keyin versiya oshiriladi
- Bronlash HECH QACHON keshni o'qimaydi — PostgreSQL haqiqat manbai
- GET /stats — DB so'rovlari sonini ko'rsatadi (o'lchov uchun)
- Issiq kalit muammosi: 31 dek — 2 yanv qidirsa, bir kalit barcha so'rovni oladi
  - Keyingi toriqish: POST /reservations va PostgreSQL

## P09 parallel bronlar
- Ilova pre-check'i foydalanuvchiga aniq javob beradi, ammo yagona himoya emas.
- `reservations_no_overlap` GiST exclusion constraint bir xona/kechada faqat bitta confirmed bronni DB qatlamida kafolatlaydi.
- Store har insertdan oldin xona qatorini `FOR UPDATE` bilan qulflaydi; bu bir xona uchun ilova yozuvlarini ketma-ketlashtirib exclusion deadlocklarini oldini oladi.
- `reservation_ids` sequence raqam to'qnashuvini oldini oladi; `tools/race_load.py` 100 parallel juftlikning har birida bir g'olibni tasdiqladi.
- Race vositasi va natijalari `docs/interleaving.md` da.

## P10 notification navbati
- Bitta worker va chegaralangan xotira navbati; to'lgan navbat xabarni hisoblab rad etadi, bronni emas.
- `GET /stats`: accepted, rejected, completed, queued counterlari.
- Toza shutdown navbatni bo'shatadi; process crashdan keyingi yetkazib berish kafolatlanmaydi.

## P11 idempotency
- `Idempotency-Key` va canonical request hash bitta PostgreSQL transaction'da bron bilan yoziladi.
- Xuddi shu kalit/body asl javobni takrorlaydi; boshqa body 422 oladi.
- Kalitsiz klientlarda P10 javobi saqlanadi.

## P12 replica o'qishlari
- Yozuvlar primary'da; booking page va cache miss replica'dan o'qishi mumkin.
- Oxirgi write cookie'si 5 soniya o'sha qurilma o'qishlarini primary'ga yo'naltiradi.
- Replica ulanishi ishlamasa read primary'da takrorlanadi; DB o'qish javobida `Hotel-Read-From` bor.
- Replica lag va sync/async to'xtash tajribalari natijalari `docs/replica-lag.md` da.

## After (P07)
- Tekshiruvlar: joriy loyiha `pytest -q` bilan 32 testdan o'tdi; `lint-imports` 3 modul chegarasini tasdiqladi.
- Yetti asosiy HTTP holati real PostgreSQL bilan tekshirildi; so'rov/javob misollari `docs/api-check.md` da.
- R103 bronini API qayta ishga tushirilgandan keyin ham booking page orqali o'qib, PostgreSQL saqlanishi tasdiqlandi.

## After (P08)
- Tekshiruvlar: demo va parallel bronlash namoyishi ishladi; stale-result holati va versiya oshirish orqali invalidatsiya `docs/cache-experiment.md` da bayon qilingan.
- 1 000 qidiruv: keshsiz 69.4 ms o'rtacha / 98.1 ms p95 / 2 000 DB so'rovi; Redis bilan 5.6 ms / 5.1 ms / 2 DB so'rovi.
- Bron yoki bekor qilishdan so'ng cache versiyasi oshadi; eski stale-result holati yangi kalit bilan chetlab o'tiladi.

# P12b design notes

- Hotel PostgreSQL bronlarni, `payments` PostgreSQL esa hisoblar va depozitlarni saqlaydi; stavka har kechaga 120 EUR.
- `PostgresTwoPhaseCommitter` ikki mustaqil participant transaction’ini tayyorlaydi, so‘ng `decisions` jadvalida durable `commit` yozadi va yangi ulanishlardan `COMMIT PREPARED` yuboradi.
- Hotel, replica va payments PostgreSQL serverlarida `max_prepared_transactions=10`. Prepared transaction’lar lock’larni ushlab turadi; 10 ta limitdan oshsa prepare muvaffaqiyatsiz bo‘ladi.
- Idempotency replay to‘lovni takrorlamaydi; cancellation faqat hotel bazasiga tegadi.
- `402 DepositDeclined` balans yetarli bo‘lmaganda; `503 NotBooked` qarordan oldingi DB xatosida; `503 CommitInDoubt` durable qarordan keyin phase two tugallanmasa; `503 RecoveryRequired` abort cleanup tugallanmasa qaytadi.
- `HOTEL_CRASH_BETWEEN_PHASES=1` laboratoriya uchun process’ni durable qarordan keyin to‘xtatadi. Operator `docs/two-databases.md` bo‘yicha ikkala prepared transaction’ni commit qiladi.
- `db/migrate_p12b.sql` mavjud P12 hotel volume’iga qaror jurnalini qo‘shadi; yangi payments volume `db/payments.sql` ni init’da bajaradi.
- `tools/commit_cost.py` 20 warmup va 200 o‘lchovli iteration bilan sequential commit’ni 2PC bilan taqqoslaydi.

# P12c design notes

- Booking endi ikki bazali 2PC emas, hotel'dagi `saga_runs` holat mashinasi va alohida card-company charge/refund amallari bilan bajariladi. Xona `Pending` hold holatida ham overlap constraint bilan band.
- Card amallari `c-<reservation>` va `r-<reservation>` request ID’lari bilan idempotent. Boshlang‘ich crash yoki timeout’da restart recovery ayni ID bilan so‘rovni takrorlaydi.
- `Confirmed` holati va `outbox` note bitta hotel transaction’da commit qilinadi. Relay Redis Stream `notes` ga avval publish, keyin `sent=true` qiladi; publish/commit orasidagi crash duplicate note yaratishi mumkin, email handler `emails.note_id` bilan dedupe qiladi.
- Refund rad etilsa saga `Stuck` bo‘lib qoladi va `GET /sagas/stuck` operatorning in-tray ro‘yxatini beradi. `HOTEL_SAGA_CRASH_AFTER_CHARGE=1` charge’dan keyin recovery tajribasi uchun.
- Special request tahrirlari `{A:n, B:m}` version vector bilan taqqoslanadi. Eskirgan tahrir `VersionStale`; bir-biriga nisbatan oldin/keyin bo‘lmagan tahrirlar `clashes` jadvalida ikkala qiymat bilan saqlanadi.
- Hotel va card-company ishlari bitta transaction bo‘lmagani uchun outbox va saga bilan yakuniy izchillik tanlangan. Bitta bazadagi xona overlap, reservation va outbox invarianti lokal transaction/constraint’da qoladi.
- Mavjud volume’lar `db/migrate_p12c.sql` va `db/migrate_payments_p12c.sql` orqali app startup’da idempotent tarzda yangilanadi; volumesiz `docker compose down -v` shart emas.
