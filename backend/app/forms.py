"""Rasmiy moliyaviy hisobot shakllari (O'zR Moliya vazirligining 27.12.2002 yildagi 140-son buyrug'i shakllari asosida).

1-shakl — Buxgalteriya balansi (satr kodlari 010–780, «yil boshiga / davr oxiriga»),
2-shakl — Moliyaviy natijalar to'g'risidagi hisobot (010–270, «o'tgan yilning shu davri / hisobot davri»),
4-shakl — Pul oqimlari to'g'risidagi hisobot (to'g'ridan-to'g'ri usul: kassa/bank provodkalarining qarshi hisobi bo'yicha),
5-shakl — Xususiy kapital to'g'risidagi hisobot.

Mikrofirma va kichik korxonalar faqat 1- va 2-shaklni topshiradi; 4- va 5-shakl ular uchun ixtiyoriy (ichki tahlil).
Satrlar tizimdagi hisoblar rejasidan (BHMS 21) yig'iladi; ishlatilmaydigan satrlar 0 bilan ko'rsatiladi.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from app.config import get_settings
from app.ledger import ACCOUNTS
from app.models import JournalEntry

# (kod, nomi, tur): row — oddiy satr, sub — «shu jumladan», total — jami, head — bo'lim sarlavhasi (summasiz)
Row = tuple[str, str, str]

FORM1_ROWS: list[Row] = [
    ("", "AKTIV", "head"),
    ("", "I. Uzoq muddatli aktivlar", "head"),
    ("010", "Asosiy vositalar: boshlang'ich (qayta tiklash) qiymati (0100, 0300)", "row"),
    ("011", "Eskirish summasi (0200)", "row"),
    ("012", "Qoldiq (balans) qiymati (010–011)", "total"),
    ("020", "Nomoddiy aktivlar: boshlang'ich qiymati (0400)", "row"),
    ("021", "Amortizatsiya summasi (0500)", "row"),
    ("022", "Qoldiq (balans) qiymati (020–021)", "total"),
    ("030", "Uzoq muddatli investitsiyalar (0600, 0800)", "row"),
    ("090", "O'rnatiladigan asbob-uskunalar (0700)", "row"),
    ("100", "Kapital qo'yilmalar (0800)", "row"),
    ("110", "Uzoq muddatli debitorlik qarzlari (0910–0940)", "row"),
    ("120", "Uzoq muddatli kechiktirilgan xarajatlar (0950–0990)", "row"),
    ("130", "I bo'lim bo'yicha jami (012+022+030+090+100+110+120)", "total"),
    ("", "II. Joriy aktivlar", "head"),
    ("140", "Tovar-moddiy zaxiralari (150+160+170+180)", "total"),
    ("150", "shu jumladan: ishlab chiqarish zaxiralari (1000, 1100, 1500, 1600)", "sub"),
    ("160", "tugallanmagan ishlab chiqarish (2000–2700)", "sub"),
    ("170", "tayyor mahsulot (2800)", "sub"),
    ("180", "tovarlar (2900, 2980 dan tashqari)", "sub"),
    ("190", "Kelgusi davr xarajatlari (3100)", "row"),
    ("200", "Muddati kechiktirilgan xarajatlar (3200)", "row"),
    ("210", "Debitorlar, jami (220+240+250+260+270+280+290+300+310)", "total"),
    ("220", "shu jumladan: xaridor va buyurtmachilarning qarzi (4000, 4900 ayirib)", "sub"),
    ("240", "sho'ba va qaram xo'jalik jamiyatlarining qarzi (4120)", "sub"),
    ("250", "xodimlarga berilgan bo'naklar (4200)", "sub"),
    ("260", "mol yetkazib beruvchilar va pudratchilarga bo'naklar (4300)", "sub"),
    ("270", "budjetga soliq va yig'imlar bo'yicha bo'naklar (4400)", "sub"),
    ("280", "maqsadli davlat jamg'armalari va sug'urta bo'yicha bo'naklar (4500)", "sub"),
    ("290", "ta'sischilarning ustav kapitaliga ulushlar bo'yicha qarzi (4600)", "sub"),
    ("300", "xodimlarning boshqa operatsiyalar bo'yicha qarzi (4700)", "sub"),
    ("310", "boshqa debitorlik qarzlari (4800)", "sub"),
    ("320", "Pul mablag'lari, jami (330+340+350+360)", "total"),
    ("330", "shu jumladan: kassadagi pul mablag'lari (5000)", "sub"),
    ("340", "hisob-kitob schyotidagi pul mablag'lari (5100)", "sub"),
    ("350", "xorijiy valyutadagi pul mablag'lari (5200)", "sub"),
    ("360", "boshqa pul mablag'lari va ekvivalentlari (5500, 5600, 5700)", "sub"),
    ("370", "Qisqa muddatli investitsiyalar (5800)", "row"),
    ("380", "Boshqa joriy aktivlar (5900)", "row"),
    ("390", "II bo'lim bo'yicha jami (140+190+200+210+320+370+380)", "total"),
    ("400", "Balans aktivi bo'yicha jami (130+390)", "total"),
    ("", "PASSIV", "head"),
    ("", "I. O'z mablag'lari manbalari", "head"),
    ("410", "Ustav kapitali (8300)", "row"),
    ("420", "Qo'shilgan kapital (8400)", "row"),
    ("430", "Rezerv kapitali (8500)", "row"),
    ("440", "Sotib olingan xususiy aksiyalar (8600)", "row"),
    ("450", "Taqsimlanmagan foyda (qoplanmagan zarar) (8700)", "row"),
    ("460", "Maqsadli tushumlar (8800)", "row"),
    ("470", "Kelgusi davr xarajatlari va to'lovlari uchun zaxiralar (8900)", "row"),
    ("480", "I bo'lim bo'yicha jami (410+420+430–440+450+460+470)", "total"),
    ("", "II. Majburiyatlar", "head"),
    ("490", "Majburiyatlar, jami (500+600)", "total"),
    ("500", "Uzoq muddatli majburiyatlar, jami (7000)", "row"),
    ("600", "Joriy majburiyatlar, jami (610+…+760)", "total"),
    ("610", "shu jumladan: mol yetkazib beruvchilar va pudratchilarga qarz (6000)", "sub"),
    ("670", "olingan bo'naklar (6300)", "sub"),
    ("680", "budjetga to'lovlar bo'yicha qarz (6400)", "sub"),
    ("690", "sug'urtalar bo'yicha qarz (6510)", "sub"),
    ("700", "maqsadli davlat jamg'armalariga to'lovlar bo'yicha qarz (6520)", "sub"),
    ("710", "ta'sischilarga bo'lgan qarzlar (6600)", "sub"),
    ("720", "mehnatga haq to'lash bo'yicha qarz (6700)", "sub"),
    ("730", "qisqa muddatli bank kreditlari (6810)", "sub"),
    ("740", "qisqa muddatli qarzlar (6820, 6830, 6840)", "sub"),
    ("760", "boshqa kreditorlik qarzlari (6900)", "sub"),
    ("770", "II bo'lim bo'yicha jami (490)", "total"),
    ("780", "Balans passivi bo'yicha jami (480+770)", "total"),
]

FORM2_ROWS: list[Row] = [
    ("010", "Mahsulot (tovar, ish va xizmat) sotishdan sof tushum", "row"),
    ("020", "Sotilgan mahsulot (tovar, ish va xizmat)ning tannarxi", "row"),
    ("030", "Mahsulot (tovar, ish va xizmat) sotishning yalpi foydasi (zarari) (010–020)", "total"),
    ("040", "Davr xarajatlari, jami (050+060+070+080)", "total"),
    ("050", "shu jumladan: sotish xarajatlari", "sub"),
    ("060", "ma'muriy xarajatlar", "sub"),
    ("070", "boshqa operatsion xarajatlar", "sub"),
    ("080", "kelgusida soliqqa tortiladigan bazadan chiqariladigan hisobot davri xarajatlari", "sub"),
    ("090", "Asosiy faoliyatning boshqa daromadlari", "row"),
    ("100", "Asosiy faoliyatning foydasi (zarari) (030–040+090)", "total"),
    ("110", "Moliyaviy faoliyatning daromadlari, jami (120+…+160)", "total"),
    ("120", "shu jumladan: dividend shaklidagi daromadlar", "sub"),
    ("130", "foizlar shaklidagi daromadlar", "sub"),
    ("140", "uzoq muddatli ijaradan (lizing) daromadlar", "sub"),
    ("150", "valyuta kursi farqidan daromadlar", "sub"),
    ("160", "moliyaviy faoliyatning boshqa daromadlari", "sub"),
    ("170", "Moliyaviy faoliyat bo'yicha xarajatlar (180+190+200+210)", "total"),
    ("180", "shu jumladan: foizlar shaklidagi xarajatlar", "sub"),
    ("190", "uzoq muddatli ijara (lizing) bo'yicha foizlar shaklidagi xarajatlar", "sub"),
    ("200", "valyuta kursi farqidan zararlar", "sub"),
    ("210", "moliyaviy faoliyat bo'yicha boshqa xarajatlar", "sub"),
    ("220", "Umumxo'jalik faoliyatining foydasi (zarari) (100+110–170)", "total"),
    ("230", "Favqulodda foyda va zararlar", "row"),
    ("240", "Daromad (foyda) solig'ini to'lagunga qadar foyda (zarar) (220±230)", "total"),
    ("250", "Daromad (foyda) solig'i", "row"),
    ("260", "Foydadan boshqa soliqlar va yig'imlar (aylanmadan olinadigan soliq)", "row"),
    ("270", "Hisobot davrining sof foydasi (zarari) (240–250–260)", "total"),
]

CASH = ("5010", "5110", "5710")

# 4-shakl: pul oqimi qaysi moddaga — kassa/bank provodkasining qarshi hisobi bo'yicha
FLOW_ITEMS = {
    "customers": ("Xaridorlardan (sotuv, nasiya to'lovi; qaytarilgani ayirib)", "op"),
    "suppliers": ("Mol yetkazib beruvchilarga to'lovlar", "op"),
    "staff": ("Xodimlarga ish haqi va bo'naklar", "op"),
    "taxes": ("Budjetga soliqlar va davlat fondlariga to'lovlar", "op"),
    "other_op": ("Boshqa operatsion tushum va to'lovlar (ijara, kommunal, materiallar, kamomad/ortiqcha)", "op"),
    "assets": ("Asosiy vositalarni sotib olish va sotish", "inv"),
    "owners_in": ("Ta'sischilarning ulushlari (qo'shilgan mablag')", "fin"),
    "owners_out": ("Dividendlar va egasi olgan pul", "fin"),
}
SECTIONS = {
    "op": "Operatsion faoliyat",
    "inv": "Investitsiya faoliyati",
    "fin": "Moliyaviy faoliyat",
}


def _flow_item(account: str) -> str:
    if account in ("9020", "9040", "4010", "6300"):
        return "customers"
    if account in ("6010", "4310", "2920", "2810"):
        return "suppliers"
    if account in ("6710", "4210") and get_settings().payroll_enabled:
        return "staff"
    if account.startswith("64") or account in ("6520", "6521", "4410"):
        return "taxes"
    if account.startswith("01") or account in ("0200", "9210", "9310"):
        return "assets"
    if account == "8330":
        return "owners_in"
    if account in ("8710", "6610"):
        return "owners_out"
    return "other_op"


def _end(on: date) -> datetime:
    return datetime.combine(on, time.max)


def _start(on: date) -> datetime:
    return datetime.combine(on, time.min)


async def form1(session, on: date) -> dict[str, int]:
    """1-shakl satrlari: `on` kuni oxiridagi qoldiqlar. Aktiv = passiv (har doim tenglashadi)."""
    from app.routers.accounting import turnovers

    t = await turnovers(session, None, _end(on))

    def bal(code: str) -> int:
        d, c = t.get(code, (0, 0))
        return d - c

    v: dict[str, int] = defaultdict(int)
    used: set[str] = set()

    def take(row: str, codes, sign: int = 1) -> None:
        for c in codes:
            v[row] += sign * bal(c)
            used.add(c)

    take("010", [c for c in ACCOUNTS if c.startswith("01")])
    take("011", ["0200"], -1)
    take("150", ["1010", "1080"])
    take("170", ["2810"])
    take("180", ["2920"])
    take("220", ["4010", "4910"])
    take("250", ["4210"])
    take("260", ["4310"])
    take("270", ["4410"])
    take("300", ["4710"])
    take("310", ["4810", "4860"])
    take("330", ["5010"])
    take("340", ["5110"])
    take("360", ["5710"])
    take("380", ["5910"])
    take("380", [c for c, (_, k) in ACCOUNTS.items() if k in ("A", "C") and c not in used])
    take("610", ["6010"], -1)
    take("680", [c for c in ACCOUNTS if c.startswith("64")], -1)
    take("700", ["6520", "6521"], -1)
    take("710", ["6610"], -1)
    take("720", ["6710"], -1)
    take("760", [c for c, (_, k) in ACCOUNTS.items() if k == "L" and c not in used], -1)
    take("410", ["8330"], -1)
    # Taqsimlanmagan foyda: 8710 qoldig'i + yopilmagan daromad/xarajat hisoblari (hisobot davrining natijasi)
    take("450", ["8710", *[c for c, (_, k) in ACCOUNTS.items() if k in ("R", "X")]], -1)

    v["012"] = v["010"] - v["011"]
    v["022"] = v["020"] - v["021"]
    v["130"] = v["012"] + v["022"] + sum(v[k] for k in ("030", "090", "100", "110", "120"))
    v["140"] = sum(v[k] for k in ("150", "160", "170", "180"))
    v["210"] = sum(v[k] for k in ("220", "240", "250", "260", "270", "280", "290", "300", "310"))
    v["320"] = sum(v[k] for k in ("330", "340", "350", "360"))
    v["390"] = sum(v[k] for k in ("140", "190", "200", "210", "320", "370", "380"))
    v["400"] = v["130"] + v["390"]
    v["480"] = v["410"] + v["420"] + v["430"] - v["440"] + v["450"] + v["460"] + v["470"]
    v["600"] = sum(v[k] for k in ("610", "670", "680", "690", "700", "710", "720", "730", "740", "760"))
    v["490"] = v["500"] + v["600"]
    v["770"] = v["490"]
    v["780"] = v["480"] + v["770"]
    return dict(v)


async def form2(session, d1: date, d2: date) -> dict[str, int]:
    """2-shakl satrlari [d1, d2] davr uchun."""
    from app.routers.accounting import pnl

    p = await pnl(session, _start(d1), _start(d2 + timedelta(days=1)))
    v: dict[str, int] = defaultdict(int)
    v["010"] = p["netRevenue"]
    v["020"] = p["cogs"]
    v["030"] = v["010"] - v["020"]
    v["050"], v["060"], v["070"] = p["sellingExpenses"], p["adminExpenses"], p["otherExpenses"]
    v["040"] = v["050"] + v["060"] + v["070"] + v["080"]
    v["090"] = p["otherIncome"]
    v["100"] = v["030"] - v["040"] + v["090"]
    v["110"] = sum(v[k] for k in ("120", "130", "140", "150", "160"))
    v["170"] = sum(v[k] for k in ("180", "190", "200", "210"))
    v["220"] = v["100"] + v["110"] - v["170"]
    v["240"] = v["220"] + v["230"]
    v["250"], v["260"] = p["profitTax"], p["otherTaxes"]
    v["270"] = v["240"] - v["250"] - v["260"]
    return dict(v)


async def form4(session, d1: date, d2: date) -> dict:
    """Pul oqimlari (to'g'ridan-to'g'ri usul). Kassa, bank va yo'ldagi pul o'rtasidagi ko'chirishlar oqim emas."""
    from app.routers.accounting import turnovers

    entries = await session.scalars(
        select(JournalEntry).where(JournalEntry.date >= _start(d1), JournalEntry.date < _start(d2 + timedelta(days=1)))
    )
    inflow: dict[str, int] = defaultdict(int)
    outflow: dict[str, int] = defaultdict(int)
    for e in entries:
        net = sum(x.debit - x.credit for x in e.lines if x.account in CASH)
        if not net:
            continue
        if e.ref_type in ("sale", "return"):
            item = "customers"
        else:
            # Qarshi tomondagi eng katta summa (pul kirsa — kredit, chiqsa — debet)
            other = [x for x in e.lines if x.account not in CASH and (x.credit if net > 0 else x.debit)]
            top = max(other, key=lambda x: x.credit if net > 0 else x.debit, default=None)
            item = _flow_item(top.account) if top else "other_op"
        if net > 0:
            inflow[item] += net
        else:
            outflow[item] += -net
    before = await turnovers(session, None, _start(d1))
    after = await turnovers(session, None, _start(d2 + timedelta(days=1)))
    opening = sum(before.get(c, (0, 0))[0] - before.get(c, (0, 0))[1] for c in CASH)
    closing = sum(after.get(c, (0, 0))[0] - after.get(c, (0, 0))[1] for c in CASH)
    sections = []
    for key, title in SECTIONS.items():
        items = [
            {"key": k, "name": name, "in": inflow[k], "out": outflow[k], "net": inflow[k] - outflow[k]}
            for k, (name, sec) in FLOW_ITEMS.items()
            if sec == key and (k != "staff" or get_settings().payroll_enabled)
        ]
        sections.append(
            {
                "key": key,
                "title": title,
                "items": items,
                "in": sum(i["in"] for i in items),
                "out": sum(i["out"] for i in items),
                "net": sum(i["net"] for i in items),
            }
        )
    change = sum(s["net"] for s in sections)
    return {
        "sections": sections,
        "opening": opening,
        "change": change,
        "closing": closing,
        "ok": opening + change == closing,
    }


