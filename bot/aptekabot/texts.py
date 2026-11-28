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
    "<b>📊 Hisobotlar</b>\n\nBo'limni tanlang — keyin davrni. Har bir hisobot matn, PDF va Excel ko'rinishida chiqadi."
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
        "Men aptekangizning hisobot yordamchisiman. Har kuni kunlik hisobotni (matn, PDF, Excel) o'zim yuboraman, "
        "qolgan istalgan hisobotni tugmalar orqali olasiz."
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


def integrity_text(check: dict) -> str:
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
    if check and not check.get("ok"):
        lines += ["", integrity_text(check)]
    if len(lines) == 3:
        lines += ["", "Hammasi joyida: muddati yaqin, kam qolgan dori va eski qarz yo'q."]
    return cut("\n".join(lines))


def low_text(alerts: dict) -> str:
    items = alerts.get("lowStock") or []
    if not items:
        return "📉 Hamma dori yetarli."
    lines = ["<b>📉 Tugayotgan dorilar</b>", ""]
    lines += [f"• {escape(i['product'])} — {i['have']} {escape(i['baseUnit'])} (min {i['min']})" for i in items[:30]]
    return cut("\n".join(lines))
