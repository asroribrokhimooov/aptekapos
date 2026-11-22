# AptekaPOS — web panel

Veterinariya aptekasi uchun kassa (POS) va boshqaruv paneli: Next.js 16, React 19, Tailwind v4.

## Ishga tushirish

```bash
pnpm install
cp .env.example .env.local    # NEXT_PUBLIC_API_URL — backend manzili
pnpm dev                      # http://localhost:3001
```

Backend (`../backend`) `http://localhost:8000` da ishlab turishi kerak.

## Bo'limlar

| Bo'lim | Yo'l | Kimlar uchun |
| --- | --- | --- |
| Kassa (POS) | `/pos` | ega, menejer, kassir |
| Umumiy ko'rinish | `/` | hamma |
| Cheklar, qaytarishlar | `/sales` | hamma |
| Smenalar (X/Z hisobot) | `/shifts` | ega, menejer, buxgalter, kassir |
| Mijozlar va nasiya | `/customers` | hamma |
| Tovarlar, Excel import/eksport | `/products` | hamma (tahrir: ombor) |
| Qoldiq, muddat, buyurtma ro'yxati | `/stock` | hamma |
| Kirimlar | `/purchases` | ombor, buxgalter |
| Hisobdan chiqarish | `/writeoffs` | ombor |
| Inventarizatsiya | `/counts` | ombor |
| Yetkazib beruvchilar | `/suppliers` | ombor, buxgalter |
| Pul va xarajatlar | `/cash` | moliya, kassir |
| Hisobotlar | `/reports` | ega, menejer, buxgalter |
| Buxgalteriya (balans, 2-shakl, aylanma-saldo, jurnal) | `/accounting` | ega, buxgalter |
| Soliqlar | `/taxes` | ega, buxgalter |
| Ish haqi | `/payroll` | ega, buxgalter |
| Jurnal (audit) | `/audit` | ega, menejer |
| Xodimlar | `/staff` | ega |
| Sozlamalar | `/settings` | hamma (profil), ega (apteka) |

Rollar tekshiruvi asosan backendda; panel faqat menyuni moslaydi.

## Kassa tezkor tugmalari

- **F2** — qidiruv / skaner maydoni
- **F4** — to'lov oynasi
- **F8** — chekni kechiktirish
- Skaner istalgan joyda ishlaydi: kursor qidiruv maydoniga o'zi o'tadi.

Chek termoprinterda (58 yoki 80 mm) brauzerning chop etish oynasi orqali chiqadi. Chrome'ni `--kiosk-printing` bilan ochsangiz, chek so'rovsiz chiqadi.

> Next.js 16 da o'zgarishlar bor — kod yozishdan oldin `node_modules/next/dist/docs/` ni o'qing (AGENTS.md).
