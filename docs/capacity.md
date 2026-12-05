# Quvvat taxmini (P07)

Talablar: docs/requirements.md → S1: 200 mehmon 1 daqiqa ichida qidiradi, p95 ≤ 1 soniya.

## Pik yuklanish

| Ko'rsatkich | Hisob | Natija |
|-------------|-------|--------|
| Pik so'rovlar | 200 mehmon / 60 soniya | ≈ 3.3 so'rov/soniya |
| Xona soni | 40 xona (kengayish uchun) | — |
| Qidiruvdagi DB so'rovlari | 1 qidiruv × 40 xona | 40 so'rov/qidiruv |
| DB pik RPS | 3.3 × 40 | **133 so'rov/soniya** |
| Bron so'rovlari (5%) | 3.3 × 0.05 | ≈ 0.17 so'rov/soniya |

## Saqlash hajmi

| Nima | Hisob | Natija |
|------|-------|--------|
| Bir bron | ≈ 200 bayt | — |
| Yiliga bronlar | 365 × 40 × 0.7 to'ldirilishi | ≈ 10 200 bron |
| Jami bronlar | 10 200 × 200 bayt | ≈ 2 MB |

PostgreSQL juda kam joy oladi.

## O'tkazuvchanlik

| Yo'nalish | Hisob | Natija |
|-----------|-------|--------|
| Qidiruv javobi | 2 xona × 50 bayt | ≈ 100 bayt |
| Pik o'tkazuvchanlik | 3.3 × 100 bayt | ≈ 330 bayt/soniya |

O'tkazuvchanlik muammo emas.

## Keyinroq o'lchash (P08 da javob berildi)

- **P08 ✓**: Keshsiz holda 1 000 ta qidiruvdagi o'rtacha va p95 vaqtlari
- **P08 ✓**: Redis keshi bilan 1 000 ta qidiruvdagi o'rtacha va p95 vaqtlari
- **P08 ✓**: 1 000 ta qidiruv uchun DB so'rovlari soni
