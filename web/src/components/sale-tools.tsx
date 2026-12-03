"use client";

import { useEffect, useState } from "react";
import { Minus, Plus, RotateCcw, Search } from "lucide-react";
import { api, type Sale, type SaleReturn, type Shift } from "@/lib/api";
import { useSession } from "@/lib/session";
import { EraGuide, FiscalAttach } from "@/components/fiscal";
import { cn, formatDate, formatNumber, formatPrice, formatTime } from "@/lib/utils";
import { Badge, Button, ErrorNote, Field, Input, Modal, Segmented, useToast } from "@/components/ui";

export function ReturnModal({ open, onClose, run, onDone, initial }: { open: boolean; onClose: () => void; run: <T>(fn: (pin?: string) => Promise<T>) => Promise<T>; onDone: () => void; initial?: Sale | null }) {
  const toast = useToast();
  const [number, setNumber] = useState("");
  const [sale, setSale] = useState<Sale | null>(null);
  const [qty, setQty] = useState<Record<number, number>>({});
  const [method, setMethod] = useState("cash");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<{ ret: SaleReturn; sale: Sale } | null>(null);
  const { settings } = useSession();

  const load = (s: Sale) => {
    setSale(s);
    setQty({});
    // Nasiya qismi server tomonda avval qarzdan ayiriladi — bu yerda qolgan pul qaysi yo'l bilan qaytishi tanlanadi
    setMethod(s.paidCard && !s.paidCash && !s.paidTransfer ? "card" : s.paidTransfer && !s.paidCash && !s.paidCard ? "transfer" : "cash");
  };

  useEffect(() => {
    if (!open) return;
    /* eslint-disable react-hooks/set-state-in-effect */
    setNumber("");
    setError(null);
    setReason("");
    setBusy(false);
    setDone(null);
    if (initial) load(initial);
    else setSale(null);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [open, initial]);

  const find = async () => {
    setError(null);
    try {
      load(await api.get<Sale>(`/api/sales/by-number/${encodeURIComponent(number.trim())}`));
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const total = sale
    ? sale.lines.reduce((a, l) => {
        const q = qty[l.id] ?? 0;
        // Backend bilan bir xil: jamlangan ulush farqi (qismli qaytarishlar yig'indisi qator summasiga teng)
        return a + share(l.total, l.returnedQty + q, l.qty) - share(l.total, l.returnedQty, l.qty);
      }, 0)
    : 0;

  // Backend (ops.refund_split) bilan bir xil: nasiyaga olingan qism avval mijoz qarzidan ayiriladi
  const creditLeft = sale ? Math.max(0, sale.paidCredit - (sale.returns ?? []).reduce((a, r) => a + (r.paidCredit ?? 0), 0)) : 0;
  const fromDebt = method === "credit" ? total : Math.min(total, creditLeft, Math.max(0, sale?.customerDebt ?? 0));
  const inMoney = total - fromDebt;

  const submit = async () => {
    if (!sale) return;
    const lines = Object.entries(qty)
      .filter(([, q]) => q > 0)
      .map(([id, q]) => ({ lineId: Number(id), qty: q }));
    if (!lines.length) return setError("Qaytariladigan tovarni tanlang");
    setBusy(true);
    setError(null);
    try {
      const res = await run((pin) => api.post<{ return: SaleReturn; sale: Sale }>(`/api/pos/sales/${sale.id}/return`, { lines, method, reason, approvePin: pin }));
      const r = res.return;
      toast(r.paidCredit && r.paidCredit < r.total ? `Qaytarildi: ${formatPrice(r.total - r.paidCredit)} pul + ${formatPrice(r.paidCredit)} qarzdan` : `Qaytarildi: ${formatPrice(r.total)}`);
      onDone();
      // Asl chek fiskal bo'lsa — qaytarishni ham ERA'da urib, QR-ni biriktirish
      if (settings?.fiscal.mode !== "off" && (res.return.fiscal.status === "pending" || res.return.fiscal.status === "error")) {
        setDone({ ret: res.return, sale: res.sale });
        setBusy(false);
      } else onClose();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Tovarni qaytarish"
      wide
      busy={busy}
      footer={
        done ? (
          <Button onClick={onClose}>Tayyor</Button>
        ) : (
          sale && (
            <>
              <Button variant="soft" onClick={onClose}>
                Bekor
              </Button>
              <Button variant="danger" busy={busy} disabled={!total} onClick={submit}>
                <RotateCcw /> {formatPrice(total)} qaytarish
              </Button>
            </>
          )
        )
      }
    >
      {done && (
        <div className="flex flex-col gap-3">
          <p className="text-[14px]">
            Qaytarish {done.ret.number} saqlandi. Asl chek fiskal — endi ERA terminalida <b>«Xaridni qaytarish»</b> qiling va chiqqan chekdagi QR-kodni skanerlang.
          </p>
          <EraGuide sale={done.sale} ret={done.ret} />
          <FiscalAttach<SaleReturn> kind="return" id={done.ret.id} fiscal={done.ret.fiscal} autoFocus onDone={(r) => setDone({ ...done, ret: r })} />
        </div>
      )}
      {!sale && !done && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            find();
          }}
          className="flex gap-2"
        >
          <div className="relative flex-1">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Chek raqami" autoFocus value={number} onChange={(e) => setNumber(e.target.value)} placeholder="Chek raqami (masalan 125)" className="pl-11" />
          </div>
          <Button type="submit">Topish</Button>
        </form>
      )}
      {sale && !done && (
        <>
          <p className="text-[14px] text-muted">
            Chek № {sale.number} · {formatDate(sale.createdAt)} {formatTime(sale.createdAt)} · {formatPrice(sale.total)}
            {sale.customer ? ` · ${sale.customer}` : ""}
          </p>
          <ul className="mt-3 flex flex-col gap-1.5">
            {sale.lines.map((l) => {
              const left = l.qty - l.returnedQty;
              return (
                <li key={l.id} className="neu-inset flex items-center gap-3 rounded-2xl px-4 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[14px]">{l.name}</p>
                    <p className="text-[12px] text-muted">
                      {l.qty} {l.unitName} × {formatNumber(l.price)} = {formatNumber(l.total)}
                      {l.returnedQty > 0 && ` · ${l.returnedQty} qaytarilgan`}
                    </p>
                  </div>
                  {left > 0 ? (
                    <div className="flex items-center gap-1">
                      <button type="button" onClick={() => setQty({ ...qty, [l.id]: Math.max(0, (qty[l.id] ?? 0) - 1) })} className="neu-press grid size-9 cursor-pointer place-items-center rounded-full">
                        <Minus className="size-3.5" />
                      </button>
                      <span className="text-price w-14 text-center text-[14px]">
                        {qty[l.id] ?? 0}/{left}
                      </span>
                      <button type="button" onClick={() => setQty({ ...qty, [l.id]: Math.min(left, (qty[l.id] ?? 0) + 1) })} className="neu-press grid size-9 cursor-pointer place-items-center rounded-full">
                        <Plus className="size-3.5" />
                      </button>
                    </div>
                  ) : (
                    <Badge>qaytarilgan</Badge>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Field label="Pul qanday qaytariladi">
              <Segmented
                label="Usul"
                value={method}
                onChange={setMethod}
                options={[
                  { value: "cash", label: "Naqd" },
                  { value: "card", label: "Karta" },
                  { value: "transfer", label: "Oʻtkazma" },
                  ...(sale.customerId ? [{ value: "credit", label: "Qarzdan" }] : []),
                ]}
              />
            </Field>
            <Field label="Sabab">
              <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Masalan: xato berilgan" maxLength={300} />
            </Field>
          </div>
          {total > 0 && fromDebt > 0 && (
            <p className="mt-3 rounded-2xl bg-sunken px-4 py-3 text-[13px]">
              {inMoney > 0 ? (
                <>
                  <b>{formatPrice(fromDebt)}</b> mijoz qarzidan ayiriladi (nasiyaga olingan edi), <b>{formatPrice(inMoney)}</b> — pul bilan qaytariladi.
                </>
              ) : (
                <>
                  Butun summa (<b>{formatPrice(fromDebt)}</b>) mijoz qarzidan ayiriladi — qoʻlga pul berilmaydi.
                </>
              )}
            </p>
          )}
        </>
      )}
      <div className="mt-3">
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}


export function ShiftSummary({ shift }: { shift: Shift }) {
  const r = shift.report;
  if (!r) return null;
  const rows: [string, number][] = [
    ["Sotuv", r.salesTotal],
    ["Naqd", r.cash],
    ["Karta", r.card],
    ["Oʻtkazma", r.transfer],
    ["Nasiya", r.credit],
    ["Chegirmalar", r.discount],
    ["Qaytarishlar", r.returnsTotal],
    ["Sof savdo", r.net],
  ];
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="neu-inset rounded-2xl p-4 text-[14px]">
        <p className="mb-2 text-[12px] text-muted">{r.salesCount} chek</p>
        {rows.map(([k, v]) => (
          <div key={k} className="flex justify-between py-0.5">
            <span className="text-muted">{k}</span>
            <span className="text-price">{formatPrice(v)}</span>
          </div>
        ))}
      </div>
      <div className="neu-inset rounded-2xl p-4 text-[14px]">
        <p className="mb-2 text-[12px] text-muted">Naqd pul harakati</p>
        <div className="flex justify-between py-0.5">
          <span className="text-muted">Boshlangʻich</span>
          <span className="text-price">{formatPrice(shift.openingCash)}</span>
        </div>
        {r.cashMoves.map((m) => (
          <div key={m.kind} className="flex justify-between py-0.5">
            <span className="text-muted">{m.label}</span>
            <span className={cn("text-price", m.amount < 0 && "text-sale")}>{formatPrice(m.amount)}</span>
          </div>
        ))}
        <div className="mt-2 flex justify-between border-t border-line pt-2 font-medium">
          <span>Kassada boʻlishi kerak</span>
          <span className="text-price">{formatPrice(shift.expectedCash ?? r.expectedCash)}</span>
        </div>
        {shift.countedCash !== null && (
          <>
            <div className="flex justify-between py-0.5">
              <span className="text-muted">Sanaldi</span>
              <span className="text-price">{formatPrice(shift.countedCash)}</span>
            </div>
            {shift.difference !== null && shift.difference !== 0 && (
              <div className={cn("flex justify-between py-0.5 font-medium", shift.difference < 0 ? "text-sale" : "text-ok")}>
                <span>{shift.difference < 0 ? "Kamomad" : "Ortiqcha"}</span>
                <span className="text-price">{formatPrice(Math.abs(shift.difference))}</span>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

/** total ning part/whole ulushi, butun so'mga yaxlitlangan (backend ops._share bilan bir xil). */
function share(total: number, part: number, whole: number) {
  return whole ? Math.floor((2 * total * part + whole) / (2 * whole)) : 0;
}
