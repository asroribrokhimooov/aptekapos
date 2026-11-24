# Ubox POS — buxgalteriya va soliq bo'yicha domlalarga savollar

24.11.2026

## Kirish: domlaga nima deyiladi

Bitta veterinariya dorixonasi uchun kassa va avtomatik buxgalteriya dasturi (Ubox POS) qilyapmiz. Dastur har bir operatsiyada ikki tomonlama provodkani o'zi beradi va soliqlarni o'zi hisoblaydi. Bu hisob siyosati, provodkalar va soliq hisob-kitoblari to'g'riligini tekshirib berishingizni so'raymiz.

**Javob berish tartibi.** Har bir savol yonida dastur hozir nima qilishi yozilgan. Domla uchta javobdan birini beradi:

1. **To'g'ri** — o'zgartirish kerak emas.
2. **Noto'g'ri** — qanday bo'lishi kerak (to'g'ri provodka yoki formula).
3. **Bog'liq** — qaysi shartga bog'liq (korxona shakli, soliq rejimi, aylanma hajmi).

Iloji bo'lsa, Soliq kodeksi yoki BHMS moddasi raqamini ham yozib bersinlar.

**Tushuntirish uchun atamalar**

| Atama | Ma'nosi |
| --- | --- |
| Provodka | Operatsiyaning ikki schyotga yozilishi: Dt (debet) va Kt (kredit) |
| Partiya | Bir kirim hujjati bilan kelgan bir xil tovar: o'z narxi va yaroqlilik muddati bor |
| FEFO | Sotuvda avval yaroqlilik muddati eng yaqin partiya chiqadi |
| Tannarx | Tovarning sotib olingan narxi (QQSsiz) |
| Nasiya | Mijozga qarzga sotish |
| Smena | Kassirning kassani ochib-yopgan ish vaqti |
| Sozlamalar | Dasturdagi soliq stavkalari; ularni ega o'zgartira oladi |

## 1. Korxona shakli va soliq rejimi

Dasturda hozir ikki rejim bor: aylanmadan olinadigan soliq (4%) va QQS (12%) + foyda solig'i (15%). Qolgan hamma hisob qaysi rejim tanlanganiga bog'liq, shuning uchun bu bo'lim birinchi.

1. Kichik veterinariya dorixonasi uchun qaysi shakl qulay: YaTT, MChJ yoki oilaviy korxona? Shakliga qarab buxgalteriya hisobi va soliqlar qanday farq qiladi? YaTT ikki tomonlama buxgalteriya yuritishi shartmi?
2. Aylanmadan olinadigan soliq va QQS rejimi o'rtasidagi chegara hozir qancha (yillik aylanma)? Chegaradan oshgach QQSga qachondan va qanday tartibda o'tiladi? Chegaradan oshmasdan ixtiyoriy QQSga o'tish mumkinmi va qachon foydali?
3. Dasturda aylanma soliq **4%**. Dorixona (veterinariya preparatlari savdosi) uchun stavka shumi? Faoliyat turi yoki hududga qarab boshqa stavka yoki imtiyoz bormi?
4. Aylanma soliq bazasiga nima kiradi? Dasturda: sotuv tushumi + boshqa daromadlar (masalan, kassa ortiqchasi). Qaytarishlar va chegirmalar bazadan ayiriladimi? Nasiyaga sotilgan, puli hali olinmagan tovar shu oy bazasiga kiradimi?
5. Veterinariya dori vositalari QQSdan ozod qilinganmi? Ro'yxat qayerda belgilanadi? Ozod tovar bilan oddiy tovar (yem, aksessuar) birga sotilsa, kirim QQSi qanday taqsimlanadi?
6. Aylanma soliq to'lovchisi bo'lsak, yetkazib beruvchi hisob-fakturasidagi QQS bilan nima qilamiz: tovar tannarxiga qo'shamizmi?
7. Yil davomida rejim o'zgarsa (QQSga o'tilsa), o'sha kundagi ombordagi tovar qoldig'i va undagi QQS qanday hisobga olinadi?

## 2. Hisob siyosati va schyotlar rejasi

