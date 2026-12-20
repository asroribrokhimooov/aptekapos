import type { AcquiringPart, Settings } from "@/lib/api";
import { formatPrice } from "@/lib/utils";

export type AcquiringRates = Pick<Settings["acquiring"], "cardFee" | "transferFee">;

// Serverdagi percent() kabi o‘nli kasrni aniq saqlab, yarim so‘mni yuqoriga yaxlitlaymiz.
function commission(amount: number, rate: number) {
  const [decimal, exponent = "0"] = rate.toString().split("e");
  const [whole, fraction = ""] = decimal.split(".");
  const denominator = BigInt(10) ** BigInt(2 + fraction.length - Number(exponent));
  return Number((BigInt(amount) * BigInt(whole + fraction) + denominator / BigInt(2)) / denominator);
}

export function quoteAcquiring(card: number, transfer: number, rates: AcquiringRates): AcquiringPart[] {
  return (["card", "transfer"] as const).flatMap((method) => {
    const amount = method === "card" ? card : transfer;
    const rate = method === "card" ? rates.cardFee : rates.transferFee;
    if (amount <= 0 || !Number.isSafeInteger(amount)) return [];
    return [{ method, amount, rate, fee: commission(amount, rate) }];
  });
}

export function AcquiringSummary({ rows, receipt }: { rows?: AcquiringPart[] | null; receipt?: boolean }) {
  if (!rows?.some((row) => row.rate > 0)) return null;
  const fee = rows.reduce((sum, row) => sum + row.fee, 0);
  const net = rows.reduce((sum, row) => sum + row.amount, 0) - fee;
  return (
    <section aria-live="polite" className="mt-4 space-y-2 rounded-2xl border border-line p-4 text-[14px] leading-relaxed tabular-nums">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="font-medium">Bank komissiyasi</span>
        <strong className="wrap-anywhere text-[17px]">{formatPrice(fee)}</strong>
      </div>
      {rows.map((row) => (
        <div key={row.method} className="flex flex-wrap justify-between gap-x-3 text-muted">
          <span>{row.method === "card" ? "Karta" : "Click / Payme"} · {row.rate}%</span>
          <span className="wrap-anywhere">{formatPrice(row.fee)}</span>
        </div>
      ))}
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-t border-line pt-2">
        <span>{receipt ? "Sotuvda hisoblangan sof tushum" : "Bankka tushishi kutiladi"}</span>
        <strong className="wrap-anywhere text-[17px]">{formatPrice(net)}</strong>
      </div>
      <p className="text-[13px] text-muted">Faqat karta va o‘tkazma uchun. Komissiyani apteka to‘laydi.</p>
    </section>
  );
}
