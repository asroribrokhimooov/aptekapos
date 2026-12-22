"use client";
import { SlideConfirm } from "@/components/business-controls";

import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { batchDifference } from "@/lib/inventory-value";
import { useSession } from "@/lib/session";
import { api, type Batch, type Product, type Supplier } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { daysAgo, formatDate, formatDateTime, formatNumber, formatPrice, isoDate } from "@/lib/utils";
import { Badge, Button, Card, DateRange, Empty, ErrorNote, Field, Input, Loading, Modal, MoneyInput, PageHeader, Stat, Table, Td, Th, useToast, type Range } from "@/components/ui";
import { ProductSearch } from "@/components/pickers";

type Writeoff = {
  id: number;
  number: string;
  reason: string;
  reasonLabel: string;
  supplier: string | null;
  totalCost: number;
  supplierCredit: number | null;
  note: string;
  createdAt: string;
  lines: { product: string; baseUnit: string; batchNo: string; expiry: string | null; qty: number; cost: number }[];
};

const REASONS = [
  { value: "expired", label: "Muddati oʻtgan" },
  { value: "damaged", label: "Singan / buzilgan" },
  { value: "lost", label: "Yoʻqolgan" },
  { value: "internal", label: "Ichki ehtiyoj" },
  { value: "supplier_return", label: "Yetkazib beruvchiga qaytarish" },
  { value: "other", label: "Boshqa" },
];

