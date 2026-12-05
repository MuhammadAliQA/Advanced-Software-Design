# P12b — Ikki commit va two-phase commit xarajati

`tools/commit_cost.py` bir xil PostgreSQL container’larida har usul uchun 20 warmup va 200 o‘lchangan booking bajaradi. Har booking bir kechalik R7 bronini va 120 EUR depositni yozadi. `Separate commits` avval hotel’ni, keyin payments’ni oddiy commit qiladi; bu usul crash’da yarim natija qoldirishi mumkin. `Two-phase commit` esa `PREPARE`, durable qaror va ikkita `COMMIT PREPARED` bosqichidan o‘tadi.

Ishga tushirish (portlar band bo‘lsa, o‘zingizdagi Compose portlarini kiriting):

```powershell
$env:HOTEL_DB_PORT = "5434"
$env:HOTEL_PAYMENTS_PORT = "5435"
python tools/commit_cost.py
```

Uch mustaqil lokal run natijasi:

| Run | Usul | O‘rtacha ms | p50 ms | p95 ms | Bron/s |
|---|---|---:|---:|---:|---:|
| 1 | Separate commits | 62.417 | 60.912 | 89.341 | 16.0 |
| 1 | Two-phase commit | 152.574 | 151.519 | 195.879 | 6.6 |
| 2 | Separate commits | 62.331 | 61.926 | 88.872 | 16.0 |
| 2 | Two-phase commit | 151.036 | 148.740 | 196.892 | 6.6 |
| 3 | Separate commits | 62.678 | 62.053 | 90.791 | 16.0 |
| 3 | Two-phase commit | 163.815 | 163.199 | 219.846 | 6.1 |

Uch run o‘rtachasi: oddiy ketma-ket commit 62.475 ms, 2PC 155.808 ms — bu muhitda taxminan 2.5× latency. O‘lchov Windows 11, Python 3.12, Docker Desktop 29.8.2 va PostgreSQL 18’da, bitta ketma-ket klient bilan bajarildi; boshqa host yoki parallel yuk uchun va’da emas. 2PC qo‘shimcha round-trip va qaror yozuvini talab qiladi, buning evaziga coordinator ikkala bazani bir qarorga bog‘laydi. Prepared transaction ochiq qolsa, lock’lar ham saqlanadi — bu xarajatni latency’dan tashqari ham hisobga olish kerak.

Benchmark o‘zining `B<token>_...` bronlari, decision/payment qatorlari va vaqtinchalik account’ini yakunda tozalaydi.
