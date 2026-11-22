# Bagdod — dizayn falsafasi

## Kim uchun
12–50 yoshli erkaklar va yigitlar. Kiyim, oyoq kiyim, parfyum.
Ular tez, aniq va to'g'ri o'lchamni xohlaydi. Xarid — majburiyat emas, ishonchli tanlov.

## Uch tamoyil

**1. Sukunat.** Interfeys jim turadi, mahsulot gapiradi. Rang manbai — faqat kiyim rasmi.
Interfeysda gradient yo'q, yorqin fon yo'q, bezak uchun bezak yo'q.

**2. Sayoz, minimal chuqurlik.** Klassik neumorphism (ikki tomonlama qalin soya, chuqur botiq) ishlatilmaydi.
Ko'tarilgan yuza (karta, tugma, chip) — fondan biroz och `surface-raised`, 1px ingichka chegara va bitta
past, yoyilgan yengil soya. Botiq maydon (input, tab yo'lagi) — tekis `surface-sunken` va 1px ingichka
chegara; ichki (inset) soya umuman ishlatilmaydi. Bosilganda element `sunken` rangga o'tadi.
Mahsulot rasmlari tekis, ramkasiz turadi — soya rasmga emas, boshqaruvga beriladi.

**3. Javob beruvchi harakat.** Harakat faqat foydalanuvchi harakatiga javob:
ochish, yopish, savatga qo'shish, tanlash. Sahifa yuklanganda "uchib kirish" yo'q.
Premium arxetip: critically damped spring (bounce 0), 0.35–0.45s.

## Ranglar — "Tosh va Latun"

| Token | Light | Dark | Vazifa |
|---|---|---|---|
| `--surface` | `#ECEAE6` | `#1C1C1B` | Sahifa foni |
| `--surface-raised` | `#F5F4F1` | `#252524` | Karta, tugma, chip, tanlangan tab |
| `--surface-sunken` | `#E7E5E1` | `#191918` | Input, tab yo'lagi, rasm fonlari |
| `--edge` | `rgba(28,27,25,.075)` | `rgba(255,255,255,.07)` | Ko'tarilgan yuza chegarasi (1px) |
| `--shadow-dark` | `rgba(60,52,40,.05)` | `rgba(0,0,0,.35)` | Yagona past, yoyilgan soya |
| `--ink` | `#1C1B19` | `#EDEBE7` | Asosiy matn, asosiy tugma |
| `--ink-muted` | `#5E5B55` | `#A19D96` | Ikkinchi darajali matn (AA kontrast) |
| `--line` | `#D6D2CB` | `#2E2E2C` | Kerak bo'lgandagina ingichka chiziq |
| `--brass` | `#7A5C30` | `#C9A66B` | Aksent: loyalty, belgi, tanlangan holat |
| `--sale` | `#9B2C2C` | `#E07A7A` | Faqat chegirma narxi |
| `--ok` | `#2E6B4F` | `#6BB592` | Mavjud, to'landi |

Qoidalar: 60% surface, 30% ink, ≤5% brass. Gradient — taqiqlangan.
Asosiy CTA — to'q `ink` rangdagi tekis tugma (soyasiz): eng muhim harakat eng kontrastli.

## Tipografiya
SF Pro hissi: `-apple-system, BlinkMacSystemFont, "SF Pro Text"` — Apple qurilmalarda haqiqiy SF Pro.
Android/Windows uchun zaxira: **Inter** (variable, oʻ/gʻ belgilari bor).
SF Pro'ni web-font sifatida yuklamaymiz — Apple litsenziyasi bunga ruxsat bermaydi.

- Display: 600 vazn, `-0.025em` tracking, line-height 1.05
- Sarlavha: 600, `-0.015em`
- Matn: 400, 16px, line-height 1.5, tracking 0
- Narx: tabular-nums

## Shakl
- Radius ierarxiyasi: tugma/chip 999px (pill), karta 20px, sheet 28px, rasm 16px
- Bo'shliq shkalasi: 4 · 8 · 12 · 16 · 24 · 32 · 48 · 72
- Touch target ≥ 44px

## Telegram Mini App
- `themeParams` dan light/dark aniqlanadi, header va bottom bar rangi `--surface` ga sozlanadi
- MainButton o'rniga o'z sticky CTA'miz (web bilan bir xil ko'rinish), haptic feedback qo'shiladi