export default function WriteoffsPage() {
  const { can } = useSession();
  const [range, setRange] = useState<Range>({ from: daysAgo(89), to: isoDate() });
  const [reason, setReason] = useState("");
  const [creating, setCreating] = useState(false);
  const [open, setOpen] = useState<Writeoff | null>(null);
  const list = useData(() => api.get<Writeoff[]>("/api/writeoffs", { from: range.from, to: range.to, reason }), [range.from, range.to, reason]);
  const sum = list.data?.reduce((a, w) => a + (w.reason === "supplier_return" ? 0 : w.totalCost), 0) ?? 0;
  const returned = list.data?.reduce((a, w) => a + (w.reason === "supplier_return" ? (w.supplierCredit ?? 0) : 0), 0) ?? 0;

  return (
    <>
      <PageHeader
        title="Hisobdan chiqarish"
        description="Muddati oʻtgan, singan yoki yoʻqolgan tovarlar va yetkazib beruvchiga qaytarish"
        actions={
          can("stock-write") && (
            <Button onClick={() => setCreating(true)}>
              <Plus /> Yangi akt
            </Button>
          )
        }
      />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Hisobdan chiqarilgan tannarx" value={formatPrice(sum)} tone={sum ? "bad" : undefined} />
        <Stat label="Ta’minotchi hisobidan ayrildi" value={formatPrice(returned)} />
        <Stat label="Aktlar soni" value={formatNumber(list.data?.length)} />
      </div>
      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <DateRange value={range} onChange={setRange} />
          <select value={reason} onChange={(e) => setReason(e.target.value)} className="neu-inset h-10 rounded-full px-4 text-[13px]" aria-label="Sabab">
            <option value="">Barcha sabablar</option>
            {REASONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </div>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.length ? (
          <Empty>Bu davrda akt yoʻq</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Raqam</Th>
                <Th>Sana</Th>
                <Th>Sabab</Th>
                <Th>Tovarlar</Th>
                <Th right>Tannarx</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((w) => (
                <tr key={w.id} onClick={() => setOpen(w)} className="cursor-pointer hover:bg-sunken/60">
                  <Td className="text-price font-medium"><button type="button" className="row-action">{w.number}</button></Td>
                  <Td className="whitespace-nowrap text-muted">{formatDateTime(w.createdAt)}</Td>
                  <Td>
                    <Badge tone={w.reason === "supplier_return" ? "neutral" : "bad"}>{w.reasonLabel}</Badge>
                    {w.supplier && <span className="ml-2 text-[13px] text-muted">{w.supplier}</span>}
                  </Td>
                  <Td className="max-w-80 truncate text-[13px]">{w.lines.map((l) => `${l.product} ×${l.qty}`).join(", ")}</Td>
                  <Td right>{formatNumber(w.totalCost)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      {open && (
        <Modal open onClose={() => setOpen(null)} title={`Akt ${open.number}`} wide>
          <p className="text-[14px] text-muted">
            {open.reasonLabel}
            {open.supplier && ` · ${open.supplier}`} · {formatDateTime(open.createdAt)}
          </p>
          <Table className="mt-4">
            <thead>
              <tr>
                <Th>Tovar</Th>
                <Th>Partiya</Th>
                <Th>Muddati</Th>
                <Th right>Miqdor</Th>
                <Th right>Tannarx</Th>
              </tr>
            </thead>
            <tbody>
              {open.lines.map((l, i) => (
                <tr key={i}>
                  <Td>{l.product}</Td>
                  <Td className="text-muted">{l.batchNo || "—"}</Td>
                  <Td>{formatDate(l.expiry)}</Td>
                  <Td right>
                    {l.qty} {l.baseUnit}
                  </Td>
                  <Td right>{formatNumber(Math.round(l.cost))}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          {open.supplierCredit !== null && <p className="mt-4 font-semibold">Qarzdan kamaydi yoki bo‘nakka o‘tdi · {formatPrice(open.supplierCredit)}</p>}
          {open.note && <p className="mt-3 text-[13px] text-muted">{open.note}</p>}
        </Modal>
      )}
      {creating && (
        <CreateWriteoff
          onClose={() => setCreating(false)}
          onDone={() => {
            setCreating(false);
            list.reload();
          }}
        />
      )}
    </>
  );
}

type Line = { batch: Batch; qty: number };

function CreateWriteoff({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [reason, setReason] = useState("expired");
  const [supplierId, setSupplierId] = useState<number | null>(null);
  const [amount, setAmount] = useState(0);
  const [note, setNote] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [product, setProduct] = useState<Product | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const suppliers = useData(() => api.get<Supplier[]>("/api/suppliers"), []);
  const batches = useData(() => (product ? api.get<Batch[]>("/api/batches", { productId: product.id }) : Promise.resolve([] as Batch[])), [product?.id]);
  const expired = useData(() => (reason === "expired" ? api.get<{ items: Batch[] }>("/api/stock/expiring", { expired: true }) : Promise.resolve(null)), [reason]);

  const add = (b: Batch) => !lines.some((l) => l.batch.id === b.id) && setLines([...lines, { batch: b, qty: b.qtyLeft }]);
  const lineCost = (l: Line) => -batchDifference(l.batch.qtyLeft, -l.qty, l.batch.unitCost ?? 0);
  const cost = lines.reduce((a, l) => a + lineCost(l), 0);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/writeoffs", {
        reason,
        supplierId: reason === "supplier_return" ? supplierId : null,
        amount: reason === "supplier_return" ? amount || null : null,
        note,
        lines: lines.map((l) => ({ batchId: l.batch.id, qty: l.qty })),
      });
      toast("Akt saqlandi, tovar ombordan chiqarildi");
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title="Hisobdan chiqarish akti"
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <SlideConfirm danger label={"Chiqarish · " + formatPrice(Math.round(cost))} busy={busy}
            disabled={!lines.length || (reason === "supplier_return" && !supplierId)} onConfirm={submit} />
        </>
      }
    >
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="Sabab">
          <select value={reason} onChange={(e) => setReason(e.target.value)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
            {REASONS.map((r) => (
              <option key={r.value} value={r.value}>
                {r.label}
              </option>
            ))}
          </select>
        </Field>
        {reason === "supplier_return" && (
          <>
            <Field label="Yetkazib beruvchi">
              <select value={supplierId ?? ""} onChange={(e) => setSupplierId(Number(e.target.value) || null)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
                <option value="">Tanlang</option>
                {suppliers.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Qarzdan kamayadigan summa" hint={`Bo‘sh qolsa, hisobga olingan QQS ham qo‘shiladi. Tannarx ${formatPrice(Math.round(cost))}`}>
              <MoneyInput value={amount} onValue={setAmount} />
            </Field>
          </>
        )}
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <div className="neu-inset rounded-[20px] p-4">
          <p className="mb-3 text-[14px] font-medium">Partiyani tanlang</p>
          <ProductSearch onPick={setProduct} placeholder="Tovar boʻyicha qidirish" />
          <ul className="mt-3 flex max-h-80 flex-col gap-1 overflow-y-auto">
            {(product ? batches.data : expired.data?.items)?.map((b) => (
              <li key={b.id}>
                <button type="button" onClick={() => add(b)} disabled={lines.some((l) => l.batch.id === b.id)} className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 text-left text-[13px] hover:bg-sunken disabled:opacity-40">
                  <span className="min-w-0">
                    <span className="block truncate font-medium">{b.product}</span>
                    <span className="text-muted">
                      {b.batchNo || "partiya —"} · muddat {formatDate(b.expiry)}
                    </span>
                  </span>
                  <span className="text-price shrink-0">
                    {b.qtyLeft} {b.baseUnit}
                    {b.expired && <Badge tone="bad" className="ml-2">oʻtgan</Badge>}
                  </span>
                </button>
              </li>
            ))}
            {!product && reason !== "expired" && <li className="px-3 py-4 text-[13px] text-muted">Tovarni qidiring — uning partiyalari shu yerda chiqadi.</li>}
          </ul>
        </div>
        <div>
          <p className="mb-3 text-[14px] font-medium">Chiqariladigan</p>
          {lines.length === 0 ? (
            <Empty>Hali tanlanmagan</Empty>
          ) : (
            <ul className="flex flex-col gap-1.5">
              {lines.map((l, i) => (
                <li key={l.batch.id} className="neu-inset flex items-center gap-3 rounded-2xl px-4 py-2">
                  <div className="min-w-0 flex-1 text-[13px]">
                    <p className="truncate font-medium">{l.batch.product}</p>
                    <p className="text-muted">
                      {l.batch.batchNo || "—"} · {formatDate(l.batch.expiry)} · {formatNumber(lineCost(l))} soʻm
                    </p>
                  </div>
                  <Input
                    inputMode="numeric"
                    value={l.qty}
                    onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, qty: Math.min(x.batch.qtyLeft, Math.max(1, Number(e.target.value.replace(/\D/g, "")) || 1)) } : x)))}
                    className="text-price h-10 w-20 text-right"
                    aria-label="Miqdor"
                  />
                  <span className="w-10 text-[12px] text-muted">/{l.batch.qtyLeft}</span>
                  <button type="button" aria-label="Olib tashlash" onClick={() => setLines(lines.filter((_, j) => j !== i))} className="cursor-pointer text-muted hover:text-sale">
                    <Trash2 className="size-4" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <Field label="Izoh" className="mt-4">
            <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Masalan: komissiya akti № 3" />
          </Field>
        </div>
      </div>
      <div className="mt-3">
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
