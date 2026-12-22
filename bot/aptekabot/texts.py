"""Xabar matnlari (HTML). Hisobotlarning o'zi backend'da tuziladi — bu yerda menyu va ogohlantirishlar."""

from datetime import date, datetime
from html import escape as _escape

from aptekabot.periods import MONTHS

LIMIT = 3900  # Telegram: 4096 belgi


def escape(s) -> str:
    return _escape(str(s), quote=False)


def cut(text: str) -> str:
    return text if len(text) <= LIMIT else text[:LIMIT].rsplit("\n", 1)[0] + "\n…"


def money(v: int | float | None) -> str:
    return f"{int(v or 0):,}".replace(",", " ") + " so'm"


def human_date(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day}-{MONTHS[d.month - 1]}"


PACK = (
    "<b>📥 Buxgalteriya to'plami</b>\n\n"
    "Buxgaltersiz tayyor hisobotlar: balans (1-shakl), moliyaviy natijalar (2-shakl), aylanma-saldo, "
    "hisob guruhlari (tovar, xodimlar, yetkazib beruvchilar, soliqlar, yo'qotishlar), kamomadlar va asosiy vositalar.\n\n"
    "Davrni tanlang — PDF va Excel fayl birdaniga keladi."
)

MENU = (
    "<b>📊 Hisobotlar</b>\n\n"
    "📈 Tahlil, zaxira, pul rejasi va xaridlar yuqoridagi to‘rtta tugmada. Yo‘riqnoma uchun /help.\n"
    "⚡ Tezkor: hozirgi holat, ogohlantirishlar, hisob tekshiruvi.\n"
    "📋 Bo'limni tanlang — keyin davrni. Har bir hisobot matn, PDF va Excel ko'rinishida chiqadi.\n"
    "🔍 Tovar qoldig'i va narxini bilish uchun shunchaki nomini yozing."
)

HELP = (
    "<b>Ubox POS yordamchisi</b>\n\n"
    "📈 Tahlilda 7, 30 yoki 90 kunni oldingi shu uzunlikdagi davr bilan solishtiring.\n"
    "📦 Aqlli ombordan talab va muddat xavfiga o‘ting. Xaridlarda kelishi kutilayotgan buyurtmalarni tekshiring.\n"
    "💵 Moliya rejasida sanasi belgilangan to‘lov va tushumlar ko‘rsatiladi.\n"
    "🔎 Tovar nomini yoki kodini yozing. Fayl olish uchun hisobot bo‘limini, davrni va PDF yoki Excel tugmasini tanlang.\n"
    "📅 Sana kiritishni bekor qilish uchun /menu. Telegram ID uchun /id.\n\n"
    "Bot ma’lumotni ko‘rsatadi. Xaridni qabul qilish va to‘lovni kiritish panelda bajariladi."
)

NO_ACCESS = (
    "Kechirasiz, bu bot faqat apteka egasi va mas'ul xodimlar uchun.\n"
    "Sizning Telegram ID: <code>{id}</code>\n"
    "Shu raqamni apteka egasiga bering — «Xodimlar» bo'limiga kiritadi."
)
NO_SERVER = (
    "⚠️ Hozir server bilan aloqa yo'q. Aptekadagi kompyuter va internet yoqilganini tekshirib, qayta urinib ko'ring."
)


def welcome(name: str) -> str:
    return (
        f"Assalomu alaykum, {escape(name)}!\n\n"
        "Men aptekangizning hisobot yordamchisiman. Hisobotlar jadvalini paneldagi sozlamalarda boshqarasiz. "
        "Tovar nomini yozsangiz, qoldig‘i, narxi va muddatini ko‘rsataman."
    )


def choose_period(section: str) -> str:
    return f"<b>{escape(section)}</b>\n\nQaysi davr uchun?"


def choose_group(section: str, group: str) -> str:
    return f"<b>{escape(section)}</b>\n{group}\n\nDavrni tanlang:"