async def form5(session, year: int) -> dict:
    """Xususiy kapital o'zgarishi: ustav (qo'shilgan) kapitali va taqsimlanmagan foyda."""
    from app.routers.accounting import turnovers

    start = await form1(session, date(year - 1, 12, 31))
    end = await form1(session, date(year, 12, 31))
    t = await turnovers(session, datetime(year, 1, 1), datetime(year + 1, 1, 1))
    profit = (await form2(session, date(year, 1, 1), date(year, 12, 31)))["270"]
    d8330, c8330 = t.get("8330", (0, 0))
    d8710, _ = t.get("8710", (0, 0))
    contributed = c8330 - d8330
    withdrawn = d8710  # dividend e'lon qilingan / egasi olgan pul
    other = end["450"] - start["450"] - profit + withdrawn
    cap = [start["410"], contributed, 0, 0, 0, end["410"]]
    ret = [start["450"], 0, profit, -withdrawn, other, end["450"]]
    rows = [
        ("Yil boshidagi qoldiq", 0),
        ("Ta'sischilarning qo'shgan mablag'i", 1),
        ("Hisobot davrining sof foydasi (zarari)", 2),
        ("Dividendlar va egasi olgan pul", 3),
        ("Boshqa o'zgarishlar (boshlang'ich qoldiqlar, tuzatishlar)", 4),
        ("Yil oxiridagi qoldiq", 5),
    ]
    return {
        "rows": [
            {"name": name, "capital": cap[i], "retained": ret[i], "total": cap[i] + ret[i], "total_row": i in (0, 5)}
            for name, i in rows
        ],
        "ok": start["480"] + contributed + profit - withdrawn + other == end["480"],
    }


