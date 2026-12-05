# P12b — Ikki baza, bir bron va qo‘lda tiklash

Har bir yangi bron uchun depozit `120 EUR × tunlar soni`. Hotel yozuvi `hotel` bazasida, balans va to‘lov `payments` bazasida saqlanadi. Ikkala PostgreSQL ham tayyor bo‘lmaguncha hech biri ko‘rinadigan commit qilinmaydi.

## Ishga tushirish

Docker Desktop ishlayotgan bo‘lsin. Agar kompyuteringizda PostgreSQL 5432-portni egallagan bo‘lsa, PowerShell terminalida portlarni belgilang:

```powershell
$env:HOTEL_DB_PORT = "5434"
$env:HOTEL_PAYMENTS_PORT = "5435"
docker compose up -d --wait
```

Ilova terminalida ham shu ikki environment qiymatini belgilang, keyin `python main.py` ishga tushiring. Ilova ulanishlari `HOTEL_DATABASE_DSN` va `HOTEL_PAYMENTS_DATABASE_DSN` bilan alohida berilishi mumkin.

Yangi volume’da `db/init.sql` qarorlar jadvalini, `db/payments.sql` esa hisoblar va to‘lovlar jadvalini yaratadi. Mavjud P12 hotel volume’ida `init.sql` qayta bajarilmaydi; u holda quyidagini bir marta bajaring:

```powershell
docker compose exec db psql -U hotel -d hotel -f /docker-entrypoint-initdb.d/migrate_p12b.sql
```

Har uch serverda `SHOW max_prepared_transactions;` qiymati `10` bo‘lishi kerak. Toza `payments` volume’ida Maya, Omar va Nora’da 500 EUR, Ali’da 100 EUR bor. P12’dagi burst vositasi ishlashi uchun test guest hisoblari ham yaratiladi.

## Ikki commit orasidagi nosozlik

Avval oddiy, xavfli usulni ikki psql oynasida sinang. Hotel oynasida R8 uchun bron yarating va commit qiling:

```sql
BEGIN;
INSERT INTO reservations
    (id, guest_name, guest_email, room_number, check_in, check_out, status)
VALUES
    ('R901', 'Omar', 'omar@example.com', 'R8', '2026-12-24', '2026-12-25', 'Confirmed');
COMMIT;
```

Payments oynasida pulni yeching, lekin commit qilmang va `\q` bilan chiqing:

```sql
BEGIN;
UPDATE accounts SET balance = balance - 120
WHERE guest_email = 'omar@example.com' AND balance >= 120;
INSERT INTO payments VALUES ('R901', 'omar@example.com', 120);
\q
```

Endi R901 hotel’da bor, ammo Omar’ning balansi hanuz 500 EUR va `payments` qatorida R901 yo‘q. Bu usulning yarim bajarilgan natijasi. Namoyishdan keyin `DELETE FROM reservations WHERE id = 'R901';` bilan test yozuvini olib tashlang.

## Ilova orqali coordinator’ni to‘xtatish

R7, Maya va ikki kechalik sanalar uchun `docs/requests/maya-r7.json` so‘rovini yuborishdan oldin app process’ni crash rejimida ishga tushiring:

```powershell
$env:HOTEL_CRASH_BETWEEN_PHASES = "1"
python main.py
```

Coordinator ikki participant’ni `PREPARE TRANSACTION` qilgach va `decisions` jadvaliga `commit` yozgach, process’ni exit code 86 bilan to‘xtatadi; phase two bajarilmaydi. Yangi shell/psql oynalarida holatni tekshiring:

```sql
SELECT reservation_id, decision, hotel_gid, payments_gid, decided_at
FROM decisions ORDER BY decided_at DESC;

SELECT gid, database, prepared FROM pg_prepared_xacts;
SELECT locktype, mode, granted FROM pg_locks WHERE pid IS NULL;
```

`decisions` qatoridagi ikki GID qarorni yozib qo‘yadi. Tayyorgarlikdagi transaction’lar o‘z bazalarida lock’larni ushlab turadi; mehmonning so‘rovi natijasi 201 deb taxmin qilinmasligi kerak. Bu 2PC’ning blocking window’i.

`decision='commit'` bardavom bo‘lgani uchun ikkala participant’ni ham commit qiling — birini rollback qilmang. GID’larni qaror qatoridan ko‘chirib, hotel oynasida:

```sql
COMMIT PREPARED 'hotel_gid_qaror_qatoridan';
```

Payments oynasida:

```sql
COMMIT PREPARED 'payments_gid_qaror_qatoridan';
```

`pg_prepared_xacts` endi ikkala bazada ham bo‘sh bo‘lishi kerak. Bron, balans va payments qatorini qayta tekshiring. So‘ng app’ni crash flag’siz qayta ishga tushiring. Agar process qaror yozilishidan oldin to‘xtagan bo‘lsa va `decisions` qatori yo‘q bo‘lsa, `pg_prepared_xacts` dagi mos GID’larni ikkala bazada `ROLLBACK PREPARED` qiling: durable commit qarori bo‘lmasa, abort xavfsiz.

`HOTEL_CRASH_BETWEEN_PHASES` faqat bu laboratoriya uchun. O‘rnatilgan holatda har bir booking so‘rovi coordinator’ni to‘xtatadi. Uni o‘chirib, xizmatni qayta ishga tushiring.

## Qo‘lda va’da berish

Endi R902 uchun xuddi shu ishni ikki psql oynasida qiling. Avval payments oynasida depozitni transaction ichida tayyorlang:

```sql
BEGIN;
UPDATE accounts SET balance = balance - 120
WHERE guest_email = 'omar@example.com' AND balance >= 120
RETURNING balance;
INSERT INTO payments VALUES ('R902', 'omar@example.com', 120);
PREPARE TRANSACTION 'p12b_payments_R902_manual';
```

Hotel oynasida bronni tayyorlang:

```sql
BEGIN;
INSERT INTO reservations
    (id, guest_name, guest_email, room_number, check_in, check_out, status)
VALUES
    ('R902', 'Omar', 'omar@example.com', 'R8', '2026-12-26', '2026-12-27', 'Confirmed');
PREPARE TRANSACTION 'p12b_hotel_R902_manual';
```

Ikkala participant `pg_prepared_xacts` da ko‘rinadi, lekin booking ham, pul yechimi ham odatiy query’larda hali ko‘rinmaydi. Endi hotel oynasida qarorni alohida va bardavom yozing:

```sql
INSERT INTO decisions (reservation_id, decision, hotel_gid, payments_gid)
VALUES (
    'R902', 'commit',
    'p12b_hotel_R902_manual',
    'p12b_payments_R902_manual'
);
```

Shundan keyin hotel’da va payments’da mos ravishda `COMMIT PREPARED 'p12b_hotel_R902_manual';` va `COMMIT PREPARED 'p12b_payments_R902_manual';` bajaring. Har ikki `pg_prepared_xacts` bo‘shligini, R902 booking/payment’ni va Omar’ning kamaygan balansini tekshiring. `docs/adr-007-two-phase-commit.md` qaror va cheklovlarni hujjatlashtiradi.