Dastur BHMS 21 schyotlar rejasidan quyidagi 18 ta schyotni ishlatadi. Domla ro'yxatni tekshirib, yetishmaydigan yoki ortiqcha schyotlarni belgilasin.

| Schyot | Nomi | Dasturda nima uchun |
| --- | --- | --- |
| 2900 | Tovarlar | Ombordagi tovar tannarxda |
| 4010 | Xaridorlardan olinadigan schyotlar | Mijozlarning nasiya qarzi |
| 4410 | Byudjetga bo'nak to'lovlari | Kirim QQS |
| 5010 | Kassa | Naqd pul |
| 5110 | Hisob-kitob schyoti | Karta va o'tkazma |
| 6010 | Yetkazib beruvchilarga to'lanadigan schyotlar | Yetkazib beruvchilarga qarz |
| 6410 | Byudjetga to'lovlar bo'yicha qarz | Barcha soliqlar (bitta schyotda) |
| 6520 | Ijtimoiy soliq bo'yicha qarz | Ijtimoiy soliq |
| 6710 | Mehnatga haq to'lash bo'yicha qarz | Xodimlarga ish haqi qarzi |
| 8710 | Taqsimlanmagan foyda | Boshlang'ich qoldiqlar, egasi pul kiritishi va olishi |
| 9020 | Tovarlarni sotishdan daromad | Sotuv tushumi (QQSsiz) |
| 9040 | Sotilgan tovarlarning qaytarilishi | Xaridor qaytargan tovar |
| 9120 | Sotilgan tovarlar tannarxi | Sotilgan tovar tannarxi |
| 9390 | Boshqa operatsion daromadlar | Kassa va inventarizatsiya ortiqchasi |
| 9410 | Sotish xarajatlari | Transport, reklama |
| 9420 | Ma'muriy xarajatlar | Ijara, kommunal, internet, bank komissiyasi |
| 9430 | Boshqa operatsion xarajatlar | Kamomad, muddati o'tgan tovar |
| 9810 | Soliq xarajatlari | Aylanma soliq, foyda solig'i |

8. Ro'yxat to'g'rimi? Qaysi schyotlar yetishmaydi (masalan, ta'sischi bilan hisob-kitob, ustav kapitali, avanslar, asosiy vositalar)?
9. Hamma soliqlar bitta 6410 schyotida turibdi. Har bir soliq uchun alohida subschyot kerakmi (QQS, aylanma soliq, foyda solig'i, JShDS)?
10. Egasi kassadan o'zi uchun pul olsa yoki kassaga o'z pulini qo'shsa, dastur 8710 schyotidan foydalanadi. YaTT va MChJ uchun bu to'g'rimi? MChJda bu dividend hisoblanadimi (dividend solig'i)?
11. Karta terminali orqali tushgan pul darhol 5110 ga yoziladi. Aslida pul bankka 1–2 kunda, komissiya ayirilib tushadi. 5710 ("yo'ldagi pul") orqali hisoblash kerakmi? Bank komissiyasi qaysi schyotga yoziladi?
12. Boshlang'ich qoldiqlar (dastur ishga tushgan kundagi tovar, mijoz va yetkazib beruvchi qarzlari) 8710 orqali kiritilyapti. To'g'rimi yoki boshqa usul kerakmi?
13. Hisob siyosati hujjatini yozishimiz kerakmi? Unda nimalar bo'lishi shart (tannarx usuli, inventarizatsiya muddati, hisobot davri)? Namunasi bormi?

## 3. Tovar hisobi, tannarx va inventarizatsiya

Tovar partiyalar bo'yicha hisoblanadi: har kirimning o'z narxi va muddati bor. Sotuvda avval muddati eng yaqin partiya chiqadi va o'sha partiyaning haqiqiy narxi tannarx bo'ladi.

