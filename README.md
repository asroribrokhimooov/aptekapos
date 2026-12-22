# Ubox POS

**3.0.1** · [Amaliy qo‘llanma](obucheniya.md) · [Word nusxasi](obucheniya.docx) · [3.0 modullari va ekranlar](docs/UBOX-3.0.0.md)

Telegram botda savdo tahlili, ombor ehtiyoji, muddat xavfi, qondirilmagan talab, pul rejasi va ochiq buyurtmalarni ko‘rish mumkin. Botni ulash, hisobot olish va nosozliklarni aniqlash qo‘llanmaning 26–28-bo‘limlarida berilgan.

[Ubox POS 2.4.1 · Karta va Click/Payme komissiyasini kim to‘laydi?](docs/UBOX-2.4.1.md)

[Ubox POS 2.4.0 · Yangilanishlar, sinovlar va foydalanish bo‘yicha hisobot](docs/UBOX-2.4.0.md)

Bu aptekada ish haqi moduli o‘chirilgan. Eski operatsiyalar saqlanadi. Yangi maosh hisoblanmaydi. Tovarlarning kassada chiqish tartibini **Sozlamalar → Kassa** orqali tanlang.


Bitta veterinariya aptekasi uchun to'liq kassa va boshqaruv tizimi: sotuv (POS), ombor (partiya va muddat), kirim, mijozlar nasiyasi, pul va xarajatlar, **avtomatik buxgalteriya** (ikki tomonlama provodka, balans, moliyaviy natijalar) va **soliq hisob-kitobi**, Telegram orqali xabarlar.

```
backend/   FastAPI + SQLAlchemy (SQLite yoki Postgres) — barcha hisob-kitob shu yerda
web/       Next.js 16 panel: kassa ekrani va boshqaruv bo'limlari
bot/       Telegram hisobot yordamchisi (aiogram 3): tugmalar orqali matn / PDF / Excel
docs/      dizayn qoidalari
```

## Tez ishga tushirish (bitta kompyuterda)

Kerak: Python 3.12+ va [uv](https://docs.astral.sh/uv/), Node.js 20+ va pnpm.

```bash
# 1. Backend — http://localhost:8000 (API hujjati: /docs)
cd backend
cp .env.example .env          # SECRET_KEY, SERVICE_TOKEN, BOT_TOKEN, OWNER_TELEGRAM_ID ni to'ldiring
uv sync
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-server-header

# 2. Web panel — http://localhost:3001
cd web
cp .env.example .env.local
pnpm install
pnpm dev                      # kassa kompyuterida: node scripts/build-local.mjs, backend .env da WEB_DIR=../web/out

# 3. Telegram bot (ixtiyoriy)
cd bot
cp .env.example .env          # BOT_TOKEN, SERVICE_TOKEN (backend bilan bir xil), ADMIN_IDS
uv sync
uv run python -m aptekabot.main
```

Birinchi kirish: `.env` dagi `ADMIN_USERNAME` / `ADMIN_PASSWORD`. Parol bo'sh qoldirilsa, tasodifiy parol yaratilib server logida bir marta ko'rsatiladi; `apteka-admin` kabi namunaviy parollar ish rejimida (`DEBUG=false`) qabul qilinmaydi. **Darhol** Sozlamalar → Profil'da parolni almashtiring va PIN o'rnating.

Yangi baza bo'sh ochiladi: faqat ega hisobi, standart kategoriyalar va xarajat turlari yaratiladi. Namunaviy (demo) ma'lumot yo'q.

### Telegram bot

1. @BotFather'da bot yarating va tokenni `bot/.env` va `backend/.env` dagi `BOT_TOKEN=` ga yozing (ikkalasida bir xil `SERVICE_TOKEN` bo'lishi kerak).
2. `ADMIN_IDS` ga egasining Telegram ID sini yozing (botga `/id` yozsangiz aytadi). Menejer va buxgalterlar «Xodimlar» bo'limida Telegram ID orqali qo'shiladi.
3. `Ishga-tushirish.bat` token bor bo'lsa botni ham o'zi ishga tushiradi.

