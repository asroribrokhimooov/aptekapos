"""Xabar matnlari (HTML)."""

from datetime import date
from html import escape

MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]

BTN_TODAY = "📊 Bugun"
BTN_WEEK = "📆 Hafta"
BTN_MONTH = "📅 Shu oy"
BTN_SHIFT = "🔒 Smena"
BTN_SHIFTS = "🗂 Smenalar"
BTN_CASH = "💰 Kassa"
BTN_TOP = "🔥 Top tovarlar"
BTN_DEMAND = "📈 Talab"
BTN_REORDER = "🛒 Buyurtma"
BTN_EXPIRY = "⏳ Muddat"
BTN_LOW = "📉 Kam qolgan"
BTN_DEBTS = "💳 Qarzlar"
BTN_EXCEL = "📎 Excel"
BTN_HELP = "❓ Yordam"
BTN_STOCK = "🔍 Qoldiq"

LIMIT = 3900  # Telegram: 4096 belgi


def cut(text: str) -> str:
    return text if len(text) <= LIMIT else text[:LIMIT].rsplit("\n", 1)[0] + "\n…"


def money(v: int | float | None) -> str:
    return f"{int(v or 0):,}".replace(",", " ") + " so'm"


def num(v: int | float | None) -> str:
    v = v or 0
    s = f"{v:,.1f}" if isinstance(v, float) and not float(v).is_integer() else f"{int(v):,}"
    return s.replace(",", " ")


def human_date(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day}-{MONTHS[d.month - 1]}"


def delta(cur: int, prev: int) -> str:
    if prev <= 0:
        return ""
    p = (cur - prev) / prev * 100
    arrow = "🔺" if p > 0.5 else "🔻" if p < -0.5 else "▫️"
    return f" {arrow}{'+' if p > 0 else ''}{p:.0f}%"


def welcome(name: str) -> str:
    return (
        f"Assalomu alaykum, {escape(name)}!\n\n"
        "Bu aptekangiz boti. Belgilangan vaqtda hisobotlarni o'zim yuboraman:\n"
        "• ertalab — kechagi natija, muddati yaqin va tugayotgan dorilar\n"
        "• kechqurun — kunlik hisobot va Excel fayl\n"
        "• har hafta va har oy boshida — umumiy natija\n"
        "• smena ochilganda va yopilganda — darhol\n\n"
        "Pastdagi tugmalardan foydalaning yoki dori nomini yozing — qoldig'ini aytaman."
    )


HELP = (
    "<b>Buyruqlar</b>\n\n"
    "/bugun — bugungi savdo\n/kecha — kechagi savdo\n/hafta — oxirgi 7 kun\n/oy — shu oy\n"
    "/smena — ochiq smena va unda sotilgan tovarlar\n/smenalar — oxirgi smenalar, har birining hisoboti\n"
    "/kassa — kassa va bankdagi pul, hisob tekshiruvi\n/top — eng ko'p sotilganlar (30 kun)\n"
    "/talab — talabi o'sayotgan va tushayotgan dorilar\n/buyurtma — tez orada tugaydiganlar\n"
    "/muddat — muddati yaqinlashganlar\n/kam — kam qolganlar\n/qarzlar — nasiya qarzlar\n"
    "/excel — hisobotni Excel fayl qilib olish\n/qoldiq nomi — dori qoldig'i\n/id — Telegram ID"
)

NO_ACCESS = "Kechirasiz, bu bot faqat apteka egasi va mas'ul xodimlar uchun.\nSizning Telegram ID: <code>{id}</code>"


def _payments(d: dict) -> list[str]:
    return [
        f"💵 Naqd: {money(d['cash'])}",
        f"💳 Karta: {money(d['card'])}",
        f"📲 O'tkazma: {money(d['transfer'])}",
        f"📒 Nasiya: {money(d['credit'])}",
    ]


def _extras(d: dict) -> list[str]:
    out = []
    if d["returns"]:
        out.append(f"↩️ Qaytarish: {money(d['returns'])} ({d['returnsCount']} ta)")
    if d["discount"]:
        out.append(f"🏷 Chegirma: {money(d['discount'])}")
    if d["expenses"]:
        out.append(f"🧾 Xarajat: {money(d['expenses'])}")
    if d["debtPaid"]:
        out.append(f"✅ Qarz to'landi: {money(d['debtPaid'])}")
    return out


