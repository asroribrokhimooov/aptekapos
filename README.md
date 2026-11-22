# AptekaPOS

Bitta veterinariya aptekasi uchun to'liq kassa va boshqaruv tizimi: sotuv (POS), ombor (partiya va muddat), kirim, mijozlar nasiyasi, pul va xarajatlar, ish haqi, **avtomatik buxgalteriya** (ikki tomonlama provodka, balans, moliyaviy natijalar) va **soliq hisob-kitobi**, Telegram orqali xabarlar.

```
backend/   FastAPI + SQLAlchemy (SQLite yoki Postgres) — barcha hisob-kitob shu yerda
web/       Next.js 16 panel: kassa ekrani va boshqaruv bo'limlari
bot/       Telegram bot (aiogram 3): kunlik hisobot, muddat, kam qolgan, qarzlar
docs/      dizayn qoidalari
```

## Tez ishga tushirish (bitta kompyuterda)

Kerak: Python 3.12+ va [uv](https://docs.astral.sh/uv/), Node.js 20+ va pnpm.

```bash
# 1. Backend — http://localhost:8000 (API hujjati: /docs)
cd backend
cp .env.example .env          # SECRET_KEY, SERVICE_TOKEN, BOT_TOKEN, OWNER_TELEGRAM_ID ni to'ldiring
uv sync
uv run uvicorn app.main:app --port 8000

# 2. Web panel — http://localhost:3001
cd web
cp .env.example .env.local
pnpm install
pnpm dev                      # ishlab chiqarishda: pnpm build && pnpm start

# 3. Telegram bot (ixtiyoriy)
cd bot
cp .env.example .env          # BOT_TOKEN, SERVICE_TOKEN (backend bilan bir xil), ADMIN_IDS
uv sync
uv run python -m aptekabot.main
```

Birinchi kirish: `.env` dagi `ADMIN_USERNAME` / `ADMIN_PASSWORD` (standart `admin` / `apteka-admin`). **Darhol** Sozlamalar → Profil'da parolni almashtiring va PIN o'rnating.

`DEMO_DATA=true` bo'lsa, sinov uchun 8 ta namunaviy tovar qo'shiladi. Haqiqiy ishda `false` qiling va bazani (`backend/aptekapos.db`) o'chirib qayta ishga tushiring.

## Ishni boshlash tartibi

1. **Sozlamalar** — apteka nomi, STIR, manzil, soliq rejimi (aylanma 4% yoki QQS), chek kengligi, fiskal rejim.
2. **Xodimlar** — kassir, omborchi, buxgalter; har biriga PIN va Telegram ID.
3. **Tovarlar** — Excel shablon orqali import (qoldiq, tannarx, muddat bilan) yoki qo'lda.
4. **Yetkazib beruvchilar** va eski qarzlar; **Mijozlar** — daftardagi nasiyalar.
5. **Kassa** — smenani ochib, sotuvni boshlang.

## Fiskal apparat

Hozircha `manual` rejim: kassir chekni alohida fiskal apparatda uradi, xohlasa raqamini tizimga kiritadi. Apparat modeli ma'lum bo'lgach, `backend/app/fiscal.py` dagi `ApiFiscal` adapteri yoziladi va `api` rejimi yoqiladi.

## Testlar

```bash
cd backend && uv run pytest && uv run ruff check .
cd bot && uv run pytest
cd web && pnpm lint && pnpm build
```

## Zaxira

Sozlamalar → «Zaxira nusxani yuklab olish» (faqat ega). Har hafta tashqi diskka saqlang.