Bot o'zi yuboradi (vaqtlari: Sozlamalar → Telegram bot va hisobotlar):
- **ertalab** — kechagi natija, muddati 30 kundan kam dorilar, kam qolganlar, muddati o'tgan nasiya, hisobda farq bo'lsa ogohlantirish;
- **har kuni kechqurun** — kunlik hisobot (kassa, buxgalteriya, soliqlar, ombor, qarzlar): matn + PDF + Excel. O'sha paytda kompyuter yoki internet o'chiq bo'lsa, yonganda yetkaziladi (oxirgi 3 kungacha);
- **haftalik** (tanlangan kuni) — oxirgi 7 kun, oldingi hafta bilan solishtirish, PDF va Excel;
- **oylik** (1-sanada) — o'tgan oy yakuni, PDF va Excel;
- **darhol** — smena ochilganda/yopilganda (sotilgan tovarlar bilan), kamomad, chek bekor qilinishi, katta qaytarish.

Bot faqat hisobot beradi va hammasi **inline tugmalar** orqali (buyruq yozish shart emas — istalgan xabarga menyu ochiladi):

1. **Bo'lim** — Umumiy, Kassa va savdo, Buxgalteriya, Soliqlar, Ombor qoldiqlari, Tovarlar savdosi, Kirim, Xarajatlar, Qarzlar, Smenalar.
2. **Davr** — Bugun, Kecha, 7 kun, Oylik, Choraklik, Yillik (joriy, o'tganlari yoki oxirgi 30 kun / 3 oy / 12 oy) va **Maxsus**: kalendardan tanlanadi yoki yozib yuboriladi (`01.11.2026 - 15.11.2026`).
3. **Hisobot** matn bo'lib chiqadi, ostidagi **PDF** va **Excel** tugmalari aynan o'sha hisobotni fayl qilib beradi.

Raqamlar paneldagi hisobotlar bilan bir xil funksiyalardan olinadi (`backend/app/routers/service_reports.py`), ko'rinishi `backend/app/reportdoc.py` da.

### Smenalar va chop etish

Har bir smena alohida saqlanadi. «Smenalar» bo'limida smenani ochsangiz: umumiy hisobot, **sotilgan tovarlar** (sotildi, qaytdi, sof miqdor, summa, foyda) va **cheklar** ro'yxati. Chek printeriga (fiskal emas) chiqarish:
- **X/Z-hisobot** — umumiy natija;
- **To'liq hisobot** — umumiy natija + tovarlar ro'yxati;
- **Tovarlar ro'yxati** — faqat sotilgan tovarlar;
- **Chek** — bitta chekning nusxasi; **Barcha cheklar** — smenadagi hamma cheklar ketma-ket.

### Kassa kompyuterida (har kuni, ilovasiz usul)

`Ishga-tushirish.bat` ni ikki marta bosing: panel bir marta statik yig'iladi (`web/out`), server uni o'zi beradi (`http://localhost:8000`, qat'iy CSP bilan), keyin kassa alohida oynada ochiladi. Faqat kassa oynasini qayta ochish uchun `Kassa.bat` yetarli.

`Kassa.bat` Chrome yoki Edge'ni `--kiosk-printing` bilan ochadi, shuning uchun chek so'rov oynasisiz to'g'ridan-to'g'ri **asosiy (default) printerga** chiqadi. Termoprinterni Windows'da asosiy printer qilib belgilang. Chek kengligi (58/80 mm) Sozlamalar → Kassa'da.

## Windows ilovasi (o'rnatiladigan .exe) — tavsiya etiladi

Kassa kompyuterida Python, Node.js yoki brauzer sozlash shart emas: **`UboxPOS-Setup-<versiya>.exe`** ni ishga tushirib o'rnating. Ish stolida «Ubox POS» belgisi paydo bo'ladi.

**Qayerdan olinadi:** panelning **`/download`** sahifasidan — kirish sahifasida va Sozlamalar → Zaxira nusxa'da «Windows ilovasini yuklab olish» havolasi bor. Sahifa o'rnatuvchini serverdagi `backend\downloads` papkasidan beradi (`desktop\build.ps1` uni o'zi qo'yadi). Boshqa kompyuterlar ham yuklab olishi uchun o'rnatuvchini GitHub Releases (yoki Google Drive) ga qo'yib, havolasini server `.env` dagi `DESKTOP_DOWNLOAD_URL` ga yozing — sahifa o'sha havolaga yo'naltiradi. Yoki faylni fleshka orqali o'tkazing.

- Ilova o'z ichidagi serverni, panelni va (token yozilgan bo'lsa) Telegram botni o'zi ishga tushiradi; kassa alohida oynada ochiladi.
- **Login va parol**: yig'ish paytida `kerakli.md` dagi `USERNAME` / `PASSWORD` olinadi (ilovaga faqat parol xeshi kiradi). Yangi bazada ega shu bilan yaratiladi, eski bazada ega bir marta shunga moslanadi. Keyin Sozlamalar → Profil'da login ham, parol ham almashtiriladi va qaytib ketmaydi. `kerakli.md` bo'lmasa — tasodifiy parol ko'rsatiladi.
- **Parol esdan chiqsa**: sozlamalar fayliga `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `ADMIN_RESET=1` yozib, serverni qayta ishga tushiring.
- Chek **so'rov oynasisiz asosiy (default) printerga** chiqadi (avtomatik chop etish: Sozlamalar → Kassa). Printer topilmasa — printer tanlash oynasi chiqadi.
- Ma'lumotlar: `%APPDATA%\AptekaPOS` — baza (`data\aptekapos.db`), zaxiralar (`backups`), sozlamalar (`.env`), loglar. Ilovani o'chirib qayta o'rnatsangiz ham saqlanib qoladi.
- Menyu (**Alt** tugmasi): *Fayl → Sozlamalar faylini ochish* (Telegram bot tokeni, zaxira papkasi), *Serverni qayta ishga tushirish*, *Zaxira nusxadan tiklash / eski bazani olib kelish*, *Windows yoqilganda avtomatik ochilsin*.
- Ilova ikkinchi marta ochilmaydi (bitta bazaga ikkita server tushmasligi uchun) — mavjud oyna oldinga chiqadi. Yopishda tasdiq so'raladi.
- **Yangilash**: yangi `UboxPOS-Setup` ni ustidan (eski AptekaPOS o'rnida) o'rnating — ma'lumotlar joyida qoladi, baza tuzilmasi o'zi yangilanadi.
- Avval `Ishga-tushirish.bat` bilan ishlagan bo'lsangiz: ilovada *Fayl → Zaxira nusxadan tiklash* orqali `backend\aptekapos.db` ni tanlang.

Talab: Windows 10/11 (64-bit). O'rnatuvchi raqamli imzolanmagan, shuning uchun Windows «Kompyuteringiz himoyalangan» deb ogohlantirishi mumkin: *Qo'shimcha ma'lumot → Baribir ishga tushirish*.

O'rnatuvchini yig'ish (dasturchi uchun; uv, pnpm va Node.js kerak):

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1   # natija: desktop\dist\<versiya>\UboxPOS-Setup-<versiya>.exe
```

## Railway (backend + bot) va Cloudflare (panel)

**Backend — Railway.** Ildizdagi `Dockerfile` avtomatik topiladi; server va bot bitta xizmatda ishlaydi.

1. *New Project → Deploy from GitHub repo* → shu repo, branch `main`. Region: Amsterdam yoki Singapore. Replica: 1.
2. Xizmatga **Volume** qo'shing, mount path: `/data` (volume bo'lmasa server ataylab ishga tushmaydi).
3. *Variables → RAW Editor*:
   ```
   SECRET_KEY=            # kamida 32 belgi tasodifiy
   ADMIN_USERNAME=        # ega logini
   ADMIN_PASSWORD=        # kuchli parol
   CORS_ORIGINS=https://aptekapos.<akkaunt>.workers.dev
   TIMEZONE=Asia/Tashkent
   BOT_TOKEN=             # ixtiyoriy
   OWNER_TELEGRAM_ID=
   ADMIN_IDS=[]
   RAILWAY_DEPLOYMENT_DRAINING_SECONDS=10
   TELEGRAM_CLIENT_ID=    # Telegram orqali kirish (ixtiyoriy) — @BotFather → Login Widget
   TELEGRAM_CLIENT_SECRET=
   TELEGRAM_REDIRECT_URI=https://aptekapos.<akkaunt>.workers.dev/login/telegram/
   ```
   `ADMIN_USERNAME` / `ADMIN_PASSWORD` faqat bo'sh bazada, birinchi ishga tushishda o'qiladi. Parol unutilsa: `ADMIN_PASSWORD` ga
   yangisini, `ADMIN_RESET` ga `1` (keyingi safar `2`, `3`…) yozib Deploy qiling — baza o'chmaydi, har bir qiymat bir marta ishlaydi.