def day_report(data: dict, title: str | None = None) -> str:
    d = data["day"]
    lines = [
        f"<b>{title or '📊 ' + human_date(data['date']) + ' — kunlik hisobot'}</b>",
        "",
        f"Savdo: <b>{money(d['net'])}</b> ({d['count']} chek)",
        f"Yalpi foyda: <b>{money(d['grossProfit'])}</b>",
        f"O'rtacha chek: {money(d['avgCheck'])}",
        "",
        *_payments(d),
        *_extras(d),
    ]
    if data.get("top"):
        lines += ["", "<b>Eng ko'p sotilgan:</b>"]
        lines += [
            f"{i}. {escape(t['name'])} — {t['qty']} {escape(t['unit'])} ({money(t['revenue'])})"
            for i, t in enumerate(data["top"], 1)
        ]
    m = data["month"]
    lines += ["", f"Oy boshidan: {money(m['net'])}, foyda {money(m['grossProfit'])}"]
    b = data.get("balances") or {}
    lines.append(f"Kassada: {money(b.get('cash'))} · Bankda: {money(b.get('bank'))}")
    return cut("\n".join(lines))


def period_report(data: dict, title: str) -> str:
    s, p = data["summary"], data["previous"]
    lines = [
        f"<b>{title}</b>",
        f"{human_date(data['from'])} — {human_date(data['to'])}",
        "",
        f"Savdo: <b>{money(s['net'])}</b>{delta(s['net'], p['net'])} ({s['count']} chek)",
        f"Yalpi foyda: <b>{money(s['grossProfit'])}</b>{delta(s['grossProfit'], p['grossProfit'])}",
        f"O'rtacha chek: {money(s['avgCheck'])}",
        f"Xarajatlar: {money(s['expenses'])}",
        f"Foyda − xarajat: <b>{money(s['grossProfit'] - s['expenses'])}</b>",
        "",
        *_payments(s),
    ]
    if s["returns"]:
        lines.append(f"↩️ Qaytarish: {money(s['returns'])} ({s['returnsCount']} ta)")
    if p["net"]:
        lines += ["", f"<i>Oldingi shunday davr: {money(p['net'])}</i>"]
    if data.get("top"):
        lines += ["", "<b>Eng ko'p tushum keltirgan:</b>"]
        lines += [
            f"{i}. {escape(t['name'])} — {t['qty']} {escape(t['unit'])} ({money(t['revenue'])})"
            for i, t in enumerate(data["top"], 1)
        ]
    b = data.get("balances") or {}
    lines += ["", f"Kassada: {money(b.get('cash'))} · Bankda: {money(b.get('bank'))}"]
    return cut("\n".join(lines))


def month_report(data: dict) -> str:
    m = data["month"]
    d = date.fromisoformat(data["date"])
    return "\n".join(
        [
            f"<b>📅 {MONTHS[d.month - 1].capitalize()} oyi ({d.day}-sanagacha)</b>",
            "",
            f"Savdo: <b>{money(m['net'])}</b> ({m['count']} chek)",
            f"Yalpi foyda: <b>{money(m['grossProfit'])}</b>",
            f"Qaytarish: {money(m['returns'])}",
            f"Xarajatlar: {money(m['expenses'])}",
            f"Naqd {money(m['cash'])} · Karta {money(m['card'])} · O'tkazma {money(m['transfer'])} · Nasiya {money(m['credit'])}",
        ]
    )


def _products(products: list[dict], limit: int = 25) -> list[str]:
    rows = [p for p in products if p["netQty"] or p["returnedQty"]]
    if not rows:
        return ["Tovar sotilmagan"]
    out = []
    for p in rows[:limit]:
        ret = f" (qaytdi {p['returnedQty']})" if p["returnedQty"] else ""
        out.append(f"• {escape(p['name'])} — {p['netQty']} {escape(p['unit'])}{ret} = {money(p['net'])}")
    if len(rows) > limit:
        out.append(f"… yana {len(rows) - limit} xil tovar (to'liq ro'yxat panelda)")
    return out


