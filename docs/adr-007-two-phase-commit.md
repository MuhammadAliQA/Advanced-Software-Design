# ADR-007: Bron va depozit uchun PostgreSQL two-phase commit

- Status: Superseded by [ADR-008](adr-008-sagas-and-one-database.md) for the P12c booking flow; retained as the P12b historical decision.

## Context

Booking ma'lumoti hotel PostgreSQL’da, depozit esa alohida payments PostgreSQL’da saqlanadi. Ikkita oddiy `COMMIT` orasidagi crash bronni to‘lovsiz yoki to‘lovni bronsiz qoldiradi. Bitta database transaction ikki serverni atomik qila olmaydi.

## Decision

Yangi bron uchun coordinator:

1. Payments transaction’da balansni shartli kamaytiradi va payment yozuvini kiritadi.
2. Hotel transaction’da xona qatorini qulflaydi, idempotency yozuvini va bronni yozadi.
3. Ikkala participant’ga alohida GID bilan `PREPARE TRANSACTION` yuboradi.
4. Ikkalasi tayyor bo‘lsa, hotel bazasidagi `decisions` jadvaliga `commit` qarorini o‘z transaction’ida commit qiladi.
5. Qaror bardavom bo‘lgach, yangi ulanishlardan `COMMIT PREPARED` yuboradi. Bu bosqichda rollback taqiqlanadi.

Qaror yozuvi yo‘q bo‘lsa, prepared transaction’larni abort qilish mumkin. Qaror `commit` bo‘lsa, operator ikkala GID’ni ham commit qiladi. `docs/two-databases.md` laboratoriya recovery qadamlarini beradi. Idempotent replay va cancellation yana depozit olmaydi.

## Consequences

- Ikki database alohida commit qiladi, lekin coordinator’ning bardavom qarori ularni yakuniy bir xil natijaga olib boradi.
- Prepared transaction’lar lock’larni ushlab turadi. Coordinator yoki server uzoq vaqt ishlamasa, boshqa booking’lar bloklanishi mumkin; bu 2PC’ning blocking window’i.
- Uch serverda `max_prepared_transactions=10` talab qilinadi. To‘lib qolsa, yangi prepare muvaffaqiyatsiz bo‘ladi.
- Durable qarordan keyingi phase-two xatosi API’da `503 CommitInDoubt` bo‘ladi; bu “bron qilinmadi” degani emas.
- Abort oldidan participant cleanup tugamasa, API `503 RecoveryRequired` qaytaradi; operator prepared transaction’larni tekshiradi.
- P12 replica faqat hotel bazasini kuzatadi. Payments bazasida replica yoki failover yo‘q.
- Qo‘lda recovery va monitoring zarur; production’da qaror jurnalini replay qiluvchi recovery worker, alerting va operator runbook kerak.
- `tools/commit_cost.py` alohida commit’lar va 2PC overhead’ini o‘lchaydi. Yuqori latency va blocking xarajati bu kichik teaching project’da qabul qilindi.

## Alternatives considered

- Ikkita oddiy commit: tezroq, ammo crash orasida bazalar kelishmovchiligini qoldiradi.
- Saga/compensation: availability’ni saqlashi mumkin, lekin to‘lovni qaytarish kabi yangi state machine va kompensatsiya xatolarini talab qiladi.
- Payments’i hotel bazasiga ko‘chirish: ikki mustaqil tizim talabini yo‘q qiladi.