4. *Settings → Networking → Generate Domain*; *Settings → Healthcheck Path*: `/health`. O'z domeningiz bo'lsa, uni `EXTRA_HOSTS` ga yozing.

**Panel — Cloudflare.** *Workers & Pages → Create → Import a repository* (Worker, nomi `aptekapos`), branch `main`:
root directory `web`, build command `pnpm build:cloudflare`, deploy command `npx wrangler deploy`,
*Settings → Build → Build variables*: `NEXT_PUBLIC_API_URL=https://<railway-domen>`. Sozlama — `web/wrangler.jsonc`; OpenNext kerak emas.

Panel manzili `CORS_ORIGINS` dagi bilan aynan bir xil bo'lsin (oxirida `/` yo'q). Railway manzili o'zgarsa, panelni qayta yig'ing.
Windows ilovasi o'z ichki bazasi bilan ishlaydi, Railway bazasiga ulanmaydi.

## Serverga qo'yish (Ubuntu VPS)

Bitta jarayon API va panelni birga beradi (`127.0.0.1:8000`), oldida HTTPS uchun Caddy turadi. Kerak: Ubuntu 22.04/24.04, 2 GB RAM, serverga yo'naltirilgan domen, ochiq 80 va 443-portlar.

```bash
sudo git clone https://github.com/asroribrokhimooov/aptekapos.git /opt/uboxpos
cd /opt/uboxpos && sudo bash deploy/install.sh pos.sizning-domen.uz
```

