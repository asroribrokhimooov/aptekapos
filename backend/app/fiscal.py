"""Fiskal kassa (onlayn-NKM) bilan ishlash.

Aptekada: PAX A930 terminali + ERA ilovasi (virtual kassa, fiskal modul — "FM ID" chekda).

Rejimlar:
- off     — fiskal chek talab qilinmaydi (faqat sinov uchun);
- manual  — kassir sotuvni ERA terminalida ham uradi ("Savdo"), so'ng ERA chekidagi QR-kodni
            skaner bilan o'qitadi (yoki chek raqamini yozadi) — sotuv fiskal chekka bog'lanadi;
- api     — ERA·API (bulutli integratsiya, HTTPS + token): sotuv/qaytarish avtomatik yuboriladi.
            ERA'dan hujjat va token olingach `ApiFiscal._send` dagi so'rov/javob formati moslanadi.

ERA (va boshqa onlayn-NKM) chekidagi QR — soliq.uz OFD havolasi:
    https://ofd.soliq.uz/check?t=<FM ID>&r=<chek №>&c=<YYYYMMDDhhmmss>&s=<fiskal imzo>
Shu havola o'qilsa chek raqami, fiskal imzo, FM ID va vaqt aniq olinadi.
"""

import logging
from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import parse_qs, urlsplit

import httpx

from app.models import Sale, SaleReturn

log = logging.getLogger("aptekapos.fiscal")


@dataclass
class FiscalResult:
    ok: bool
    number: str = ""
    sign: str = ""
    qr: str = ""
    error: str = ""


@dataclass
class OfdReceipt:
    """ERA chekidagi QR-koddan olingan ma'lumot."""

    number: str
    sign: str = ""
    terminal: str = ""
    time: datetime | None = None
    url: str = ""
    extra: dict = field(default_factory=dict)


def parse_ofd_qr(text: str) -> OfdReceipt | None:
    """OFD QR havolasini (yoki oddiy chek raqamini) tahlil qiladi. Tanib bo'lmasa — None."""
    text = (text or "").strip()
    if not text:
        return None
    if text.isdigit():
        return OfdReceipt(number=text.lstrip("0") or "0")
    if "://" not in text and "?" not in text:
        return None
    try:
        parts = urlsplit(text if "://" in text else f"https://x/{text.lstrip('/')}")
    except ValueError:
        return None
    q = {k.lower(): v[0].strip() for k, v in parse_qs(parts.query).items() if v and v[0].strip()}
    number = q.get("r", "")
    if not number.isdigit():
        return None
    time = None
    if len(q.get("c", "")) == 14 and q["c"].isdigit():
        try:
            time = datetime.strptime(q["c"], "%Y%m%d%H%M%S")
        except ValueError:
            time = None
    return OfdReceipt(
        number=number.lstrip("0") or "0",
        sign=q.get("s", ""),
        terminal=q.get("t", ""),
        time=time,
        url=text[:400],
    )


def _line(name: str, ikpu: str, package: str, unit: str, qty: int, price: int, discount: int, total: int,
          vat_rate: int, vat: int, marking: list | None) -> dict:  # fmt: skip
    # Mijoz komissiyasi qator jami ichida. Fiskal birlik narxi butun so‘mda,
    # bo‘linmaydigan qoldiq chegirmada hisobga olinadi.
    if qty and price * qty < total + discount:
        price = (total + discount + qty - 1) // qty
        discount = price * qty - total
    return {
        "name": name,
        "ikpu": ikpu,  # MXIK kodi (17 raqam)
        "packageCode": package,  # o'lchov/qadoq kodi (tasnif.soliq.uz)
        "unit": unit,
        "qty": qty,
        "price": price,  # so'm, bir birlik narxi
        "discount": discount,
        "total": total,  # so'm, chegirmadan keyin
        "vatRate": vat_rate,
        "vat": vat,
        "marking": marking or [],
    }


def receipt_payload(sale: Sale, pharmacy: dict) -> dict:
    """Fiskal modulga yuboriladigan sotuv cheki (OFD maydonlariga mos). Summalar — so'mda."""
    return {
        "type": "sale",
        "number": sale.number,
        "time": sale.created_at.isoformat(),
        "inn": pharmacy.get("inn", ""),
        "items": [
            _line(
                line.name,
                line.ikpu_code,
                line.package_code,
                line.unit_name,
                line.qty,
                line.price,
                line.discount,
                line.total,
                line.vat_rate,
                line.vat,
                line.marking_codes,
            )  # fmt: skip
            for line in sale.lines
        ],
        "payments": {
            "cash": sale.paid_cash,
            "card": sale.paid_card,
            "transfer": sale.paid_transfer,
            "credit": sale.paid_credit,
        },
        "receivedCash": sale.received_cash,
        "total": sale.total,
        "vatTotal": sale.vat_total,
    }


