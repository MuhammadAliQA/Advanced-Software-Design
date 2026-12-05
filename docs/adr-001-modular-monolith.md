# ADR-001: Modulli monolit arxitekturasi

**Holat:** Qabul qilingan  
**Sana:** P06

---

## Qaror

Ilova to'rt modulga bo'lingan:
- **rooms** — xonalar katalogi
- **reservations** — bronlash qoidasi (BookingService)
- **payments** — depozitlar
- **notifications** — mehmonlarga xabar

Chegaralar `pyproject.toml` da `import-linter` kontraktlari bilan tekshiriladi.