Skript maxfiy kalitlarni va ega parolini o'zi yaratadi (parol oxirida bir marta ko'rsatiladi). Baza bo'sh ochiladi va `/var/lib/uboxpos` da turadi. **Kompyuterdagi `.env` va `.db` fayllarini serverga ko'chirmang.**

- **Telegram bot:** `/opt/uboxpos/backend/.env` va `bot/.env` ga `BOT_TOKEN`, backend'ga `OWNER_TELEGRAM_ID`, botga `ADMIN_IDS` ni yozib, skriptni qayta ishga tushiring. Bir token bilan faqat bitta bot ishlaydi — kompyuterdagisini o'chiring.
- **Windows o'rnatuvchi** (`/download`): `UboxPOS-Setup-*.exe` ni `/var/lib/uboxpos/downloads` ga qo'ying.
- **Yangilash:** `cd /opt/uboxpos && sudo git pull --ff-only && sudo bash deploy/install.sh <domen>` (oldin bazaning nusxasi olinadi).
- **Loglar:** `journalctl -u uboxpos-server -f`, `journalctl -u uboxpos-bot -f`.
- **Zaxira:** har kuni `/var/lib/uboxpos/backups` ga olinadi; uni boshqa joyga ham ko'chirib turing.

## Ishni boshlash tartibi