| Operatsiya | Dasturdagi provodka |
| --- | --- |
| Kirim (aylanma soliq rejimi) | Dt 2900 – Kt 6010 (yoki 5010/5110, darhol to'lansa) |
| Kirim (QQS rejimi) | Dt 2900 (QQSsiz) + Dt 4410 (QQS) – Kt 6010 |
| Yetkazib beruvchiga to'lov | Dt 6010 – Kt 5010 / 5110 |
| Yetkazib beruvchiga qaytarish | Dt 6010 – Kt 2900 + Kt 4410 (QQS) |
| Muddati o'tgan yoki buzilgan tovarni chiqarish | Dt 9430 – Kt 2900 |
| Inventarizatsiya kamomadi | Dt 9430 – Kt 2900 |
| Inventarizatsiya ortiqchasi | Dt 2900 – Kt 9390 |

14. Partiyalar bo'yicha haqiqiy narx bilan hisoblash (sotuvda avval muddati yaqin partiya chiqadi) BHMS 4 bo'yicha ruxsat etilganmi? Yoki FIFO yoki o'rtacha tannarx majburiymi?
15. Xariddagi transport va yetkazish xarajati tovar tannarxiga qo'shilishi kerakmi yoki to'g'ridan-to'g'ri 9410 ga yoziladimi?
16. Yetkazib beruvchi bonus yoki chegirma bersa (masalan, 10 ta olsangiz 1 ta bepul), qanday hisobga olinadi?
17. Muddati o'tgan dorini chiqarish: Dt 9430 – Kt 2900 to'g'rimi? Qanday hujjat kerak (dalolatnoma, komissiya, yo'q qilish akti)? QQS rejimida kirim QQSini tiklash kerakmi? Bu xarajat foyda solig'i bazasidan chegiriladimi?
18. Inventarizatsiya qanchalik tez-tez majburiy? Kamomadni 9430 o'rniga 5910 yoki 4730 (aybdor shaxs) orqali o'tkazish kerakmi? Tabiiy kamayish me'yorlari dorixonaga tegishlimi?
19. Yetkazib beruvchiga qaytarish provodkasi to'g'rimi? Qanday hujjat kerak (qaytarish hisob-fakturasi, elektron hisob-faktura)?
20. Bir tovar har xil birlikda sotiladi (quti, blister, dona). Hisob eng kichik birlikda (dona) yuritiladi. Bu yetarlimi?
21. Bepul berilgan (sovg'a) yoki o'z ehtiyoji uchun olingan tovar qanday hisobdan chiqariladi? Unga QQS yoki aylanma soliq hisoblanadimi?

## 4. Sotuv, qaytarish, chegirma va kassa

Har bir sotuv ikki provodka beradi: tushum va tannarx. QQS rejimida QQS sotuv narxi ichidan ajratiladi (narx × 12 / 112).

| Operatsiya | Dasturdagi provodka |
| --- | --- |
| Sotuv — tushum | Dt 5010 / 5110 / 4010 – Kt 9020 (QQSsiz) + Kt 6410 (QQS) |
| Sotuv — tannarx | Dt 9120 – Kt 2900 |
| Mijoz nasiya qarzini to'lashi | Dt 5010 / 5110 – Kt 4010 |
| Xaridor qaytargan tovar | Dt 9040 (QQSsiz) + Dt 6410 (QQS) – Kt 5010 / 5110 / 4010 |
| Qaytarish — tannarx | Dt 2900 – Kt 9120 |
| Smena kassa kamomadi | Dt 9430 – Kt 5010 |
| Smena kassa ortiqchasi | Dt 5010 – Kt 9390 |
| Xarajat (ijara, kommunal va h.k.) | Dt 9410 / 9420 / 9430 – Kt 5010 / 5110 |

22. Sotuv va qaytarish provodkalari to'g'rimi? Qaytarishni 9040 da alohida ko'rsatish kerakmi yoki 9020 ni kamaytirish kerakmi?
23. Chekdagi chegirma tushumni kamaytiradimi (dasturda shunday) yoki alohida xarajat sifatida ko'rsatilishi kerakmi? Doimiy mijozga beriladigan chegirma uchun qanday hujjat kerak?
24. Nasiyaga sotilgan tovar qaytarilsa, avval mijoz qarzidan ayirib, qolganini pul bilan qaytaryapmiz. To'g'rimi?
25. Nasiya qarzi uzoq to'lanmasa: qachon umidsiz qarz deb hisobdan chiqariladi? Qaysi schyotga? Bu xarajat soliq bazasidan chegiriladimi?
26. Mijoz oldindan pul to'lab qo'ysa (avans), qaysi schyotga yoziladi (5010 – 6310?) va soliq qachon hisoblanadi?
27. Kassa kamomadi kassirdan undirilishi kerakmi (4730 orqali)? Ortiqcha soliqqa tortiladimi?
28. Kassadagi pulni bankka topshirish (inkassatsiya) va egasi kassadan pul olishi qanday rasmiylashtiriladi (kassa orderi, ish haqi hisobidan)?
29. Sotuvdan keyin narx tuzatilsa yoki chek xato urilsa (bekor qilish), qanday provodka va hujjat kerak?

## 5. QQS (QQS rejimiga o'tilsa)

Dastur har oy to'lanadigan QQSni shunday hisoblaydi:

**To'lanadigan QQS = max(0; Sotuv QQSi − (Shu oy kirim QQSi + O'tgan oylardan qolgan kirim QQSi))**

