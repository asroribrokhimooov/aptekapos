# Ubox POS 2.3.0

2026-yil 19-dekabr · Windows x64

## Kirish va parol

1. Ega **Sozlamalar → Telegram orqali kirish** bo‘limida ulanishni tekshiradi. Serverda berilgan kalitlar ustuvor. Yangi qurilmaga ko‘chirilganda uning alohida sozlamalarini tekshiring.
2. **Xodimlar** orqali xodimning loginini, rolini va Telegram ID raqamini kiriting. **Parolni xodim Telegram orqali yaratsin** tanlansa, vaqtinchalik parol berishga hojat yo‘q.
3. Xodim **Telegram orqali kirish** tugmasini bosib, Telegram’da tasdiqlaydi. Shaxsiy login va parolini yaratguncha panel ochilmaydi. Har kimga ochiq ro‘yxatdan o‘tish yo‘q.
4. Keyingi kirishda Telegram yoki login va parolni tanlang. **Sozlamalar → Profil va xavfsizlik → Parolni almashtirish** orqali joriy va yangi parolni kiriting.
5. Umumiy kassada **Bu qurilmada eslab qolish** belgisini o‘chiq qoldiring. Telegram’ni profilga ulashni ayni foydalanuvchi yakunlashi kerak.

## Import auditi

| Avvalgi muammo | 2.3.0 da qanday ishlaydi |
| --- | --- |
| Bir nechta varaqdan faqat bittasi tanlanardi | Nomi aniqlangan har bir jadval o‘qiladi. Tanilmagan varaqlar va ustunlar alohida ko‘rsatiladi. |
| Shablonda ayrim veterinariya va savdo maydonlari yo‘q edi | 36 ustun dori shakli, mamlakat, guvohnoma, saqlash harorati, go‘sht va sut uchun kutish kunlari, retsept, markirovka va birliklarni qamrab oladi. |
| Excel varaq o‘lchamini noto‘g‘ri ko‘rsatganda oxirgi qatorlar tushib qolardi | XLSX ichidagi qatorlar qayta o‘qiladi. Hisoblanmagan formula yoki xatoli katak manzili bilan ko‘rsatiladi. |
| Boshidagi nollar va foizlar yo‘qolishi mumkin edi | Matnli kodlar, nol bilan to‘ldirilgan son formatlari va foizlar taniladi. Uzun raqamlarni Excel’ga boshidan matn qilib kiriting. |
| Bir xil nom yoki zid kodlar boshqa mahsulotni yangilashi mumkin edi | Ichki kod va shtrix-kod tekshiriladi. Bir nomdagi turli kodli mahsulotlar alohida saqlanadi. Zid identifikatorlar xato beradi. |
| Kasr miqdor yoki noaniq matnli narx boshqacha talqin qilinardi | Miqdorni asosiy birlikda butun son bilan, narxni 12000 yoki 12 000 kabi kiriting. 12,000 singari noaniq matn qatori izoh bilan qaytariladi. |
| Ayrim xatolar va o‘tkazib yuborilgan qoldiqlarni aniqlash qiyin edi | Barcha xatolar, varaq va qator, tanilgan ustunlar, nol narx va qoldiq bo‘yicha ogohlantirishlar tasdiqlashdan oldin chiqadi. |
| Natija tekshiruvsiz saqlanardi | Oldindan tekshiruv bazaga yozuv qoldirmaydi. Xatolar bo‘lsa faylni tuzatish yoki faqat to‘g‘ri qatorlarni saqlash mumkin. |

### Tovar kiritish tartibi

1. **Tovarlar → Import** orqali shablonni yuklab oling. Fayl chegarasi 10 MB va 20 000 ta mahsulot qatori. Excel, CSV, TSV, TXT, ODS, DOCX, HTML va JSON jadvallari qabul qilinadi.
2. Har bir mahsulot varag‘ida **Nomi** ustuni bo‘lsin. **Kod**, **Shtrix-kod** va **IKPU** ustunlarini matn shaklida to‘ldiring. Bir nechta shtrix-kodni nuqtali vergul bilan ajrating. Qo‘shimcha birliklar uchun shablon sarlavhalaridagi izohlarni o‘qing.
3. **Qoldiq** va **Kirim narxi** eng kichik birlikda yoziladi. Yangi mahsulotning turli partiyalari uchun bir xil tovar kodi bilan alohida satrlar kiriting. Har biriga o‘z partiya raqami, miqdori va yaroqlilik sanasini yozing.
4. Faylni tanlang. Tanilmagan ustunlar va varaqlarni, narxlarni va xatolarni tekshiring. **Qoldiq qatorlari** boshlang‘ich kirimga tushadigan satrlar sonini bildiradi. Tovarlarning jami dona soni alohida hisoblanadi.
5. **Importni tasdiqlash** tugmasini bosing. Qisman saqlash tanlansa, qolgan xato qatorlarni tuzatib alohida yuklang. Natija va kirim raqamini tekshiring.

**Qoldiqni himoyalash.** Ombor tarixi bor mahsulot qayta yuklansa, kartochkadagi to‘ldirilgan maydonlar yangilanadi. Qoldiq takroran qo‘shilmaydi. Yangi partiya uchun **Kirimlar**, haqiqiy sanovdagi tafovut uchun **Inventarizatsiya** bo‘limidan foydalaning. Katalog eksporti sotiladigan qoldiq, so‘nggi tannarx va yaqin muddatni umumlashtiradi. Barcha partiyalar va operatsiyalarni ko‘chirish uchun baza zaxirasidan foydalaning.

## Interfeys

Kassa, bosh sahifa va hisobotlarda karta sarlavhasi, asosiy qiymat va izoh uchun uchta o‘lcham ishlatiladi. Karta kengligi raqam o‘lchamiga ta’sir qiladi. Uzun izohlar keyingi qatorga o‘tadi. Kassa jami, narxlar va asosiy tugmalar uchun ko‘k aksent saqlandi. Menyu va odatdagi ish ketma-ketligi saqlandi.

## Tekshiruv doirasi

[Avvalgi to‘liq audit](../AUDIT-2026-12-19.md) savdo, buxgalteriya va boshqa bo‘limlarni qamrab oladi. Ushbu bosqichda alohida sinov bazalari, yaratilgan Excel va CSV fayllari hamda Telegram tasdig‘ining sinov javobi ishlatildi. Haqiqiy Telegram akkaunti, do‘konning asl import fayli va ishchi bazasida sinov o‘tkazilmadi.

## Sinov rasmlari

[Kirish](ubox-2.3.0/login.png) · [Import](ubox-2.3.0/import-final.png) · [Kassa](ubox-2.3.0/pos.png) · [Umumiy](ubox-2.3.0/home.png) · [Hisobot](ubox-2.3.0/reports-m.png)
