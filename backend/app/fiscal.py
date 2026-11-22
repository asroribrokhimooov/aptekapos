"""Fiskal kassa bilan ishlash.

Apparat modeli aniqlangach `ApiFiscal` shu modelning protokoli bo'yicha to'ldiriladi.
Hozir ikki rejim ishlaydi:
- off     — fiskal chek talab qilinmaydi;
- manual  — kassir chekni fiskal apparatda alohida uradi va chek raqamini tizimga kiritadi (yoki keyin belgilaydi).
"""

from dataclasses import dataclass

from app.models import Sale, SaleReturn


@dataclass
class FiscalResult:
    ok: bool
    number: str = ""
    sign: str = ""
    qr: str = ""
    error: str = ""


def receipt_payload(sale: Sale, pharmacy: dict) -> dict:
    """Fiskal modulga yuboriladigan chek ma'lumoti (OFD formatiga yaqin). Integratsiyada shu ishlatiladi."""
    return {
        "number": sale.number,
        "time": sale.created_at.isoformat(),
        "inn": pharmacy.get("inn", ""),
        "items": [
            {
                "name": line.name,
                "ikpu": line.ikpu_code,
                "packageCode": line.package_code,
                "unit": line.unit_name,
                "qty": line.qty,
                "price": line.price,
                "discount": line.discount,
                "total": line.total,
                "vatRate": line.vat_rate,
                "vat": line.vat,
                "marking": line.marking_codes or [],
            }
            for line in sale.lines
        ],
        "payments": {
            "cash": sale.paid_cash,
            "card": sale.paid_card,
            "transfer": sale.paid_transfer,
            "credit": sale.paid_credit,
        },
        "total": sale.total,
    }


class Fiscal:
    mode = "off"

    async def register_sale(self, sale: Sale, pharmacy: dict) -> FiscalResult | None:
        return None

    async def register_return(self, ret: SaleReturn, pharmacy: dict) -> FiscalResult | None:
        return None


class ManualFiscal(Fiscal):
    mode = "manual"


class ApiFiscal(Fiscal):  # pragma: no cover - apparat modeli aniqlangach yoziladi
    mode = "api"

    def __init__(self, url: str, key: str, model: str):
        self.url, self.key, self.model = url, key, model

    async def register_sale(self, sale: Sale, pharmacy: dict) -> FiscalResult | None:
        return FiscalResult(ok=False, error=f"{self.model or 'Fiskal apparat'} integratsiyasi hali ulanmagan")


def device(cfg: dict) -> Fiscal:
    mode = cfg.get("mode", "manual")
    if mode == "api":
        return ApiFiscal(cfg.get("apiUrl", ""), cfg.get("apiKey", ""), cfg.get("deviceModel", ""))
    if mode == "manual":
        return ManualFiscal()
    return Fiscal()