Kirim QQSi sotuv QQSidan ko'p bo'lsa, farq keyingi oyga o'tadi. Sotuv narxi ichidagi QQS: narx × 12 / 112, butun so'mga yaxlitlanadi. Oy yakunida hisoblangan QQS provodkasi: Dt 6410 – Kt 4410 (o'zaro hisob).

30. Stavka 12% va narx ichidan ajratish formulasi (narx × 12 / 112) to'g'rimi? Yaxlitlash qanday bo'lishi kerak: har chekda, har qatorda yoki oy yakunida?
31. Oylik QQS hisobi tartibi to'g'rimi? Ortiqcha kirim QQSini keyingi oyga o'tkazish to'g'rimi yoki qaytarib olish mumkinmi?
32. Kirim QQSini hisobga olish uchun nima shart: elektron hisob-faktura (Didox, Faktura.uz va h.k.), to'lov qilinganligi, tovar kirim qilinganligi?
33. QQSdan ozod tovar va QQSli tovar birga sotilsa, kirim QQSi qanday taqsimlanadi (mutanosib usul)?
34. Xaridor tovarni qaytarganda sotuv QQSi kamayadimi? Buning uchun qanday hujjat kerak?
35. Muddati o'tgan yoki yo'qolgan tovar bo'yicha avval hisobga olingan kirim QQSi qaytarilishi (tiklanishi) kerakmi?
36. QQS hisoboti qaysi davr uchun (oylik yoki choraklik) va qaysi kungacha topshiriladi?

## 6. Foyda solig'i, ish haqi va boshqa soliqlar

Dasturdagi stavkalar sozlamalarda o'zgartiriladi. Domla hozirgi to'g'ri qiymatlarni aytsin.

| Soliq | Dasturda | Bazasi (dasturda) | Provodka |
| --- | --- | --- | --- |
| Aylanma soliq | 4% | Oylik tushum + boshqa daromad | Dt 9810 – Kt 6410 |
| Foyda solig'i (QQS rejimida) | 15% | Buxgalteriyadagi foyda (manfiy bo'lsa 0) | Dt 9810 – Kt 6410 |
| JShDS (ish haqidan) | 12% | Hisoblangan ish haqi | Kt 6410 |
| Ijtimoiy soliq (ish beruvchidan) | 12% | Hisoblangan ish haqi | Kt 6520 |
| Mol-mulk, yer, boshqa | Qo'lda kiritiladi | — | Dt 9810 – Kt 6410 |