def choose_dates(section: str, start: date | None) -> str:
    head = f"<b>{escape(section)}</b>\n🗓 Maxsus davr\n\n"
    if start:
        return (
            head
            + f"Boshlanishi: <b>{start:%d.%m.%Y}</b>\nEndi <b>tugash</b> sanasini tanlang (bir kun uchun — o'sha kunni yana bosing)."
        )
    return head + (
        "<b>Boshlanish</b> sanasini tanlang yoki davrni yozib yuboring:\n<code>01.11.2026 - 15.11.2026</code>"
    )


def bad_dates(reason: str) -> str:
    return (
        f"⚠️ {escape(reason)}.\n\nMasalan: <code>01.11.2026 - 15.11.2026</code> yoki bitta kun: <code>05.11.2026</code>"
    )


def same_period(d1: date, d2: date) -> str:
    span = f"{d1:%d.%m.%Y}" if d1 == d2 else f"{d1:%d.%m.%Y} — {d2:%d.%m.%Y}"
    return f"<b>📅 {span}</b>\n\nShu davr uchun bo'limni tanlang:"


def stamped(text: str, now: datetime) -> str:
    """Hisobot qachon olinganini ko'rsatadi (4096 belgidan oshmasa)."""
    out = f"{text}\n\n🕐 <i>{now:%d.%m.%Y %H:%M} holatiga</i>"
    return out if len(out) <= 4090 else text


def brief(view: str, days: int, data: dict) -> str:
    """Oltita satrgacha. Nomlar HTML sifatida talqin qilinmaydi."""

    def label(text):
        s = " ".join(str(text).split())
        return escape(s if len(s) <= 58 else s[:57] + "…")

    if view == "trend":
        a, b = data["current"], data["previous"]
        result = a["grossProfit"] - a["expenses"]
        delta = result - b["grossProfit"] + b["expenses"]
        return "\n".join(
            [
                f"<b>📈 Ubox tahlili · {days} kun</b>",
                f"Sof savdo <b>{money(a['net'])}</b> · avval {money(b['net'])}",
                f"Cheklar {a['count']} ta · qaytarish {money(a['returns'])}",
                f"Yalpi foyda {money(a['grossProfit'])}",
                f"Xarajatlar {money(a['expenses'])}",
                f"Yalpi foydadan xarajatlar ayrilgach <b>{money(result)}</b>",
                f"Oldingi {days} kunga nisbatan {'+' if delta > 0 else ''}{money(delta)}",
                f"\nKechikkan nasiya {money(data['overdue'])}",
                f"Qondirilmagan talab {data['missed']} ta · taxminan {money(data['potential'])}",
            ]
        )
    if view == "need":
        lines = [
            f"<b>📦 Xarid kerak · {data['count']} ta tovar</b>",
            f"{days} kunlik tarix · 14 kun zaxira + 3 kun yetkazish. * Tarix 7 kundan qisqa.",
        ]
    elif view == "cash":
        lines = [
            f"<b>💵 Pul rejasi · {days} kun</b>",
            f"Naqd va bank {money(data['opening'])} · yo‘lda {money(data['transit'])}",
            f"Davr oxirida <b>{money(data['closing'])}</b>",
            f"Oylik budjet {money(data['budget'])} · sarf {money(data['spent'])}",
            "Faqat sanasi belgilangan rejalar. Kechikkan rejalar va yo‘ldagi pul prognozga kirmaydi.",
        ]
        if data["firstShort"]:
            lines.append("⚠️ Mablag‘ yetishmasligi mumkin · " + human_date(data["firstShort"]))
    elif view == "orders":
        lines = [
            f"<b>🛍 Ochiq buyurtmalar · {data['count']} ta</b>",
            f"Buyurtma summasi {money(data['total'])} · muddatdan o‘tgan {data['late']} ta",
            "Qoralama hali omborga o‘tkazilmagan. Haqiqiy summani kirimda tekshiring.",
        ]
    elif view == "demand":
        lines = [
            f"<b>📝 Qondirilmagan talab · {days} kun</b>",
            f"{data['requests']} so‘rov · taxminiy imkoniyat {money(data['potential'])}",
        ]
    else:
        lines = [
            f"<b>⏳ Muddat xavfi · {data['count']} partiya</b>",
            f"{days} kunlik tarix bo‘yicha sotilmay qolishi mumkin. Tannarx {money(data['total'])}.",
            f"Tarixi yetmagan tovarlar {data['unassessed']} ta. Ular baholanmadi.",
        ]
    for r in data["items"]:
        name = label(r["name"])
        if view == "need":
            text = f"{name} · <b>{r['need']} {label(r['unit'])}</b>{' *' if r['available'] < 7 else ''}\n   Qoldiq {r['have']} · kutilmoqda {r['incoming']}"
        elif view == "cash":
            text = f"{human_date(r['day'])} · {name} · {'+' if r['amount'] > 0 else ''}{money(r['amount'])}"
            if r["late"]:
                text += " · kechikkan"
        elif view == "orders":
            state = "qoralama " + label(r["draft"]) if r["draft"] else "kutilmoqda"
            text = f"№{r['id']} · {name} · {money(r['amount'])}\n   {human_date(r['day'])} · {state}"
            if r["late"]:
                text += " · kechikkan"
        elif view == "demand":
            text = f"{name} · {r['count']} so‘rov · miqdor {r['qty']} · {money(r['amount'])}"
        else:
            text = f"{name} · {label(r['batch'])} · {human_date(r['expiry'])}\n   {r['qty']} {label(r['unit'])} · {money(r['value'])}"
        lines.append("• " + text)
    if not data["items"]:
        lines.append("Hozircha ro‘yxat bo‘sh.")
    return cut("\n".join(lines))


