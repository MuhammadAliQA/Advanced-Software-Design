# Mehmonxona bronlash tizimi

Python va FastAPI’da yaratilgan mehmonxona bronlash API’si. Loyiha P03–P12c bosqichlaridagi dasturiy dizayn va ishonchlilik yechimlarini namoyish etadi: PostgreSQL, Redis keshi, parallel bronlardan himoya, idempotent so‘rovlar, read-replica, booking saga va transactional outbox.

## Ishga tushirish

Talablar: Python 3.12+, Docker Desktop va Docker Compose.

```powershell
python -m pip install -r requirements.txt
docker compose up -d --wait
python main.py
```

API hujjatlari: http://localhost:5080/docs

Docker talab qilmaydigan namoyishlar:

```powershell
python main.py --demo
python main.py --race
```

## Testlar

```powershell
python -m pytest -q
```

P12c integratsion testlari uchun Docker xizmatlarini ishga tushirib:

```powershell
$env:HOTEL_P12C_TESTS = "1"
python -m pytest -q
Remove-Item Env:HOTEL_P12C_TESTS
```

Arxitektura yozuvlari, API spetsifikatsiyasi va tajribalar `docs/` papkasida.
