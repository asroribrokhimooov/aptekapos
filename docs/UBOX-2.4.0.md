# Ubox POS 2.4.0 · Tekshiruv hisoboti

2026-yil 20-dekabr · Veterinariya aptekasi · Windows x64

2.4.0 versiyasiga [Telegram orqali kirish, shaxsiy parol va 36 ustunli import](UBOX-2.3.0.md) ham kiradi. [Oldingi auditdagi 73 ta band](../AUDIT-2026-12-19.md) alohida saqlangan. Ushbu hisobot keyingi 13 ta talab va qayta tekshiruvda topilgan muammolarni qamrab oladi.

## 01 · Komissiya va chek

Avval karta va o‘tkazma komissiyasi asosan bankka topshirish paytida hisoblangan. Endi to‘lov oynasida stavka, ushlanma va bankka tushishi kutilayotgan summa ko‘rinadi. Chekda savdo paytidagi stavka saqlanadi. Qayta chop etilganda keyingi sozlamalar uni o‘zgartirmaydi. Apteka komissiyasi xaridordan olinadigan summani oshirmaydi.

Tekshiruvda 25 000 so‘m karta savdosiga 1,5% qo‘llandi. Komissiya 375 so‘m, bankka kutilgan tushum 24 625 so‘m chiqdi. Aralash to‘lovda 20 000 so‘mning 1,25 foizi va 21 900 so‘mning 2,5 foizi alohida yaxlitlandi. Jami kutilgan ushlanma 798 so‘m bo‘ldi. Bank ko‘chirmasi bo‘yicha 797 so‘m kiritilganda xarajatga 797 so‘m bir marta yozildi.

[To‘lov](ubox-2.4.0/fee.png) · [Chek](ubox-2.4.0/fee-receipt.png)

## 02 · Kassa ko‘rinishi

**Sozlamalar → Kassa → Tovarlarni tez tanlash** orqali avtomatik ko‘rinish, ro‘yxat yoki 2–6 ustun tanlanadi. Bir sahifada 12, 24, 48 yoki 96 ta tovar chiqarish mumkin. Rasmni o‘chirsa bo‘ladi. Kassada guruh, nom, yangilik, qoldiq va narx bo‘yicha tanlash bor. Tor oynada ustunlar soni kamayadi. Qoldiq va narx sotish uchun yetarli birlik bo‘yicha tekshiriladi.

[Sozlamalar](ubox-2.4.0/pos-settings.png) · [Ikki ustun](ubox-2.4.0/pos-two.png) · [Ro‘yxat](ubox-2.4.0/pos-list.png)

## 03 · Bosh sahifa

Pul qoldig‘i kartasi bevosita grafik ostiga o‘tdi. Ochiq smena va oy ko‘rsatkichlari yonma-yon ustunda joylashdi. Naqd pul, bank va tranzit alohida ko‘rsatiladi. 5710 hisobidagi pul hali bank hisobiga tushmagan.

[Grafik va pul qoldig‘i](ubox-2.4.0/dashboard-balances.png)

## 04 · Smena oynasi va chop etish

X yoki Z hisobot, to‘liq hisobot, tovarlar va barcha cheklar uchun alohida ko‘rish oynasi ochiladi. Undan PDF saqlash va printerga yuborish mumkin. Printer topilmasa sabab chiqadi. 500 tadan ko‘p chek bo‘lsa keyingi sahifalar ham so‘raladi. Qaytarilgan yoki bekor qilingan chek nusxasida holat yoziladi.

To‘rtta tugma sinovda to‘rtta turli mazmun ochdi. Chrome orqali to‘rtta PDF yaratildi. Elektron printer ko‘prigining muvaffaqiyatli saqlash va printer yo‘q holatlari taqlid qilindi. Qog‘ozga chiqarish haqiqiy printerda tekshirilmadi.

[To‘liq hisobot](ubox-2.4.0/shift-full.png) · [Cheklar](ubox-2.4.0/shift-receipts.png)

## 05 · Yetkazib beruvchilar va inventarizatsiya

Yetkazib beruvchining boshlang‘ich qarzi, kirimi, bekor qilingan amallari, to‘lovi, qaytarimi va bo‘nagi ajratildi. Tarixdagi avvalgi qator chegaralari olib tashlandi. Sanoqda tahrir boshlangan vaqtdagi qoldiq saqlanadi. Shu orada sotuv bo‘lsa, tizim qayta sanashni so‘raydi. Kasr miqdorni tasodifan o‘n baravar oshirib yuborish bartaraf etildi.