def integrity_text(check: dict | None) -> str:
    if not check or not isinstance(check.get("ok"), bool):
        return "⚠️ Hisobni tekshirish natijasi olinmadi. Qayta urinib ko‘ring."
    if check.get("ok"):
        return "✅ Hisob-kitob to'g'ri: kassa, bank, ombor va qarzlar buxgalteriya bilan tiyinigacha mos."
    bad = [i for i in check.get("items", []) if not i["ok"]]
    lines = ["⚠️ <b>Hisobda farq bor:</b>"]
    for i in bad:
        diff = f"{i['diff']} ta" if i.get("count") else money(i["diff"])
        lines.append(f"• {escape(i['label'])}: farq {diff}")
    lines.append("Panelda Buxgalteriya → Tekshiruv bo'limini oching.")
    return "\n".join(lines)


def morning_text(yesterday: dict, alerts: dict, check: dict | None) -> str:
    d = yesterday["day"]
    lines = [
        "<b>☀️ Xayrli tong!</b>",
        "",
        f"Kecha ({human_date(yesterday['date'])}): <b>{money(d['net'])}</b>, {d['count']} chek, foyda {money(d['grossProfit'])}",
    ]
    exp = [b for b in alerts.get("expiring") or [] if b["daysLeft"] <= 30]
    if exp:
        lines += ["", f"<b>⏳ Muddati 30 kundan kam: {len(exp)} partiya</b>"]
        for b in exp[:8]:
            when = "o'tgan" if b["daysLeft"] < 0 else f"{b['daysLeft']} kun"
            lines.append(f"• {escape(b['product'])} — {b['qty']} {escape(b['baseUnit'])}, {when}")
    low = alerts.get("lowStock") or []
    if low:
        lines += ["", f"<b>📉 Kam qolgan: {len(low)} ta</b>"]
        lines += [f"• {escape(i['product'])} — {i['have']} {escape(i['baseUnit'])}" for i in low[:8]]
    over = alerts.get("overdueDebts") or []
    if over:
        lines += ["", f"<b>💳 Muddati o'tgan nasiya: {len(over)} ta</b>"]
        lines += [f"• {escape(c['name'])} — {money(c['debt'])}, {c['days']} kun" for c in over[:5]]
    fiscal = (alerts.get("fiscalPending") or 0) + (alerts.get("fiscalReturnsPending") or 0)
    if fiscal:
        lines += ["", f"🧾 ERA'da urilmagan cheklar: {fiscal} ta"]
    if not check or check.get("ok") is not True:
        lines += ["", integrity_text(check)]
    if len(lines) == 3:
        lines += ["", "Hammasi joyida: muddati yaqin, kam qolgan dori va eski qarz yo'q."]
    return cut("\n".join(lines))