def shift_detail(s: dict) -> str:
    r = s["report"]
    head = f"🟢 Smena #{s['number']} ochiq" if s["status"] == "open" else f"🔒 Smena #{s['number']}"
    when = f"{s['openedAt'][:16].replace('T', ' ')} — {(s['closedAt'] or '')[:16].replace('T', ' ') or 'hozir'}"
    lines = [
        f"<b>{head}</b>",
        f"Kassir: {escape(s['cashier'] or '—')}",
        when,
        "",
        f"Savdo: <b>{money(r['net'])}</b> ({r['salesCount']} chek)",
        f"Naqd {money(r['cash'])} · Karta {money(r['card'])}",
        f"O'tkazma {money(r['transfer'])} · Nasiya {money(r['credit'])}",
    ]
    if r["returnsTotal"]:
        lines.append(f"↩️ Qaytarish: {money(r['returnsTotal'])}")
    if r.get("grossProfit") is not None:
        lines.append(f"Yalpi foyda: {money(r['grossProfit'])}")
    lines.append(f"Kassada bo'lishi kerak: <b>{money(r['expectedCash'])}</b>")
    if s["status"] == "closed":
        lines.append(f"Sanalgan: {money(s['countedCash'])}")
        diff = s.get("difference") or 0
        if diff:
            lines.append(f"{'⚠️ Kamomad' if diff < 0 else '➕ Ortiqcha'}: {money(abs(diff))}")
    lines += ["", "<b>Sotilgan tovarlar:</b>", *_products(r.get("products") or [])]
    return cut("\n".join(lines))


def shift_text(data: dict) -> str:
    s = data.get("shift")
    if not s:
        return "🔒 Hozir ochiq smena yo'q."
    return shift_detail(s)


def shift_button(s: dict) -> str:
    day = s["openedAt"][5:10].split("-")
    mark = "🟢" if s["status"] == "open" else "🔒"
    return f"{mark} #{s['number']} · {day[1]}.{day[0]} · {num(s['salesNet'])}"


def shifts_text(items: list[dict]) -> str:
    if not items:
        return "Hali smena ochilmagan."
    return "<b>🗂 Oxirgi smenalar</b>\nBirini tanlang — to'liq hisobot va sotilgan tovarlar chiqadi."


def balances_text(summary: dict, check: dict | None) -> str:
    b = summary.get("balances") or {}
    lines = [
        "<b>💰 Pul</b>",
        "",
        f"Kassada (naqd): <b>{money(b.get('cash'))}</b>",
        f"Bankda (karta, o'tkazma): <b>{money(b.get('bank'))}</b>",
        f"Jami: {money((b.get('cash') or 0) + (b.get('bank') or 0))}",
    ]
    s = summary.get("shift")
    if s:
        lines.append(f"Ochiq smena #{s['number']}: kassa qutisida {money(s['report']['expectedCash'])} bo'lishi kerak")
    if check:
        lines += ["", integrity_text(check)]
    return "\n".join(lines)


def integrity_text(check: dict) -> str:
    if check.get("ok"):
        return "✅ Hisob-kitob to'g'ri: kassa, bank, ombor va qarzlar buxgalteriya bilan tiyinigacha mos."
    bad = [i for i in check.get("items", []) if not i["ok"]]
    lines = ["⚠️ <b>Hisobda farq bor:</b>"]
    lines += [f"• {escape(i['label'])}: farq {money(i['diff'])}" for i in bad]
    lines.append("Panelda Buxgalteriya → Tekshiruv bo'limini oching.")
    return "\n".join(lines)


def top_text(a: dict) -> str:
    rows = a.get("topQty") or []
    if not rows:
        return "🔥 Oxirgi 30 kunda sotuv yo'q."
    lines = [f"<b>🔥 Eng ko'p sotilganlar</b> ({human_date(a['from'])} — {human_date(a['to'])})", ""]
    for i, r in enumerate(rows, 1):
        g = r["growth"]
        trend = (
            " 🆕"
            if r["trend"] == "new"
            else (f" 🔺+{g:.0f}%" if g and g > 0 else f" 🔻{g:.0f}%" if g and g < 0 else "")
        )
        lines.append(
            f"{i}. {escape(r['product'])} — {num(r['unitQty'])} {escape(r['unit'])}, {money(r['revenue'])}{trend}"
        )
    if a.get("topProfit"):
        lines += ["", "<b>Eng ko'p foyda:</b>"]
        lines += [f"• {escape(r['product'])} — {money(r['profit'])}" for r in a["topProfit"]]
    return cut("\n".join(lines))


def demand_text(a: dict) -> str:
    s = a["summary"]
    lines = [
        f"<b>📈 Talab</b> (oxirgi {s['days']} kun, oldingi {s['days']} kun bilan)",
        "",
        f"O'sayotgan: {s['growing']} · Tushayotgan: {s['falling']} · Sotilmayotgan: {s['notSelling']}",
    ]
    if a.get("growing"):
        lines += ["", "<b>🔺 Talabi o'smoqda:</b>"]
        for r in a["growing"]:
            g = "yangi" if r["growth"] is None else f"+{r['growth']:.0f}%"
            lines.append(
                f"• {escape(r['product'])}: {num(r['prevUnitQty'])} → {num(r['unitQty'])} {escape(r['unit'])} ({g})"
            )
    if a.get("falling"):
        lines += ["", "<b>🔻 Talabi tushmoqda:</b>"]
        for r in a["falling"]:
            lines.append(
                f"• {escape(r['product'])}: {num(r['prevUnitQty'])} → {num(r['unitQty'])} {escape(r['unit'])} ({r['growth']:.0f}%)"
            )
    if not a.get("growing") and not a.get("falling"):
        lines += ["", "Talabda sezilarli o'zgarish yo'q."]
    return cut("\n".join(lines))