Ish haqi hisoblanganda: Dt 9420 (ish haqi + ijtimoiy soliq) – Kt 6710 (qo'lga beriladigan), Kt 6410 (JShDS), Kt 6520 (ijtimoiy soliq). To'langanda: Dt 6710 – Kt 5010 / 5110.

37. Foyda solig'i 15% va buxgalteriyadagi foyda bo'yicha hisoblash to'g'rimi? Qaysi xarajatlar chegirilmaydi (soliq bazasiga qaytadi)? Zarar keyingi yillarga o'tkaziladimi?
38. Foyda solig'i qanday to'lanadi: oylik bo'nak, choraklik yoki yillik?
39. JShDS 12% va ijtimoiy soliq 12% hozir ham shundaymi? INPS (shaxsiy jamg'arib boriladigan pensiya) yoki boshqa ajratmalar bormi? Eng kam ish haqi bo'yicha cheklovlar bormi?
40. Ish haqi xarajati qaysi schyotga yozilishi kerak: 9420 (ma'muriy) yoki sotuvchilar uchun 9410 (sotish)?
41. YaTT egasining o'zi uchun qanday soliqlar bor (qat'iy belgilangan soliq, ijtimoiy soliq)?
42. Kasallik varaqasi, ta'til puli, mukofot qanday hisoblanadi va qaysi schyotga yoziladi? Dasturga qo'shish kerakmi?
43. Mol-mulk solig'i, yer solig'i va suv resurslari solig'ini kichik dorixona to'laydimi? Ijaradagi xonada ishlasak-chi?
44. Ijara haqi to'laganda soliq agenti bo'lamizmi (ijaraga beruvchi jismoniy shaxs bo'lsa, undan JShDS ushlab qolish)?
45. Har bir soliq qachon hisoblanadi va qaysi kungacha to'lanadi? Kechiksa penya qancha?

## 7. Hisobotlar, fiskal chek va hujjatlar

Dastur hozir shu hisobotlarni chiqaradi: balans, moliyaviy natijalar, aylanma-saldo vedomosti, kassa kitobi, sotuv, ombor, qarzlar, soliqlar (oylik va yillik). Fiskal chek ERA kassa apparati (PAX A930) orqali QR rejimda chiqadi.

46. Qaysi moliyaviy hisobotlar majburiy (1-shakl balans, 2-shakl moliyaviy natijalar va boshqalar)? Qaysi davr uchun, qaysi kungacha va qayerga topshiriladi?
47. Qaysi soliq hisobotlari topshiriladi (har oy, chorak, yil)? Har biri qaysi shaklda?
48. Balans va moliyaviy natijalar shakllaridagi qatorlar qaysi schyotlardan to'ldiriladi? Shablon yoki namuna bera olasizmi?
49. Onlayn kassa (fiskal chek) talablari: karta va nasiya sotuvi uchun ham chek majburiymi? Qaytarishda qaytarish cheki kerakmi? Nasiya qarzi keyin to'langanda chek uriladimi?
50. Kassa intizomi: kassada qoldiriladigan pul limiti, inkassatsiya, kirim-chiqim kassa orderlari, kassa kitobi. Kichik korxona uchun nimalar majburiy?
51. Dastur yuritadigan elektron registrlar (kassa kitobi, tovar daftari, aylanma-saldo vedomosti) soliq tekshiruvida qog'oz o'rniga yetarlimi? Ularni chop etib, imzolab saqlash kerakmi?
52. Hujjatlar necha yil saqlanishi kerak (cheklar, hisob-fakturalar, buxgalteriya registrlari)?
53. Elektron hisob-faktura (Didox, Faktura.uz) bilan ishlash majburiymi? Dasturni ular bilan bog'lash kerakmi?

## 8. Qo'shimcha savollar (dasturda hali yo'q)

Bu operatsiyalar dasturda hozir yo'q yoki soddalashtirilgan. Domla qaysilari kichik dorixona uchun kerakligini aytsin — shunga qarab qo'shamiz.

54. **Asosiy vositalar:** kompyuter, kassa apparati, sovutgich, javon. Qanday hisobga olinadi (0100 schyot), amortizatsiya qanday hisoblanadi? Qancha narxdan arzon narsa darhol xarajatga yoziladi?
55. **Ustav kapitali va ta'sischi:** MChJ ochilganda ustav kapitali qanday aks ettiriladi? Ta'sischi qarz bersa yoki olsa-chi?
56. **Bank:** bank xizmati, kredit, foizlar qanday yoziladi?
57. **Valyuta:** tovar chet el valyutasida sotib olinsa, kurs farqi qanday hisoblanadi?
58. **Davrni yopish:** oy yoki yil yopilgach, o'tgan davrdagi hujjatlarni o'zgartirishni taqiqlash kerakmi? Yil oxirida 9xxx schyotlar qanday yopiladi (9910 "Yakuniy moliyaviy natija" orqali)?
59. **Xatolarni tuzatish:** o'tgan oyda xato topilsa, o'sha oyni o'zgartiramizmi yoki shu oyda tuzatuvchi provodka beramizmi?
60. **Tovar markirovkasi:** veterinariya preparatlari uchun majburiy raqamli markirovka (DataMatrix, "Asl belgisi") talab qilinadimi? Sotuvda kodni skanerlab chekka yozish kerakmi?
61. **Litsenziya va nazorat:** veterinariya dorixonasi uchun litsenziya, retsept bo'yicha sotiladigan preparatlar jurnali yoki boshqa majburiy registrlar bormi?
62. **Audit:** kichik korxona uchun majburiy audit bormi? Qaysi aylanmadan boshlab?
63. **Soliq tekshiruvi:** tekshiruvda odatda nimalar so'raladi? Dastur qaysi hisobotlarni tayyor chiqarib bera olishi kerak?

## 9. Domladan iltimos: bir oylik namunaviy misol

Eng foydali javob — domla shu oddiy oy uchun to'g'ri provodkalarni, oy oxiri qoldiqlarini va soliqni hisoblab bersin. Biz xuddi shu operatsiyalarni dasturga kiritib, natijani solishtiramiz. Rejim: aylanmadan olinadigan soliq, hamma summa so'mda.

| № | Operatsiya | Summa, so'm |
| --- | --- | --- |
| 1 | Egasi kassaga pul kiritdi | 5 000 000 |
| 2 | Yetkazib beruvchidan tovar nasiyaga olindi | 8 000 000 |
| 3 | Naqd sotuv (tannarxi 2 000 000) | 3 000 000 |
| 4 | Karta orqali sotuv (tannarxi 1 300 000) | 2 000 000 |
| 5 | Mijozga nasiyaga sotuv (tannarxi 700 000) | 1 000 000 |
| 6 | Xaridor naqd olgan tovarini qaytardi (tannarxi 130 000) | 200 000 |
| 7 | Yetkazib beruvchiga naqd to'landi | 4 000 000 |
| 8 | Ijara to'landi (naqd) | 1 000 000 |
| 9 | Muddati o'tgan tovar hisobdan chiqarildi (tannarxda) | 100 000 |
| 10 | Sotuvchiga ish haqi hisoblandi va qo'liga naqd berildi | 2 000 000 |
| 11 | Smena yopilganda kassa kamomadi chiqdi | 50 000 |
| 12 | Oy yakunida soliq hisoblandi | ? |

Domladan so'raladi:

- har bir operatsiyaning provodkasi (Dt / Kt, summa);
- oy oxiridagi har bir schyot qoldig'i;
- 1-shakl (balans) va 2-shakl (moliyaviy natijalar);
- aylanma soliq, JShDS va ijtimoiy soliq summalari;
- iloji bo'lsa, xuddi shu misol QQS rejimida (barcha narxlar QQS bilan).

### Javoblarni yozib olish

| Bo'lim | Savollar | Kim javob berdi | Sana | Asosiy xulosa |
| --- | --- | --- | --- | --- |
| 1. Korxona shakli va soliq rejimi | 1–7 |  |  |  |
| 2. Hisob siyosati va schyotlar | 8–13 |  |  |  |
| 3. Tovar hisobi | 14–21 |  |  |  |
| 4. Sotuv va kassa | 22–29 |  |  |  |
| 5. QQS | 30–36 |  |  |  |
| 6. Foyda solig'i va ish haqi | 37–45 |  |  |  |
| 7. Hisobotlar va hujjatlar | 46–53 |  |  |  |
| 8. Qo'shimcha | 54–63 |  |  |  |
| 9. Namunaviy misol | — |  |  |  |
