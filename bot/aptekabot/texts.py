"""Xabar matnlari (HTML)."""

from datetime import date
from html import escape

MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"]

BTN_TODAY = "📊 Bugun"
BTN_MONTH = "📅 Shu oy"
BTN_SHIFT = "🔒 Smena"
BTN_EXPIRY = "⏳ Muddat"
BTN_LOW = "📉 Kam qolgan"
BTN_DEBTS = "💳 Qarzlar"
BTN_STOCK = "🔍 Qoldiq"


def money(v: int | float | None) -> str:
    return f"{int(v or 0):,}".replace(",", " ") + " so'm"


def human_date(iso: str) -> str:
    d = date.fromisoformat(iso[:10])
    return f"{d.day}-{MONTHS[d.month - 1]}"


def welcome(name: str) -> str:
    return (
        f"Assalomu alaykum, {escape(name)}!\n\n"
        "Bu — aptekangiz boti. Har kuni kechqurun savdo hisobotini yuboraman, "
        "muddati yaqinlashgan va tugayotgan dorilar haqida eslataman.\n\n"
        "Pastdagi tugmalardan foydalaning yoki dori nomini yozing — qoldig'ini aytaman."
    )


NO_ACCESS = "Kechirasiz, bu bot faqat apteka egasi va mas'ul xodimlar uchun.\nSizning Telegram ID: <code>{id}</code>"


def day_report(data: dict, title: str | None = None) -> str:
    d = data["day"]
    lines = [
        f"<b>{title or '📊 ' + human_date(data['date']) + ' — kunlik hisobot'}</b>",
        "",
        f"Savdo: <b>{money(d['net'])}</b> ({d['count']} chek)",
        f"Yalpi foyda: <b>{money(d['grossProfit'])}</b>",
        f"O'rtacha chek: {money(d['avgCheck'])}",
        "",
        f"💵 Naqd: {money(d['cash'])}",
        f"💳 Karta: {money(d['card'])}",
        f"📲 O'tkazma: {money(d['transfer'])}",
        f"📒 Nasiya: {money(d['credit'])}",
    ]
    if d["returns"]:
        lines.append(f"↩️ Qaytarish: {money(d['returns'])} ({d['returnsCount']} ta)")
    if d["discount"]:
        lines.append(f"🏷 Chegirma: {money(d['discount'])}")
    if d["expenses"]:
        lines.append(f"🧾 Xarajat: {money(d['expenses'])}")
    if d["debtPaid"]:
        lines.append(f"✅ Qarz to'landi: {money(d['debtPaid'])}")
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
    return "\n".join(lines)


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


def shift_text(data: dict) -> str:
    s = data.get("shift")
    if not s:
        return "🔒 Hozir ochiq smena yo'q."
    r = s["report"]
    return "\n".join(
        [
            f"<b>🟢 Smena #{s['number']} ochiq</b>",
            f"Kassir: {escape(s['cashier'] or '—')}",
            f"Ochilgan: {s['openedAt'][11:16]}",
            "",
            f"Savdo: {money(r['net'])} ({r['salesCount']} chek)",
            f"Kassada bo'lishi kerak: <b>{money(r['expectedCash'])}</b>",
        ]
    )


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
    lines = [f"<b>🔍 «{escape(q)}»</b>", ""]
    for p in items:
        units = ", ".join(f"{escape(u['name'])} — {money(u['price'])}" for u in p["units"] if u["price"])
        exp = f", muddat {p['nearestExpiry']}" if p.get("nearestExpiry") else ""
        lines.append(f"<b>{escape(p['name'])}</b>\nQoldiq: {p['sellable']} {escape(p['baseUnit'])}{exp}\n{units}")
    return "\n\n".join(lines[:2]) + ("\n\n" + "\n\n".join(lines[2:]) if len(lines) > 2 else "")