def reorder_text(a: dict) -> str:
    rows = a.get("reorder") or []
    if not rows:
        return "🛒 Hamma dori kamida 2 haftaga yetadi."
    lines = ["<b>🛒 Tez orada tugaydi — buyurtma bering</b>", "<i>30 kunlik ehtiyoj hisobida</i>", ""]
    for r in rows:
        left = "tugagan" if r["daysLeft"] == 0 else f"{r['daysLeft']} kunga yetadi"
        lines.append(
            f"• {escape(r['product'])}: qoldiq {num(r['stockUnit'])} {escape(r['unit'])}, {left} → <b>{num(r['reorder'])} {escape(r['unit'])}</b>"
        )
    return cut("\n".join(lines))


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
    if alerts.get("fiscalPending"):
        lines += ["", f"🧾 Fiskal raqami kiritilmagan cheklar: {alerts['fiscalPending']} ta"]
    if check and not check.get("ok"):
        lines += ["", integrity_text(check)]
    if len(lines) == 3:
        lines += ["", "Hammasi joyida: muddati yaqin, kam qolgan dori va eski qarz yo'q."]
    return cut("\n".join(lines))


def expiry_text(alerts: dict) -> str:
    items = alerts.get("expiring") or []
    if not items:
        return "⏳ Muddati yaqinlashgan dori yo'q."
    lines = ["<b>⏳ Muddati yaqinlashgan / o'tgan</b>", ""]
    for b in items[:25]:
        mark = "❌" if b["daysLeft"] < 0 else "⚠️" if b["daysLeft"] <= 30 else "•"
        when = "muddati o'tgan" if b["daysLeft"] < 0 else f"{b['daysLeft']} kun qoldi"
        lines.append(f"{mark} {escape(b['product'])} — {b['qty']} {escape(b['baseUnit'])}, {when}")
    return "\n".join(lines)


def low_text(alerts: dict) -> str:
    items = alerts.get("lowStock") or []
    if not items:
        return "📉 Hamma dori yetarli."
    lines = ["<b>📉 Tugayotgan dorilar</b>", ""]
    lines += [f"• {escape(i['product'])} — {i['have']} {escape(i['baseUnit'])} (min {i['min']})" for i in items[:30]]
    return "\n".join(lines)


def debts_text(data: dict) -> str:
    items = data.get("items") or []
    if not items:
        return "💳 Nasiya qarzlar yo'q."
    lines = [f"<b>💳 Mijozlar qarzi: {money(data['total'])}</b>", ""]
    for c in items:
        days = f", {c['days']} kun" if c.get("days") is not None else ""
        lines.append(f"• {escape(c['name'])} {escape(c['phone'] or '')} — {money(c['debt'])}{days}")
    return "\n".join(lines)


def stock_text(q: str, items: list[dict]) -> str:
    if not items:
        return f"🔍 «{escape(q)}» topilmadi."
    blocks = []
    for p in items:
        units = ", ".join(f"{escape(u['name'])} — {money(u['price'])}" for u in p["units"] if u["price"])
        exp = f", muddat {p['nearestExpiry']}" if p.get("nearestExpiry") else ""
        blocks.append(f"<b>{escape(p['name'])}</b>\nQoldiq: {p['sellable']} {escape(p['baseUnit'])}{exp}\n{units}")
    return cut(f"<b>🔍 «{escape(q)}»</b>\n\n" + "\n\n".join(blocks))


EXCEL_KINDS = {
    "products-today": ("Bugungi savdo (tovarlar)", "products", "today"),
    "products-month": ("Shu oy savdosi (tovarlar)", "products", "month"),
    "days-month": ("Shu oy kunlar bo'yicha", "days", "month"),
    "analytics": ("Tovar analitikasi (30 kun)", "analytics", "30d"),
    "stock": ("Ombor qiymati", "stock", None),
    "debts": ("Qarzlar", "debts", None),
    "cashbook": ("Kassa kitobi (shu oy)", "cashbook", "month"),
}