def return_payload(ret: SaleReturn, sale: Sale, pharmacy: dict) -> dict:
    """Qaytarish cheki: OFD asl chekka havola talab qiladi (FM ID, chek №, vaqt, fiskal imzo)."""
    by_id = {line.id: line for line in sale.lines}
    items = []
    for r in ret.lines:
        src = by_id.get(r.line_id)
        price = src.price if src else (r.total // r.qty if r.qty else 0)
        items.append(
            _line(
                r.name,
                src.ikpu_code if src else "",
                src.package_code if src else "",
                r.unit_name,
                r.qty,
                price,
                max(0, price * r.qty - r.total),
                r.total,
                src.vat_rate if src else 0,
                r.vat,
                r.marking_codes if r.marking_codes is not None else (src.marking_codes or [])[: r.qty] if src else [],
            )  # fmt: skip
        )
    original = parse_ofd_qr(sale.fiscal_qr) if sale.fiscal_qr else None
    return {
        "type": "return",
        "number": ret.number,
        "time": ret.created_at.isoformat() if ret.created_at else None,
        "inn": pharmacy.get("inn", ""),
        "items": items,
        "payments": {
            method: amount
            for method in ("cash", "card", "transfer", "credit")
            if (amount := getattr(ret, f"paid_{method}", 0))
        } or {ret.method: ret.total},
        "total": ret.total,
        "vatTotal": ret.vat_total,
        "refundOf": {
            "saleNumber": sale.number,
            "receiptNumber": sale.fiscal_number,
            "fiscalSign": sale.fiscal_sign,
            "terminalId": original.terminal if original else "",
            "time": original.time.isoformat() if original and original.time else None,
            "qr": sale.fiscal_qr,
        },
    }


class Fiscal:
    mode = "off"

    async def register_sale(self, sale: Sale, pharmacy: dict) -> FiscalResult | None:
        return None

    async def register_return(self, ret: SaleReturn, sale: Sale, pharmacy: dict) -> FiscalResult | None:
        return None


class ManualFiscal(Fiscal):
    mode = "manual"


class ApiFiscal(Fiscal):
    """ERA·API (bulut) orqali avtomatik fiskallashtirish.

    Hozirgi so'rov: POST <apiUrl> JSON (receipt_payload / return_payload), sarlavhada
    `Authorization: Bearer <apiKey>` va `X-API-Key`. Javobdan chek raqami, fiskal imzo va QR havola olinadi
    (bir nechta keng tarqalgan maydon nomlari tekshiriladi; QR havola bo'lsa — undan).
    ERA rasmiy hujjati kelgach faqat `_send` va `_result` shu hujjatga moslanadi.
    """

    mode = "api"
    timeout = 20.0

    def __init__(self, url: str, key: str, model: str):
        self.url, self.key, self.model = url.strip(), key.strip(), model

    async def register_sale(self, sale: Sale, pharmacy: dict) -> FiscalResult:
        return await self._send(receipt_payload(sale, pharmacy))

    async def register_return(self, ret: SaleReturn, sale: Sale, pharmacy: dict) -> FiscalResult:
        return await self._send(return_payload(ret, sale, pharmacy))

    async def _send(self, payload: dict) -> FiscalResult:
        if not self.url.startswith(("http://", "https://")):
            return FiscalResult(ok=False, error="Fiskal API manzili sozlanmagan (Sozlamalar → Fiskal apparat)")
        headers = {"Accept": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
            headers["X-API-Key"] = self.key
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(self.url, json=payload, headers=headers)
        except httpx.HTTPError as e:
            log.warning("Fiskal API bilan aloqa yo'q: %s", e)
            return FiscalResult(ok=False, error=f"Fiskal server bilan aloqa yo'q: {type(e).__name__}")
        try:
            body = res.json()
        except ValueError:
            body = {}
        if res.status_code >= 400:
            msg = _pick(body, "message", "error", "errorMessage", "detail") if isinstance(body, dict) else ""
            return FiscalResult(
                ok=False, error=f"Fiskal server xatosi {res.status_code}: {msg or res.text[:200]}"[:400]
            )
        return self._result(body if isinstance(body, dict) else {})

    @staticmethod
    def _result(body: dict) -> FiscalResult:
        data = body.get("data") if isinstance(body.get("data"), dict) else body
        if data.get("success") is False or data.get("ok") is False:
            return FiscalResult(ok=False, error=str(_pick(data, "message", "error") or "Fiskal server rad etdi")[:400])
        qr = str(_pick(data, "qr", "qrUrl", "qrCode", "qr_code", "receiptUrl", "url") or "")
        parsed = parse_ofd_qr(qr) if qr else None
        number = str(_pick(data, "receiptNumber", "receipt_number", "number", "receiptSeq", "checkNumber") or "")
        sign = str(_pick(data, "fiscalSign", "fiscal_sign", "sign", "signature") or "")
        number = number or (parsed.number if parsed else "")
        sign = sign or (parsed.sign if parsed else "")
        if not number and not qr:
            return FiscalResult(ok=False, error="Fiskal server javobida chek raqami yo'q")
        return FiscalResult(ok=True, number=number[:80], sign=sign[:120], qr=qr[:400])


def _pick(data: dict, *keys: str):
    for k in keys:
        if data.get(k) not in (None, ""):
            return data[k]
    return None


def device(cfg: dict) -> Fiscal:
    mode = cfg.get("mode", "manual")
    if mode == "api":
        return ApiFiscal(cfg.get("apiUrl", ""), cfg.get("apiKey", ""), cfg.get("deviceModel", ""))
    if mode == "manual":
        return ManualFiscal()
    return Fiscal()
