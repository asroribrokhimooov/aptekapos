"use client";

import { createPortal } from "react-dom";
import { useSyncExternalStore } from "react";
import type { Sale, Settings, Shift } from "@/lib/api";
import { formatDateTime, formatNumber, methodLabel } from "@/lib/utils";

const subscribe = () => () => {};

/** Chop etiladigan chek: faqat `print` paytida ko'rinadi (globals.css .print-area). */
export function PrintArea({ children, width = 80 }: { children: React.ReactNode; width?: number }) {
  const mounted = useSyncExternalStore(subscribe, () => true, () => false);
  if (!mounted) return null;
  return createPortal(
    <div className="print-area print-only" data-width={width}>
      {children}
    </div>,
    document.body,
  );
}

const Row = ({ left, right, bold }: { left: React.ReactNode; right: React.ReactNode; bold?: boolean }) => (
  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontWeight: bold ? 700 : 400 }}>
    <span>{left}</span>
    <span style={{ whiteSpace: "nowrap" }}>{right}</span>
  </div>
);

const Line = () => <div style={{ borderTop: "1px dashed #000", margin: "4px 0" }} />;

export function SaleReceipt({ sale, settings, copy }: { sale: Sale; settings: Settings | null; copy?: boolean }) {
  const ph = settings?.pharmacy;
  return (
    <div>
      {copy && <div style={{ textAlign: "center", fontWeight: 700 }}>NUSXA</div>}
      <div style={{ textAlign: "center", fontWeight: 700, fontSize: "1.15em" }}>{ph?.name || "Veterinariya aptekasi"}</div>
      {ph?.legalName && <div style={{ textAlign: "center" }}>{ph.legalName}</div>}
      {ph?.address && <div style={{ textAlign: "center" }}>{ph.address}</div>}
      {(ph?.phone || ph?.inn) && (
        <div style={{ textAlign: "center" }}>
          {ph?.phone} {ph?.inn ? `STIR: ${ph.inn}` : ""}
        </div>
      )}
      <Line />
      <Row left={`Chek № ${sale.number}`} right={formatDateTime(sale.createdAt)} />
      {sale.cashier && <Row left="Kassir" right={sale.cashier} />}
      {sale.customer && <Row left="Mijoz" right={sale.customer} />}
      <Line />
      {sale.lines.map((l) => (
        <div key={l.id} style={{ marginBottom: 3 }}>
          <div>{l.name}</div>
          <Row left={`${l.qty} ${l.unitName} × ${formatNumber(l.price)}`} right={formatNumber(l.total)} />
          {l.discount > 0 && <Row left="  chegirma" right={`-${formatNumber(l.discount)}`} />}
          {l.vatRate > 0 && <Row left={`  QQS ${l.vatRate}%`} right={formatNumber(l.vat)} />}
          {l.withdrawal && <div style={{ fontSize: "0.9em" }}>{`  Karantin: ${l.withdrawal}`}</div>}
          {/* Markirovka: GTIN + seriya raqami (01…21…) — aylanmadan chiqarilgan qadoqni aniqlash uchun */}
          {l.markingCodes?.map((c) => (
            <div key={c} style={{ fontSize: "0.85em", wordBreak: "break-all" }}>{`  KM: ${c.slice(0, 31)}`}</div>
          ))}
        </div>
      ))}
      {sale.prescription && <div style={{ marginTop: 3 }}>{`Retsept: ${[sale.prescription.number && `№ ${sale.prescription.number}`, sale.prescription.vet].filter(Boolean).join(", ")}`}</div>}
      <Line />
      {sale.discount > 0 && <Row left="Chegirma" right={`-${formatNumber(sale.discount)}`} />}
      <Row left="JAMI" right={`${formatNumber(sale.total)} so'm`} bold />
      {sale.vatTotal > 0 && <Row left="shu jumladan QQS" right={formatNumber(sale.vatTotal)} />}
      {sale.receivedCash > 0 && <Row left="Naqd berildi" right={formatNumber(sale.receivedCash)} />}
      {sale.paidCard > 0 && <Row left="Karta" right={formatNumber(sale.paidCard)} />}
      {sale.paidTransfer > 0 && <Row left="O'tkazma" right={formatNumber(sale.paidTransfer)} />}
      {sale.paidCredit > 0 && <Row left="Nasiya" right={formatNumber(sale.paidCredit)} />}
      {sale.change > 0 && <Row left="Qaytim" right={formatNumber(sale.change)} bold />}
      {sale.paidCredit > 0 && sale.customerDebt !== null && <Row left="Umumiy qarzingiz" right={formatNumber(sale.customerDebt)} />}
      {sale.fiscal.number && (
        <>
          <Line />
          <Row left="Fiskal chek" right={sale.fiscal.number} />
        </>
      )}
      {!sale.fiscal.number && (
        <>
          <Line />
          <div style={{ textAlign: "center" }}>Fiskal chek emas</div>
        </>
      )}
      <Line />
      {ph?.receiptHeader && <div style={{ textAlign: "center" }}>{ph.receiptHeader}</div>}
      {ph?.receiptFooter && <div style={{ textAlign: "center", marginTop: 2 }}>{ph.receiptFooter}</div>}
      <div style={{ height: 12 }} />
    </div>
  );
}