Yetti partiya sanaldi va hujjat yopildi. Ochiq sanoqdagi partiyani bekor qilish hamda bekor qilingan kirimdan QQSni ikkinchi marta yechish holatlari uchun testlar qo‘shildi.

[Yetkazib beruvchi](ubox-2.4.0/supplier.png) · [Yopilgan sanoq](ubox-2.4.0/closed-count.png)

## 06 · Pul va xarajatlar

Amallarga sabab va asos hujjati raqamini yozish, shu ma’lumotlar bo‘yicha qidirish, kirim va chiqim tafsilotlarini ko‘rish mumkin. Takroriy so‘rovlarni tanish qo‘shildi. Kassir o‘z smenasi qutisida mavjud naqd puldan ortiq xarajat kirita olmaydi. Asos hujjati raqami ixtiyoriy. Tashqi dalilni foydalanuvchi kiritadi.

Sinovda 20 000 so‘m kirim va 3 500 so‘m chiqimdan keyin ham naqd pul, ham smena qoldig‘i 16 500 so‘mga ko‘paydi. Xarajat CH-24-01 raqami orqali topildi.

[Hujjat bo‘yicha qidirish](ubox-2.4.0/cash-proof.png)

## 07 · Hisobotlar va solishtirish

Kassa, bank va tranzit orasidagi ichki o‘tkazmalar tashqi daromad yoki xarajatga ikki marta yozilmaydi. Komissiya, bo‘nak, mijoz qaytarimi va hisobdan chiqarilgan qarzlar bo‘yicha jamlar tekshirildi. Muddati o‘tgan tovarlar sotiladigan qoldiqdan ajratildi. Inventarizatsiya holatlari, xarid qaytarimi va eksportdagi tannarx yaxlitlashi tuzatildi.

Ikki partiyaning har birida 2,50 so‘mlik bitta birlik qolganda, ombor qiymati va eksport bir xil partiya qoidasi bilan hisoblanadi. 201 ta chek va 201 ta to‘lov bo‘lgan mijoz uchun ham tarixning to‘liq jamlari tekshirildi. PDF yaratuvchida bir jadvalga 5 000 qator chegarasi bor. Kattaroq tarix uchun to‘liq eksportdan foydalaning.

## 08 · Ta’sischi rejimi

Ish haqi menyusi va yangi maosh, avans, xodim qarzi, ish haqiga oid soliq hamda hujjat amallari standart rejimda o‘chirildi. Mavjud tarixiy yozuvlar va qoldiqlar saqlandi. Xodimlar bo‘limi tizimga kirish huquqlarini boshqarish uchun qolgan. Ta’sischining shaxsiy amallari va dividendlar alohida yuritiladi.

## 09 · Hujjatlarni ko‘rish

Ko‘z belgisi orqali hujjat ilovaning o‘zida ochiladi. X yoki Escape uni yopadi. Rasm va PDF asl ko‘rinishda, Word va ODT matn sifatida, Excel jadval sifatida, ZIP tarkibidagi fayllar ro‘yxat sifatida ko‘rsatiladi. Excel formulalari matn bo‘lib ko‘rinadi. Murakkab, eski yoki parol bilan himoyalangan fayllarda asl joylashuvni to‘liq tiklash kafolatlanmaydi. Asl faylni yuklab olish tugmasi saqlangan.

[Hujjat oynasi](ubox-2.4.0/doc-popup.png)

## 10 · Zaxira va tiklash

**Sozlamalar → Zaxira va tiklash** bo‘limida nusxa olish, mahalliy tarixni ko‘rish, hujjatlar bilan ZIP yuklash va faylni avval tekshirish mumkin. Windows menyusi ham shu tekshiruvdan o‘tadi. Baza tuzilishi, faol ega, bog‘lanishlar, nazorat yig‘indisi va biriktirilgan hujjatlar tekshiriladi. Tiklashda boshqa API amallari vaqtincha cheklanadi. Oldingi baza alohida saqlanadi.

Sinovlar buzilgan arxiv va hujjatni rad etish, bir xil o‘lchamdagi shikastlangan faylni tiklash, ruxsatsiz foydalanuvchini cheklash va sxemani yangilash uzilganda oldingi bazaga qaytishni qamradi. Yangi kompyuterga **to‘liq ZIP** olib o‘ting. Yolg‘iz DB fayli bilan hujjatlar yetishmasligi mumkin.