1. **Sozlamalar** — apteka nomi, STIR, manzil, soliq rejimi (aylanma 4% yoki QQS), chek kengligi, fiskal rejim.
2. **Pul va xarajatlar → Pul kirdi → Pul qo'shish** — kassadagi va bankdagi hozirgi pulni kiriting. Tizim yo'q pulni sarflashga yo'l qo'ymaydi.
3. **Xodimlar** — kassir, omborchi, buxgalter; har biriga PIN va Telegram ID.
4. **Tovarlar → Yangi tovar** — bitta oynada: nomi, shtrix-kod, tan narxi, sotish narxi (ustama avtomatik ko'rinadi), nechta keldi va muddati. Ko'p tovar bo'lsa — Excel import.
5. **Yetkazib beruvchilar** va eski qarzlar; **Mijozlar** — daftardagi nasiyalar.
6. **Kassa** — smenani ochib, sotuvni boshlang.

## Hisob-kitob aniqligi

Har bir operatsiya ikki joyga yoziladi: operatsiyaning o'zi (pul harakati, partiya qoldig'i, qarz) va buxgalteriya provodkasi. **Buxgalteriya → Tekshiruv** (va bosh sahifadagi belgi) kassa, bank, ombor qiymati, mijoz va yetkazib beruvchi qarzlarini jurnal bilan solishtiradi. Tannarx kasr bo'lsa ham farq chiqmaydi: har bir harakat qiymati "oldingi qoldiq qiymati − keyingi qoldiq qiymati" sifatida hisoblanadi. Qoldiqni qo'lda o'zgartirish faqat sabab bilan bo'ladi va jurnalga "kim, qachon, nechtadan nechtaga" bo'lib yoziladi.

## Fiskal apparat: PAX A930 + ERA

Aptekadagi fiskal kassa — **PAX A930** (Android smart-terminal) va unda **ERA** virtual kassa ilovasi (chekda «FM ID», «Fiskal imzo» va soliq.uz QR-kodi bor). Ikki rejim bor (Sozlamalar → Fiskal apparat):

**1. ERA terminali — hozir ishlaydi, standart.**
1.1.5 dan boshlab QR skanerlash **ixtiyoriy** (standart: o'chiq). O'chiq bo'lsa: chek urilgach chek printerdan chiqadi va oyna 3 soniyada o'zi yopiladi, sotuvlar «urilmagan» navbatida turmaydi — fiskal chekni ERA terminalining o'zi chiqaradi. Yoqilsa (Sozlamalar → Fiskal apparat → «ERA chekidagi QR-kodni kassada skanerlash») — quyidagi tartib:
1. Kassada sotuvni yakunlang — oynada ERA uchun ro'yxat chiqadi: tovarlar, **MXIK kodlari**, narx, to'lov turi (naqd/karta).
2. A930 dagi ERA'da «Savdo» qilib, shu tovarlar va summani uring.
3. ERA chiqargan chekdagi **QR-kodni** kassa skaneri bilan o'qiting (kursor «QR-kodni skanerlang» maydonida turadi) — chek raqami, fiskal imzo va FM ID sotuvga avtomatik biriktiriladi. QR o'qilmasa, chek raqamini qo'lda yozing.
4. Qaytarishda: tizim qaytarishdan keyin xuddi shunday oyna ochadi — ERA'da «Xaridni qaytarish», so'ng QR.

Himoyalar:
- QR-kod tasodifan **tovar qidiruv maydoniga** skanerlansa ham tizim uni taniydi va «qaysi chekka biriktiramiz?» deb shu smenadagi urilmagan cheklarni ko'rsatadi.
- Bitta fiskal chekni ikki sotuvga biriktirib bo'lmaydi. ERA cheki sotuvdan 30 daqiqadan ko'p oldin urilgan bo'lsa (boshqa xaridorning cheki bo'lishi mumkin) — tasdiq so'raladi.
- Sozlamalar → Fiskal apparat → **FM ID** ga chekdagi «FM ID» ni (masalan `UZ210317250177`) yozing — boshqa apparat cheki qabul qilinmaydi.
- Urilmagan chek bekor qilinsa, fiskal talab qilinmaydi. Fiskal chek qaytarilsa — qaytarish ham ERA'da urilishi so'raladi.
- Urilmagan cheklar: bosh sahifada ogohlantirish, **Cheklar → «ERA'da urilmagan»** filtri, smena yopish oynasida, Z-hisobotda va Telegram xabarida.

