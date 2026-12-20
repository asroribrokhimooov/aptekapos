# Ubox POS 2.4.1 · Savdo komissiyasi

**Sozlamalar → Karta va Click/Payme → Sotuvda komissiyani kim to‘laydi?**

Ega **Apteka** yoki **Mijoz** variantini tanlaydi. Karta va Click/Payme foizlari alohida kiritiladi. Tanlov ikkala usulga ham tegishli. 100 000 so‘mlik misolda summalarni tekshirib, **Saqlash** tugmasini bosing. Yangilanganda avvalgi **Apteka** rejimi saqlanadi.

## 25 000 so‘mlik tovar uchun karta stavkasi 1,5% bo‘lsa

| Kim to‘laydi | Terminalga kiritiladi | Bank ushlanmasi | Bankka tushishi kutiladi |
|---|---:|---:|---:|
| Apteka | 25 000 | 375 | 24 625 |
| Mijoz | 25 381 | 381 | 25 000 |

Bank komissiyasi terminalga kiritilgan yakuniy summadan hisoblanadi. Mijoz rejimida kassa tovar narxini (1 − stavka / 100) ga bo‘ladi va natijani butun so‘mga yaxlitlaydi. Shuning uchun bu misolda 25 381 so‘mdan 381 so‘m ushlanadi. Bank ko‘chirmasida boshqa summa bo‘lsa, avtomatik o‘tkazishni o‘chirib, haqiqiy tushumni **Pul → Bankka tushdi** orqali kiriting.

[Sozlama oynasi](ubox-2.4.1/payer-customer.png) · [Mijoz to‘laydi](ubox-2.4.1/pay-customer.png) · [Apteka to‘laydi](ubox-2.4.1/pay-pharmacy.png)

## Kassir uchun

- To‘lov maydonlarida chegirmadan keyingi tovar pulini usullar bo‘yicha bo‘ling. Faqat karta va Click/Payme qismiga komissiya hisoblanadi.
- Mijozga yakuniy summani ayting. Qurilmaga **Terminal summasi** yoki **O‘tkazma summasi** qiymatini kiriting. Komissiyani ikkinchi marta qo‘shmang.
- To‘lov paytida ega tanlovni yoki tegishli foizni o‘zgartirsa, yangi summani qayta tekshiring.
- Tanlov yangi savdolarga amal qiladi. Eski cheklar, naqd, nasiya va avvalgi qarzni to‘lash tartibi saqlanadi.

## Hisob va qaytarish

Mijoz to‘lagan komissiya chek jamiga kiradi. U chegirmadan keyingi tovar summalariga mutanosib taqsimlanadi. QQS, smena, hisobot va qaytarish ushbu jamdan hisoblanadi. Masalan, ikki dona tovar uchun 85 279 so‘m olingan bo‘lsa, bittadan qaytarilganda 42 640 va 42 639 so‘m qaytadi. Bankning haqiqiy ushlanmasi bankka o‘tkazishda bir marta xarajatga yoziladi.

Bank shartnomasi va fiskal qurilmangizda mijoz hisobidan komissiya olish tartibini yoqishdan oldin tekshiring. Sinovlar alohida bazada bajarildi. Haqiqiy terminal yoki fiskal printer ulangan holda tekshirilmagan.
