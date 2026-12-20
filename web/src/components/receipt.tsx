"use client";

import { customerFee } from "@/components/acquiring";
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
  <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", columnGap: 8, fontWeight: bold ? 700 : 400 }}>
    <span style={{ overflowWrap: "anywhere" }}>{left}</span>
    <span style={{ marginLeft: "auto", textAlign: "right", overflowWrap: "anywhere" }}>{right}</span>
  </div>
);

const Line = () => <div style={{ borderTop: "1px dashed #000", margin: "4px 0" }} />;
/** Namunadagi chek uslubi: guruhlar orasida nuqtali ajratgich, keng oraliq. */
const Dots = () => <div style={{ borderTop: "1px dotted #000", margin: "7px 0" }} />;

export function SaleReceipt({ sale, settings, copy }: { sale: Sale; settings: Settings | null; copy?: boolean }) {
  const ph = settings?.pharmacy;
  const status = receiptStatus(sale);
  const fee = customerFee(sale.acquiring);
  const paid = [
    sale.receivedCash > 0 && (["Naqd", sale.receivedCash] as const),
    sale.paidCard > 0 && (["Karta", sale.paidCard] as const),
    sale.paidTransfer > 0 && (["O'tkazma", sale.paidTransfer] as const),
    sale.paidCredit > 0 && (["Nasiya", sale.paidCredit] as const),
  ].filter(Boolean) as (readonly [string, number])[];
  return (
    <div style={{ letterSpacing: "0.02em" }}>
      {copy && <div style={{ textAlign: "center", fontSize: "0.9em" }}>— NUSXA —</div>}
      {status && <div style={{ textAlign: "center", fontWeight: 700, textTransform: "uppercase" }}>{status}</div>}
      <div style={{ textAlign: "center", fontWeight: 700, fontSize: "1.3em", letterSpacing: "0.06em", textTransform: "uppercase", marginTop: 2 }}>{ph?.name || "Veterinariya aptekasi"}</div>
      <div style={{ textAlign: "center", fontSize: "0.92em", marginTop: 2 }}>
        {[ph?.address, `#${sale.number}`].filter(Boolean).join(", ")}
      </div>
      {(ph?.legalName || ph?.inn || ph?.phone) && (
        <div style={{ textAlign: "center", fontSize: "0.85em" }}>{[ph?.legalName, ph?.inn && `STIR ${ph.inn}`, ph?.phone].filter(Boolean).join(" · ")}</div>
      )}
      <div style={{ height: 10 }} />
      {sale.lines.map((l) => (
        <div key={l.id} style={{ marginBottom: 4 }}>
          <Row left={l.name} right={formatNumber(l.total - (l.feeShare || 0))} />
          {(l.qty !== 1 || l.discount > 0) && (
            <div style={{ fontSize: "0.85em", paddingLeft: 8 }}>
              {l.qty} {l.unitName} × {formatNumber(l.price)}
              {l.discount > 0 ? `, chegirma −${formatNumber(l.discount)}` : ""}
            </div>
          )}
          {l.vatRate > 0 && <div style={{ fontSize: "0.85em", paddingLeft: 8 }}>{`QQS ${l.vatRate}%: ${formatNumber(l.vat)}`}</div>}
          {l.withdrawal && <div style={{ fontSize: "0.85em", paddingLeft: 8 }}>{`Karantin: ${l.withdrawal}`}</div>}
          {/* Markirovka: GTIN + seriya raqami (01…21…) — aylanmadan chiqarilgan qadoqni aniqlash uchun */}
          {l.markingCodes?.map((c) => (
            <div key={c} style={{ fontSize: "0.8em", paddingLeft: 8, wordBreak: "break-all" }}>{`KM ${c.slice(0, 31)}`}</div>
          ))}
        </div>
      ))}
      {sale.prescription && <div style={{ fontSize: "0.9em" }}>{`Retsept: ${[sale.prescription.number && `№ ${sale.prescription.number}`, sale.prescription.vet].filter(Boolean).join(", ")}`}</div>}
      <Dots />
      {sale.discount > 0 && <Row left="Chegirma" right={`−${formatNumber(sale.discount)}`} />}
      {fee > 0 && <Row left="Mijoz komissiyasi" right={`+${formatNumber(fee)}`} />}
      {sale.vatTotal > 0 && <Row left="shu jumladan QQS" right={formatNumber(sale.vatTotal)} />}
      {paid.map(([k, v]) => (
        <Row key={k} left={k} right={formatNumber(v)} />
      ))}
      {sale.change > 0 && <Row left="Qaytim" right={formatNumber(sale.change)} />}
      {sale.paidCredit > 0 && sale.customerDebt !== null && <Row left="Umumiy qarzingiz" right={formatNumber(sale.customerDebt)} />}
      <div style={{ height: 8 }} />
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "flex-end", columnGap: 14, fontWeight: 700, fontSize: "1.2em" }}>
        <span>{status ? "Dastlabki jami" : "Jami"}</span>
        <span>{formatNumber(sale.total)} so&apos;m</span>
      </div>
      {status && (
        <>
          <Row left={sale.status === "void" ? "Bekor qilingan" : "Qaytarilgan"} right={formatNumber(sale.returnedTotal)} />
          <Row left="Sof savdo" right={formatNumber(sale.total - sale.returnedTotal) + " soʻm"} bold />
        </>
      )}
      {sale.acquiring?.some((row) => row.rate > 0) && (
        <div style={{ fontSize: "0.9em", overflowWrap: "anywhere" }}>
          <Dots />
          <div>Bank komissiyasi · {sale.acquiring.some((r) => r.payer === "customer") ? "mijoz hisobidan (jamiga kiritilgan)" : "apteka hisobidan"}</div>
          {sale.acquiring.map((row) => (
            <Row key={row.method} left={(row.method === "card" ? "Karta " : "Click/Payme ") + row.rate + "%"} right={formatNumber(row.fee)} />
          ))}
          {sale.acquiring.length > 1 && (
            <Row left="Jami komissiya" right={formatNumber(sale.acquiring.reduce((n, row) => n + row.fee, 0))} />
          )}
          <Row left={status ? "Sotuv paytidagi bank tushumi (taxmin)" : "Kutilgan bank tushumi"} right={formatNumber(sale.acquiring.reduce((n, row) => n + row.amount - row.fee, 0))} />
        </div>
      )}
      <Dots />
      <div style={{ textAlign: "center", fontSize: "0.85em" }}>
        {formatDateTime(sale.createdAt)}
        {sale.cashier ? ` · ${sale.cashier}` : ""}
      </div>
      {sale.customer && <div style={{ textAlign: "center", fontSize: "0.85em" }}>Mijoz: {sale.customer}</div>}
      {sale.fiscal.number && <div style={{ textAlign: "center", fontSize: "0.85em" }}>Fiskal chek: {sale.fiscal.number}</div>}
      {ph?.receiptHeader && <div style={{ textAlign: "center", marginTop: 6 }}>{ph.receiptHeader}</div>}
      {ph?.receiptFooter && <div style={{ textAlign: "center", marginTop: 2 }}>{ph.receiptFooter}</div>}
      <div style={{ height: 14 }} />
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

export const receiptStatus = (s: Sale) => {
  if (s.status === "void") return "Bekor qilingan";
  if (s.status === "returned") return "Toʻliq qaytarilgan";
  if (s.status === "partial_return") return "Qisman qaytarilgan";
  return "";
};

export const paymentSummary = (s: Sale) =>
  (["paidCash", "paidCard", "paidTransfer", "paidCredit"] as const)
    .filter((k) => s[k] > 0)
    .map((k) => methodLabel[{ paidCash: "cash", paidCard: "card", paidTransfer: "transfer", paidCredit: "credit" }[k]])
    .join(" + ") || "—";