> Skaner QR-kodni o'qiy olishi uchun **2D skaner** kerak (1D lazer skaner faqat shtrix-kod o'qiydi). Windows klaviaturasi rus yoki o'zbek kirill tartibida bo'lsa ham skaner matni avtomatik to'g'rilanadi.

**2. ERA·API integratsiya — keyinroq (ERA'dan hujjat va token olingach).**
ERA (Arca) 1C/ERP tizimlari uchun HTTPS API beradi (token yoki API-kalit bilan). Ulanganda har bir sotuv va qaytarish kassirsiz avtomatik fiskallanadi. Tizimda bu uchun hamma narsa tayyor (`backend/app/fiscal.py` → `ApiFiscal`): navbat, xato bo'lsa «Qayta yuborish», qaytarishda asl chekka havola. ERA'dan API hujjati olingach faqat so'rov/javob maydonlari moslanadi.
ERA qo'llab-quvvatlash: +998 78 120-23-23, info@era.uz, Telegram: t.me/eramarkingsupport.

Har bir tovarda **MXIK (IKPU) kodi** va o'lchov birligi kodi to'ldirilgan bo'lishi kerak (tasnif.soliq.uz) — ERA ham shu kodni talab qiladi.

## Zaxira: yuklab olish va tiklash

Sozlamalarda **Zaxira va tiklash** orqali qo‘lda nusxa oling, mahalliy nusxalar tarixini ko‘ring va ZIP faylni boshqa qurilmaga saqlang. Tiklashdan oldin faol amallarni tugating. Server har kuni avtomatik zaxira nusxa oladi (`BACKUP_DIR`, oxirgi 30 kun). `BACKUP_DIR` ni boshqa diskka yoki Google Drive/OneDrive papkasiga yo'naltiring.

**Sozlamalar → Zaxira** (faqat ega):
- **«To'liq zaxirani yuklab olish»** — bitta tugma: barcha bo'limlar (Kassa, Klientlar, Ombor, Hisobotlar, Hujjatlar) Excel, PDF va CSV ko'rinishida + bazaning to'liq nusxasi (`baza/uboxpos.db`) — bitta ZIP paketda.
- Tanlab: istalgan bo'lim(lar) va format(lar) — Excel, PDF, CSV, HTML, JSON. Bitta bo'lim + bitta format bo'lsa — o'sha fayl o'zi, aks holda ZIP.
- **«Zaxiradan tiklash»** — paket (.zip) yoki baza (.db) tanlanadi, avval tekshiriladi (nechta tovar, chek, mijoz, hujjat), so'ng hozirgi baza `oldin-tiklash-*.db` bo'lib saqlanadi va nusxa yoziladi. Yangi kompyuterga ko'chirganda ish qayerda to'xtagan bo'lsa — o'sha yerdan davom etadi (ochiq smena, kechiktirilgan cheklar, raqamlash, qarzlar, qoldiqlar, buxgalteriya, hujjatlar, loginlar).

API: `GET /api/backup/export?sections=kassa,ombor&formats=xlsx,pdf&db=true`, `POST /api/backup/restore/check`, `POST /api/backup/restore`.

## Telegram orqali kirish

**Telegram orqali kirish** tugmasi bilan birinchi marta kirayotgan xodim Telegram’da shaxsini tasdiqlaydi. Hali shaxsiy paroli yo‘q bo‘lsa, login tanlab, parol yaratadi. Keyin Telegram yoki login va parol bilan kira oladi. Parolni o‘zgartirish uchun **Sozlamalar → Profil va xavfsizlik → Parolni almashtirish** bo‘limiga o‘ting.

1. @BotFather → botingiz → **Bot Settings → Login Widget**: *Client ID* va *Client Secret* ni oling, **Allowed URLs** ga panel manzili va qaytish manzilini qo'shing:
   `https://aptekapos.<akkaunt>.workers.dev` va `https://aptekapos.<akkaunt>.workers.dev/login/telegram/`.
2. Kalitlarni serverga yozing: `.env` da `TELEGRAM_CLIENT_ID` / `TELEGRAM_CLIENT_SECRET` (Railway → Variables; Windows ilovasida *Fayl → Sozlamalar faylini ochish*) yoki ega sifatida **Sozlamalar → Telegram orqali kirish**. Secret hech qachon `.exe` ichiga kirmaydi.
3. **Xodimlar** bo‘limida yangi xodimning Telegram ID raqamini kiriting va **Parolni xodim Telegram orqali yaratsin** tugmasini yoqing. Mavjud xodim **Sozlamalar → Profil** orqali Telegram akkauntini o‘zi ham ulashi mumkin. _OWNER_TELEGRAM_ID_ egaga tegishli. Tizim faqat faol, oldindan ruxsat berilgan hisoblarni qabul qiladi.

Windows ilovasida Telegram sahifasi ilova ichidagi alohida oynada ochiladi (panel ma'lumotlari unga berilmaydi), Telegram ilovasi tashqarida ochiladi.

## Tovarlar importi

**Tovarlar → Import → Shablonni yuklab olish** orqali 36 ustunli Excel namunasini oling. Har bir mahsulot varag‘ida **Nomi** ustuni bo‘lsin. Faylni tanlagach, yangi tovarlar, yangilanadigan qatorlar, qoldiqlar va xatolarni tekshiring. Faqat tasdiqlanganidan keyin yozuvlar saqlanadi. [2.3.0 qo‘llanmasi va tekshiruv natijalari](docs/UBOX-2.3.0.md) import formatlari va qoldiq hisobini tushuntiradi.

## Buxgalteriya (buxgaltersiz)

Har bir amal (sotuv, kirim, qaytarish, to'lov, soliq, hisobdan chiqarish, inventarizatsiya, smena farqi) o'zi ikki tomonlama provodka bo'ladi. **Buxgalteriya → Ish stoli** — hisob guruhlari bo'yicha qoldiq va aylanmalar:

| Guruh | Hisoblar |
|---|---|
| Tovar va materiallar | 2920 (chakana savdodagi tovar; Sozlamada 2810 ombor), 1010 materiallar, 1080 inventar |
| Yetkazib beruvchilar va qarzdorlik | 6010 qarz, 4310 bo'nak (keyingi kirimda yopiladi), 4810, 4860 kamomad undirish, 4910 shubhali qarz rezervi |
| Soliq | 6410 soliqlar, 6520 ijtimoiy soliq |
| Xarajat va yo'qotishlar | 5910 kamomad (qaror kutilmoqda), 9430 boshqa xarajatlar, 0200 eskirish |

- **Kamomadlar**: inventarizatsiya, kassa, singan/yo'qolgan tovar 5910 ga tushadi; qaror — xodimdan (4710), boshqa shaxsdan (4860) yoki xarajatga (9430).
- **Asosiy vositalar** (01xx): eskirish har oy to'g'ri chiziqli usulda o'zi hisoblanadi (Dt 94xx — Kt 0200), chiqarishda qoldiq qiymat xarajatga, sotuv — 9390.
- **Oy yopish**: har oy 1-kuni o'tgan oy avtomatik yopiladi — eskirish, shubhali qarz rezervi (N kundan ortiq to'lanmagan nasiya), muddati o'tgan kamomadlar.
- **Tayyor hisobotlar to'plami**: balans (1-shakl), 2-shakl, aylanma-saldo, guruhlar, kamomad va asosiy vositalar — PDF/Excel. Telegram botda **«📥 Buxgalteriya to'plami»** tugmasi; oy boshida o'zi yuboriladi.

## Hujjatlar (tekshiruv uchun)

**Boshqaruv → Hujjatlar**: korxona ustavi, ta'sischilar hujjatlari, davlat ro'yxatidan o'tganlik guvohnomasi, litsenziyalar, shartnomalar, xodimlar hujjatlari, sanitariya/veterinariya xulosalari, sertifikatlar. Fayllar (PDF, rasm, Word, Excel, 25 MB gacha) hujjatlar papkasida saqlanadi — zaxira paketiga ham kiradi. Amal qilish muddati tugashiga 30 kun qolganda ogohlantiradi. **«Tekshiruv uchun»** — hammasini katta ro'yxatda ochib ko'rsatish, **«Hammasi (ZIP)»** — turlari bo'yicha papkalarda bitta faylda. Ko'rish/yuklash — ega, menejer, buxgalter; o'chirish — ega, menejer.

## Buxgalteriya hisobot kalendari

**Buxgalteriya → Hisobot kalendari**: kichik korxona (MChJ) — veterinariya aptekasi uchun qonunchilikdagi davriy hisobotlar, muddati bilan, davr tugashi bilan tizim ma'lumotidan avtomatik tayyor (PDF/Excel), «Topshirildi» belgisi, yil bo'yicha hammasini bitta ZIP'da olish:
- har oy, keyingi oyning 15-sanasigacha: aylanmadan olinadigan soliq (SK 470-m.), JShDS va ijtimoiy soliq (SK 389, 407-m.);
- yillik: aylanma soliq va JShDS/ijtimoiy soliq — 15-fevral; moliyaviy hisobot (1-shakl balans, 2-shakl moliyaviy natijalar) — 1-mart (Nizom, AV 3567-son); mol-mulk solig'i — 1-mart, yer solig'i — 20-yanvar (ob'ekt bo'lsa); statistika hisoboti — stat.uz;
- QQS rejimida: QQS — har oy 20-sanagacha, foyda solig'i — chorakdan keyingi oyning 20-sanasigacha va yillik 1-mart.
Muddat shanba/yakshanbaga to'g'ri kelsa — keyingi ish kuni (bayramlar hisobga olinmagan). Qonunchilik o'zgarishi mumkin — buxgalter bilan tekshiring.

## Chek printeri (Windows ilovasi)

Sozlamalar → Kassa → **«Chek printeri»**: chek so'rovsiz shu printerdan chiqadi. «Microsoft Print to PDF», XPS, OneNote kabi faylga saqlovchi printerlar hech qachon ishlatilmaydi — chek kompyuterga avtomatik fayl bo'lib saqlanmaydi. Printer topilmasa kassir «Chek printeri topilmadi» xabarini ko'radi. Chekni PDF qilish kerak bo'lsa — chek oynasidagi **«PDF saqlash»** (qayerga saqlashni o'zingiz tanlaysiz). Tanlov `%APPDATA%\AptekaPOS\desktop.json` da.

## Yangilash

Barcha Ubox POS oynalarini yoping va `Yangilash.bat` ni ishga tushiring: bazaning nusxasini oladi, yangi kodni tortadi, kutubxonalarni o'rnatadi va panelni qayta yig'adi.

## Testlar

```bash
cd backend && uv run pytest && uv run ruff check .
cd bot && uv run pytest
cd web && pnpm lint && pnpm build
```
