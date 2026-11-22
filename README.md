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

### Kassa kompyuterida (har kuni)

`Ishga-tushirish.bat` ni ikki marta bosing: server va panel fonda ishga tushadi, keyin kassa alohida oynada ochiladi. Faqat kassa oynasini qayta ochish uchun `Kassa.bat` yetarli.

`Kassa.bat` Chrome yoki Edge'ni `--kiosk-printing` bilan ochadi, shuning uchun chek so'rov oynasisiz to'g'ridan-to'g'ri **asosiy (default) printerga** chiqadi. Termoprinterni Windows'da asosiy printer qilib belgilang. Chek kengligi (58/80 mm) Sozlamalar → Kassa'da.

## Ishni boshlash tartibi

1. **Sozlamalar** — apteka nomi, STIR, manzil, soliq rejimi (aylanma 4% yoki QQS), chek kengligi, fiskal rejim.
2. **Pul va xarajatlar → Pul kirdi → Pul qo'shish** — kassadagi va bankdagi hozirgi pulni kiriting. Tizim yo'q pulni sarflashga yo'l qo'ymaydi.
3. **Xodimlar** — kassir, omborchi, buxgalter; har biriga PIN va Telegram ID.
4. **Tovarlar → Yangi tovar** — bitta oynada: nomi, shtrix-kod, tan narxi, sotish narxi (ustama avtomatik ko'rinadi), nechta keldi va muddati. Ko'p tovar bo'lsa — Excel import.
5. **Yetkazib beruvchilar** va eski qarzlar; **Mijozlar** — daftardagi nasiyalar.
6. **Kassa** — smenani ochib, sotuvni boshlang.

## Hisob-kitob aniqligi

Har bir operatsiya ikki joyga yoziladi: operatsiyaning o'zi (pul harakati, partiya qoldig'i, qarz) va buxgalteriya provodkasi. **Buxgalteriya → Tekshiruv** (va bosh sahifadagi belgi) kassa, bank, ombor qiymati, mijoz va yetkazib beruvchi qarzlari, ish haqi qarzini jurnal bilan tiyinigacha solishtiradi. Tannarx kasr bo'lsa ham farq chiqmaydi: har bir harakat qiymati "oldingi qoldiq qiymati − keyingi qoldiq qiymati" sifatida hisoblanadi. Qoldiqni qo'lda o'zgartirish faqat sabab bilan bo'ladi va jurnalga "kim, qachon, nechtadan nechtaga" bo'lib yoziladi.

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