def low_text(alerts: dict) -> str:
    items = alerts.get("lowStock") or []
    if not items:
        return "📉 Hamma dori yetarli."
    lines = ["<b>📉 Tugayotgan dorilar</b>", f"Jami {len(items)} ta. Dastlabki 30 tagacha ko‘rsatiladi."]
    lines += [f"• {escape(i['product'])} — {i['have']} {escape(i['baseUnit'])} (min {i['min']})" for i in items[:30]]
    return cut("\n".join(lines))


# ---------------------------------------------------------------- tezkor bo'limlar


SEARCH = (
    "<b>🔍 Tovar qidirish</b>\n\n"
    "Tovar nomini, ta'sir qiluvchi moddasini, kodini yoki shtrix-kodini yozib yuboring.\n"
    "Masalan: <code>ivermek</code>\n\n"
    "<i>Istalgan vaqtda shunchaki nom yozsangiz ham qidiraman.</i>"
)


def _qty(n: int, unit: str) -> str:
    return f"{int(n or 0):,}".replace(",", " ") + f" {escape(unit)}"


def now_text(s: dict) -> str:
    """Hozirgi holat: bugungi savdo, oy boshidan, pul qoldiqlari, ochiq smena."""
    d, m, b = s["day"], s["month"], s.get("balances") or {}
    lines = [
        f"<b>⚡ Hozirgi holat — {human_date(s['date'])}</b>",
        "",
        "<b>Bugun</b>",
        f"• Savdo: <b>{money(d['net'])}</b> · {d['count']} chek",
        f"• Foyda: {money(d['grossProfit'])}",
        f"• Naqd {money(d['cash'])} · karta {money(d['card'])} · o'tkazma {money(d['transfer'])}",
    ]
    if d.get("credit"):
        lines.append(f"• Nasiyaga: {money(d['credit'])}")
    if d.get("returnsCount"):
        lines.append(f"• Qaytarishlar: {d['returnsCount']} ta, {money(d['returns'])}")
    if d.get("expenses"):
        lines.append(f"• Xarajatlar: {money(d['expenses'])}")
    lines += [
        "",
        "<b>Oy boshidan</b>",
        f"• Savdo: <b>{money(m['net'])}</b> · {m['count']} chek · foyda {money(m['grossProfit'])}",
    ]
    lines += [
        "",
        "<b>Pul</b>",
        f"• Kassada: {money(b.get('cash'))}",
        f"• Bankda: {money(b.get('bank'))}",
    ]
    if b.get("transit"):
        lines.append(f"• Yo'lda (karta/Click): {money(b['transit'])}")
    shift = s.get("shift")
    lines.append("")
    if shift:
        r = shift.get("report") or {}
        lines.append(f"<b>🟢 Smena №{shift['number']} ochiq</b> — {escape(shift.get('cashier') or '—')}")
        lines.append(f"• Ochilgan: {str(shift.get('openedAt') or '')[11:16]} · chek: {r.get('salesCount', 0)} ta")
        lines.append(f"• Qutida bo'lishi kerak: {money(r.get('expectedCash'))}")
    else:
        lines.append("🔒 Hozir ochiq smena yo'q")
    top = s.get("top") or []
    if top:
        lines += ["", "<b>🔥 Bugun eng ko'p sotilgan</b>"]
        lines += [
            f"{i}. {escape(t['name'])} — {t['qty']} {escape(t['unit'])}, {money(t['revenue'])}"
            for i, t in enumerate(top, 1)
        ]
    return cut("\n".join(lines))