/** Smena hisoboti. mode: summary — umumiy (X/Z); full — umumiy + sotilgan tovarlar; products — faqat tovarlar ro'yxati. */
export function ShiftReceipt({ shift, settings, mode = "summary" }: { shift: Shift; settings: Settings | null; mode?: "summary" | "full" | "products" }) {
  const r = shift.report;
  const products = (r?.products ?? []).filter((p) => p.netQty || p.returnedQty);
  const productList = (
    <>
      <div style={{ fontWeight: 700, marginTop: 2 }}>SOTILGAN TOVARLAR</div>
      {products.length === 0 && <div>Tovar sotilmagan</div>}
      {products.map((p) => (
        <div key={`${p.productId}-${p.unit}`} style={{ marginBottom: 2 }}>
          <div>{p.name}</div>
          <Row left={`  ${p.netQty} ${p.unit}${p.returnedQty ? ` (qaytdi ${p.returnedQty})` : ""}`} right={formatNumber(p.net)} />
        </div>
      ))}
      <Line />
      <Row left={`Jami: ${products.length} xil tovar`} right={formatNumber(products.reduce((a, p) => a + p.net, 0))} bold />
    </>
  );
  if (mode === "products") {
    return (
      <div>
        <div style={{ textAlign: "center", fontWeight: 700 }}>{settings?.pharmacy.name}</div>
        <div style={{ textAlign: "center", fontWeight: 700 }}>SMENA № {shift.number}: TOVARLAR</div>
        <Row left={formatDateTime(shift.openedAt)} right={shift.closedAt ? formatDateTime(shift.closedAt) : "ochiq"} />
        <Line />
        {productList}
        <div style={{ height: 12 }} />
      </div>
    );
  }
  return (
    <div>
      <div style={{ textAlign: "center", fontWeight: 700 }}>{settings?.pharmacy.name}</div>
      <div style={{ textAlign: "center", fontWeight: 700 }}>{shift.status === "closed" ? "Z-HISOBOT" : "X-HISOBOT"}</div>
      <Line />
      <Row left={`Smena № ${shift.number}`} right={shift.cashier ?? ""} />
      <Row left="Ochildi" right={formatDateTime(shift.openedAt)} />
      {shift.closedAt && <Row left="Yopildi" right={formatDateTime(shift.closedAt)} />}
      <Line />
      {r && (
        <>
          <Row left={`Sotuv (${r.salesCount} chek)`} right={formatNumber(r.salesTotal)} />
          <Row left="  naqd" right={formatNumber(r.cash)} />
          <Row left="  karta" right={formatNumber(r.card)} />
          <Row left="  o'tkazma" right={formatNumber(r.transfer)} />
          <Row left="  nasiya" right={formatNumber(r.credit)} />
          <Row left="Chegirmalar" right={formatNumber(r.discount)} />
          <Row left="Qaytarishlar" right={formatNumber(r.returnsTotal)} />
          <Row left="Sof savdo" right={formatNumber(r.net)} bold />
          <Line />
          <Row left="Boshlang'ich naqd" right={formatNumber(shift.openingCash)} />
          {r.cashMoves.map((m) => (
            <Row key={m.kind} left={m.label} right={formatNumber(m.amount)} />
          ))}
          <Row left="Kassada bo'lishi kerak" right={formatNumber(shift.expectedCash ?? r.expectedCash)} bold />
          {shift.countedCash !== null && <Row left="Sanaldi" right={formatNumber(shift.countedCash)} />}
          {shift.difference ? <Row left={shift.difference < 0 ? "Kamomad" : "Ortiqcha"} right={formatNumber(Math.abs(shift.difference))} bold /> : null}
          {r.fiscalPending && r.fiscalPending.count > 0 && <Row left={`ERA'da urilmagan (${r.fiscalPending.count} chek)`} right={formatNumber(r.fiscalPending.total)} bold />}
          {mode === "full" && (
            <>
              <Line />
              {productList}
            </>
          )}
        </>
      )}
      <div style={{ height: 12 }} />
    </div>
  );
}

/** Bir nechta chek ketma-ket (bitta lentada), orasida kesish chizig'i. */
export function ReceiptsBatch({ sales, settings }: { sales: Sale[]; settings: Settings | null }) {
  return (
    <div>
      {sales.map((s, i) => (
        <div key={s.id}>
          <SaleReceipt sale={s} settings={settings} copy />
          {i < sales.length - 1 && <div style={{ textAlign: "center", margin: "6px 0 10px" }}>- - - - - ✂ - - - - -</div>}
        </div>
      ))}
    </div>
  );
}

export const paymentSummary = (s: Sale) =>
  (["paidCash", "paidCard", "paidTransfer", "paidCredit"] as const)
    .filter((k) => s[k] > 0)
    .map((k) => methodLabel[{ paidCash: "cash", paidCard: "card", paidTransfer: "transfer", paidCredit: "credit" }[k]])
    .join(" + ") || "—";