[Tiklashdan oldingi tekshiruv](ubox-2.4.0/backup-verify.png)

## 11 · Kirim, chiqim va qaytarish

Qabul qilingan tovar, bekor qilingan kirim, qaytarish, xarajat QQS va partiya bo‘yicha qiymat bog‘liqligi tekshirildi. Amaldagi pul maydonlari butun so‘mda ishlaydi. Kasrli tannarx partiya qiymati o‘zgarishi orqali hisoblanadi. Ilovaga kasrli pul kiritish imkoniyati qo‘shilmadi.

## 12 · Qayta tekshiruv

- Backendda 144 ta va botda 47 ta avtomatik test o‘tdi. Jami 191 ta.
- TypeScript, ESLint, Ruff va Windows uchun statik panel yig‘ilishi tekshirildi.
- Chrome’da 1440 va 375 piksel kengliklarda 48 ta sahifa va oyna holati sinovdan o‘tdi. Keyin smena, xarajat, to‘lov, hujjat, yetkazib beruvchi, inventarizatsiya va tiklash bo‘yicha alohida amallar bajarildi.
- Uchta mustaqil qayta tekshiruvda topilgan xatolar bo‘yicha kod va regressiya testlari yangilandi.
- Sinov ma’lumotlari alohida SQLite bazalariga yozildi. Ishchi bazaga savdo kiritilmadi va undan tiklash sinovi uchun foydalanilmadi.

## 13 · Joylashuv va foydalanish

Asosiy qiymat, sarlavha va izoh alohida o‘lchamlarda ko‘rsatiladi. Uzun summalar va izohlar sig‘magan joyda yangi qatorga tushadi. Modal oynalarning pastki qismidagi amallar va xato xabarlari klaviatura bilan ham tekshirildi. Avtomatik tekshiruvlar barcha ekran va qurilmalarda xatolik bo‘lmasligini kafolatlamaydi.

## O‘rnatishdan oldin

To‘liq ZIP zaxira oling. Ishchi smenadagi amallarni yakunlang va ilovani yoping. Yangilashdan so‘ng kassa, bank, tranzit, ombor va qarzlar qoldig‘ini tekshiring. Eski cheklarda stavka saqlanmagan bo‘lsa tarixiy komissiya o‘ylab topilmaydi. Avvalgi versiyadan qolgan ochiq tranzitga amaldagi stavka qo‘llanishi mumkin. Bank ko‘chirmasi bilan solishtiring.

Telegram tasdig‘i sinov javobi bilan tekshirildi. Asl muammoli import fayli berilmaganligi sababli sun’iy Excel va CSV ishlatildi. Tashqi bank, fiskal qurilma, Telegram akkaunti va jismoniy printer bilan jonli sinov o‘tkazilmadi.

## Windows paketi

UboxPOS-Setup-2.4.0.exe · Windows x64 · 177 728 522 bayt. O‘rnatuvchi va yuklash papkasidagi nusxa solishtirildi. Yuklash xizmati 2.4.0 versiyasini qaytardi. Sertifikat sozlanmagani sababli o‘rnatuvchi raqamli imzosiz. Windows ogohlantirishi mumkin.

SHA-256 · 16906746F0609CA6388A5F408EE1999F8B31439580B5473AEB48D7A07427EA45

Paketdagi server va panel alohida bazada ishga tushirildi. Kirish, bosh sahifa, kassa, hisobot, hujjat, sozlama va pul sahifalari Chrome’da tekshirildi. Bosh sahifa, kassa va hisobotlarda uzun summalar 320, 375, 768, 1024 va 1440 pikselda sinovdan o‘tdi.

Ikki qatorli CSV faylni avval ko‘rishda baza o‘zgarmadi. Tasdiqlangach bitta tovar qoldiq bilan qo‘shildi. Noaniq narxli ikkinchi qator uchun xato ko‘rsatildi. 36 ustunli Excel shabloni ochildi. Savdo takror yuborilganda chek takrorlanmadi. Stavka o‘zgargach, oldingi chekdagi komissiya o‘zgarmadi. ZIP tekshiruvida 8 ta tovar, 8 ta savdo, 1 ta mijoz va 1 ta hujjat qaytdi. Yakuniy hisob tekshiruvi tafovut topmadi.

Sinov uchun kompyuterdagi amaldagi dastur almashtirilmadi. Windows o‘rnatuvchisining o‘zi ishga tushirilmadi.