def alerts_text(alerts: dict) -> str:
    exp = alerts.get("expiring") or []
    expired = [b for b in exp if b["daysLeft"] < 0]
    low = alerts.get("lowStock") or []
    over = alerts.get("overdueDebts") or []
    fiscal = (alerts.get("fiscalPending") or 0) + (alerts.get("fiscalReturnsPending") or 0)
    lines = ["<b>🔔 Ogohlantirishlar</b>", ""]
    lines.append(f"{'🔴' if expired else '🟢'} Muddati o'tgan partiyalar: <b>{len(expired)}</b>")
    lines.append(f"{'🟡' if len(exp) > len(expired) else '🟢'} Muddati yaqin: <b>{len(exp) - len(expired)}</b>")
    lines.append(f"{'🟡' if low else '🟢'} Kam qolgan tovarlar: <b>{len(low)}</b>")
    lines.append(f"{'🔴' if over else '🟢'} Muddati o'tgan nasiya: <b>{len(over)}</b>")
    if fiscal:
        lines.append(f"🧾 ERA'da urilmagan cheklar: <b>{fiscal}</b>")
    lines += ["", "Batafsil ro'yxatni quyidagi tugmalardan oching."]
    return "\n".join(lines)


def expiring_text(alerts: dict) -> str:
    exp = alerts.get("expiring") or []
    if not exp:
        return "⏳ Muddati yaqin yoki o'tgan partiya yo'q."
    lines = [f"<b>⏳ Muddati yaqin va o'tgan: {len(exp)} partiya</b>", "Dastlabki 40 tagacha ko‘rsatiladi."]
    for b in exp[:40]:
        when = (
            f"❗ {-b['daysLeft']} kun oldin o'tgan"
            if b["daysLeft"] < 0
            else ("bugun tugaydi" if b["daysLeft"] == 0 else f"{b['daysLeft']} kun qoldi")
        )
        lines.append(
            f"• {escape(b['product'])} — {_qty(b['qty'], b['baseUnit'])}, {when} ({b['expiry'][8:10]}.{b['expiry'][5:7]}.{b['expiry'][:4]})"
        )
    return cut("\n".join(lines))


def debts_text(debts: dict) -> str:
    items = debts.get("items") or []
    if not items:
        return "💳 Mijozlarda nasiya qarzi yo'q."
    lines = [f"<b>💳 Mijozlar qarzi: {money(debts.get('total'))}</b>", "Eng katta 20 ta qarzgacha ko‘rsatiladi."]
    for c in items:
        days = f", {c['days']} kun" if c.get("days") is not None else ""
        phone = f" · {escape(c['phone'])}" if c.get("phone") else ""
        lines.append(f"• {escape(c['name'])} — <b>{money(c['debt'])}</b>{days}{phone}")
    return cut("\n".join(lines))


def stock_text(q: str, items: list[dict]) -> str:
    if not items:
        return f"🔍 «{escape(q)}» bo'yicha tovar topilmadi.\n\nBoshqacha yozib ko'ring yoki bo'limni tanlang:"
    lines = [f"<b>🔍 «{escape(q)}»: {len(items)} ta tovar</b>", ""]
    for p in items:
        units = p.get("units") or []
        unit = next((u for u in units if u.get("isDefault")), units[0] if units else None)
        have = p.get("sellable", 0)
        mark = "🔴" if not have else ("🟡" if p.get("minStock") and have < p["minStock"] else "🟢")
        head = f"{mark} <b>{escape(p['name'])}</b>" + (" · Rx" if p.get("prescription") else "")
        lines.append(head)
        info = [f"qoldiq {_qty(have, p['baseUnit'])}" if have else "tugagan"]
        if unit:
            info.append(f"{money(unit['price'])} / {escape(unit['name'])}")
        if p.get("nearestExpiry"):
            e = p["nearestExpiry"]
            info.append(f"muddat {e[8:10]}.{e[5:7]}.{e[:4]}")
        if p.get("expired"):
            info.append(f"❗ muddati o'tgan {_qty(p['expired'], p['baseUnit'])}")
        lines.append("   " + " · ".join(info))
    return cut("\n".join(lines))