def form_rows(rows: list[Row], *cols: dict[str, int]) -> list[list]:
    """Shakl jadvali: [kod, nomi, ustun1, ustun2…] (sarlavha satrlarida summa yo'q)."""
    out = []
    for code, name, kind in rows:
        if kind == "head":
            out.append(["", name.upper() if name.isupper() else name, *[None] * len(cols)])
        else:
            out.append([code, ("    " if kind == "sub" else "") + name, *[c.get(code, 0) for c in cols]])
    return out


TITLES = {
    1: "1-shakl. Buxgalteriya balansi",
    2: "2-shakl. Moliyaviy natijalar to'g'risidagi hisobot",
    4: "4-shakl. Pul oqimlari to'g'risidagi hisobot",
    5: "5-shakl. Xususiy kapital to'g'risidagi hisobot",
}


async def build(session, form: int, year: int, on: date | None = None) -> dict:
    """Shakl jadvali UI, Excel va yillik hisobot uchun bitta tuzilmada: ustunlar + satrlar (kod, nomi, tur, qiymatlar)."""
    from app.db import today

    d2 = min(on or today(), date(year, 12, 31))
    d1 = date(year, 1, 1)
    notes: list[str] = []
    if form == 1:
        a, b = await form1(session, date(year - 1, 12, 31)), await form1(session, d2)
        columns = ["Yil boshiga", f"{d2:%d.%m.%Y} holatiga"]
        rows = [{"code": c, "name": n, "kind": k, "values": None if k == "head" else [a.get(c, 0), b.get(c, 0)]}
                for c, n, k in FORM1_ROWS
                if c not in {"250", "300", "720"} or get_settings().payroll_enabled or a.get(c) or b.get(c)]  # fmt: skip
        ok = b["400"] == b["780"] and a["400"] == a["780"]
        if not ok:
            notes.append("Aktiv va passiv tenglashmadi — Buxgalteriya → Tekshiruv bo'limini oching.")
    elif form == 2:
        prev_end = d2.replace(year=year - 1) if not (d2.month == 2 and d2.day == 29) else date(year - 1, 2, 28)
        a, b = await form2(session, date(year - 1, 1, 1), prev_end), await form2(session, d1, d2)
        columns = ["O'tgan yilning shu davrida", "Hisobot davrida"]
        rows = [{"code": c, "name": n, "kind": k, "values": [a.get(c, 0), b.get(c, 0)]} for c, n, k in FORM2_ROWS]
        ok = True
    elif form == 4:
        f = await form4(session, d1, d2)
        columns = ["Tushum", "To'lov", "Sof oqim"]
        rows = [
            {
                "code": "",
                "name": "Yil boshidagi pul mablag'lari qoldig'i",
                "kind": "total",
                "values": [None, None, f["opening"]],
            }
        ]
        for s in f["sections"]:
            rows.append({"code": "", "name": s["title"], "kind": "head", "values": None})
            rows += [
                {"code": "", "name": i["name"], "kind": "sub", "values": [i["in"], i["out"], i["net"]]}
                for i in s["items"]
            ]
            rows.append(
                {
                    "code": "",
                    "name": f"{s['title']} bo'yicha sof pul oqimi",
                    "kind": "total",
                    "values": [s["in"], s["out"], s["net"]],
                }
            )
        rows += [
            {"code": "", "name": "Pul mablag'larining sof o'zgarishi", "kind": "total", "values": [None, None, f["change"]]},
            {"code": "", "name": "Davr oxiridagi pul mablag'lari qoldig'i", "kind": "total", "values": [None, None, f["closing"]]},
        ]  # fmt: skip
        ok = f["ok"]
        notes.append("To'g'ridan-to'g'ri usul: har bir kassa/bank provodkasi qarshi hisobi bo'yicha moddaga ajratiladi; "
                     "kassa, bank va «yo'ldagi pul» o'rtasidagi ko'chirishlar oqim hisoblanmaydi.")  # fmt: skip
    elif form == 5:
        f = await form5(session, year)
        columns = ["Ustav (qo'shilgan) kapitali", "Taqsimlanmagan foyda", "Jami"]
        rows = [{"code": "", "name": r["name"], "kind": "total" if r["total_row"] else "row",
                 "values": [r["capital"], r["retained"], r["total"]]} for r in f["rows"]]  # fmt: skip
        ok = f["ok"]
    else:
        raise ValueError("Shakl: 1, 2, 4 yoki 5")
    if form in (4, 5):
        notes.append("Mikrofirma va kichik korxonalar faqat 1- va 2-shaklni topshiradi; bu shakl ular uchun ixtiyoriy.")
    notes.append("Shakl Moliya vazirligining 27.12.2002 yildagi 140-son buyrug'i (keyingi o'zgarishlari bilan) tuzilmasida; "
                 "my.soliq.uz dagi elektron shaklga buxgalter ko'chiradi va rahbar bilan imzolaydi.")  # fmt: skip
    return {
        "form": form,
        "title": TITLES[form],
        "year": year,
        "from": d1.isoformat(),
        "to": d2.isoformat(),
        "columns": columns,
        "rows": rows,
        "ok": ok,
        "notes": notes,
    }
