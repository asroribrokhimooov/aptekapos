"use client";

import { useSearchParams } from "next/navigation";
import { Suspense,useEffect, useState } from "react";
import { Ban, CheckCircle2, Plus, Trash2 } from "lucide-react";
import { api, type Category, type Product, type Supplier } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, daysAgo, formatDate, formatDateTime, formatNumber, formatPrice, isoDate } from "@/lib/utils";
import { DocActions } from "@/components/doc-print";
import { Badge, Button, Card, Confirm, DateInput, DateRange, Empty, ErrorNote, Field, Input, Loading, Modal, MoneyInput, PageHeader, Pager, type Range, Segmented, Table, Td, Th, useToast } from "@/components/ui";
import { ProductSearch } from "@/components/pickers";
import { QuickProduct } from "@/components/product-tools";

type PLine = { id?: number; productId: number; product: string; baseUnit: string; unitName: string; factor: number; qty: number; cost: number; vatRate: number; total: number; batchNo: string; expiry: string | null; salePrice: number | null };
type Purchase = {
  id: number;
  number: string;
  kind: "purchase" | "opening";
  status: "draft" | "posted" | "cancelled";
  supplierId: number | null;
  supplier: string | null;
  docNumber: string;
  docDate: string | null;
  total: number;
  vatTotal: number;
  note: string;
  linesCount: number;
  createdAt: string;
  postedAt: string | null;
  esfNumber: string;
  esfDate: string | null;
  esfStatus: EsfStatus;
  esfLabel: string;
  lines?: PLine[];
};
type EsfStatus = "none" | "pending" | "confirmed" | "rejected";
const esfTone = { none: "warn", pending: "warn", confirmed: "ok", rejected: "bad" } as const;

const statusLabel = { draft: "Qoralama", posted: "Omborga oʻtkazilgan", cancelled: "Bekor qilingan" } as const;
const statusTone = { draft: "warn", posted: "ok", cancelled: "bad" } as const;

export default function PurchasesPage() {
  return <Suspense><PurchasesPanel /></Suspense>;
}
function PurchasesPanel() {
  const params = useSearchParams();
  const { can } = useSession();
  const [range, setRange] = useState<Range>({ from: daysAgo(29), to: isoDate() });
  const [status, setStatus] = useState("");
  const [supplierId, setSupplierId] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | "new" | null>(Number(params.get("draft")) || null);
  const suppliers = useData(() => api.get<Supplier[]>("/api/suppliers"), []);
  const list = useData(() => api.get<{ total: number; items: Purchase[] }>("/api/purchases", { from: range.from, to: range.to, status, supplierId, page }), [range.from, range.to, status, supplierId, page]);

  return (
    <>
      <PageHeader
        title="Kirimlar"
        description="Yetkazib beruvchidan tovar qabul qilish: partiya, muddat, tannarx"
        actions={
          <>
            <DocActions
              disabled={!list.data?.total}
              build={async () => {
                const all: Purchase[] = [];
                for (let pg = 1; pg <= 50; pg++) {
                  const r = await api.get<{ total: number; items: Purchase[] }>("/api/purchases", { from: range.from, to: range.to, status, supplierId, page: pg, size: 200, lines: true });
                  all.push(...r.items);
                  if (all.length >= r.total || !r.items.length) break;
                }
                const posted = all.filter((x) => x.status === "posted");
                return {
                  title: "Kirimlar tarixi",
                  filename: "kirimlar",
                  subtitle: `Davr: ${formatDate(range.from)} — ${formatDate(range.to)}`,
                  stats: [
                    { label: "Kirimlar soni", value: all.length, kind: "int" },
                    { label: "Omborga oʻtkazilgan summa", value: posted.reduce((a, x) => a + x.total, 0) },
                    { label: "shu jumladan QQS", value: posted.reduce((a, x) => a + x.vatTotal, 0) },
                  ],
                  tables: [
                    {
                      title: "Kirimlar",
                      columns: [{ name: "Raqam" }, { name: "Sana", kind: "date" }, { name: "Yetkazib beruvchi" }, { name: "Hujjat" }, { name: "Holat" }, { name: "Qator", kind: "int" }, { name: "Summa", kind: "money" }],
                      rows: all.map((x) => [x.number, x.postedAt ?? x.createdAt, x.kind === "opening" ? "Boshlangʻich qoldiq" : (x.supplier ?? ""), [x.docNumber, x.docDate && formatDate(x.docDate)].filter(Boolean).join(" · "), statusLabel[x.status], x.linesCount, x.total]),
                      totals: ["O‘tkazilgan", null, null, null, null, posted.reduce((a, x) => a + x.linesCount, 0), posted.reduce((a, x) => a + x.total, 0)],
                    },
                    {
                      title: "Kirim qilingan tovarlar",
                      columns: [{ name: "Kirim" }, { name: "Tovar" }, { name: "Miqdor", kind: "num" }, { name: "Birlik" }, { name: "Narx", kind: "money" }, { name: "Muddati", kind: "date" }, { name: "Summa", kind: "money" }],
                      rows: posted.flatMap((x) => (x.lines ?? []).map((l) => [x.number, l.product, l.qty, l.unitName, l.cost, l.expiry, l.total])),
                    },
                  ],
                };
              }}
            />
            {can("stock-write") && (
              <Button onClick={() => setOpen("new")}>
                <Plus /> Yangi kirim
              </Button>
            )}
          </>
        }
      />
      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <DateRange value={range} onChange={(r) => (setRange(r), setPage(1))} />
          <select value={supplierId} onChange={(e) => (setSupplierId(e.target.value), setPage(1))} className="neu-inset h-10 rounded-full px-4 text-[13px]" aria-label="Yetkazib beruvchi">
            <option value="">Barcha yetkazib beruvchilar</option>
            {suppliers.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <Segmented
            label="Holat"
            value={status}
            onChange={(v) => (setStatus(v), setPage(1))}
            options={[
              { value: "", label: "Hammasi" },
              { value: "draft", label: "Qoralama" },
              { value: "posted", label: "Oʻtkazilgan" },
              { value: "cancelled", label: "Bekor" },
            ]}
          />
        </div>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.items.length ? (
          <Empty>Bu davrda kirim yoʻq</Empty>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Raqam</Th>
                  <Th>Sana</Th>
                  <Th>Yetkazib beruvchi</Th>
                  <Th>Hujjat</Th>
                  <Th right>Qator</Th>
                  <Th right>Summa</Th>
                  <Th>Holat</Th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((p) => (
                  <tr key={p.id} onClick={() => setOpen(p.id)} className="cursor-pointer hover:bg-sunken/60">
                    <Td className="text-price font-medium"><button type="button" className="row-action">{p.number}</button></Td>
                    <Td className="whitespace-nowrap text-muted">{formatDateTime(p.postedAt ?? p.createdAt)}</Td>
                    <Td>{p.kind === "opening" ? <span className="text-muted">Boshlangʻich qoldiq</span> : (p.supplier ?? "—")}</Td>
                    <Td className="text-muted">{[p.docNumber, formatDate(p.docDate)].filter((x) => x && x !== "—").join(" · ") || "—"}</Td>
                    <Td right>{p.linesCount}</Td>
                    <Td right>{formatNumber(p.total)}</Td>
                    <Td>
                      <span className="flex flex-wrap gap-1">
                        <Badge tone={statusTone[p.status]}>{statusLabel[p.status]}</Badge>
                        {p.status === "posted" && p.vatTotal > 0 && p.esfStatus !== "confirmed" && <Badge tone={esfTone[p.esfStatus]}>ESF: {p.esfLabel.toLowerCase()}</Badge>}
                      </span>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager page={page} size={50} total={list.data.total} onPage={setPage} />
          </>
        )}
      </Card>
      {open && (
        <PurchaseEditor
          id={open === "new" ? null : open}
          suppliers={suppliers.data ?? []}
          canWrite={can("stock-write")}
          onClose={() => setOpen(null)}
          onChanged={() => list.reload()}
          onSuppliersChanged={suppliers.reload}
        />
      )}
    </>
  );
}

type Draft = { supplierId: number | null; kind: "purchase" | "opening"; docNumber: string; docDate: string; note: string; lines: (PLine & { unitId: number; units: Product["units"] })[] };

function PurchaseEditor({ id, suppliers, canWrite, onClose, onChanged, onSuppliersChanged }: { id: number | null; suppliers: Supplier[]; canWrite: boolean; onClose: () => void; onChanged: () => void; onSuppliersChanged: () => void }) {
  const toast = useToast();
  const { settings } = useSession();
  const [pid, setPid] = useState<number | null>(id);
  const doc = useData(() => (pid ? api.get<Purchase>(`/api/purchases/${pid}`) : Promise.resolve(null)), [pid]);
  const [draft, setDraft] = useState<Draft | null>(id ? null : { supplierId: null, kind: "purchase", docNumber: "", docDate: isoDate(), note: "", lines: [] });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [posting, setPosting] = useState(false);
  const [cancel, setCancel] = useState(false);
  const [del, setDel] = useState(false);
  const [newSupplier, setNewSupplier] = useState(false);
  const [newProduct, setNewProduct] = useState(false);
  const categories = useData(() => (newProduct ? api.get<Category[]>("/api/categories") : Promise.resolve(null)), [newProduct]);

  const p = doc.data;
  const editable = canWrite && (!p || p.status === "draft");

  // Qoralamani tahrirlash uchun mahsulot birliklarini yuklab olamiz
  const startEdit = async () => {
    if (!p) return;
    const products = await Promise.all([...new Set(p.lines?.map((l) => l.productId))].map((x) => api.get<Product>(`/api/products/${x}`)));
    const byId = new Map(products.map((x) => [x.id, x]));
    setDraft({
      supplierId: p.supplierId,
      kind: p.kind,
      docNumber: p.docNumber,
      docDate: p.docDate ?? isoDate(),
      note: p.note,
      lines: (p.lines ?? []).map((l) => {
        const prod = byId.get(l.productId)!;
        // Birlik nomi o'zgargan bo'lsa — koeffitsiyent bo'yicha; boshqa koeffitsiyentga jimgina o'tib ketilmasin (miqdor buziladi)
        const unit = prod.units.find((u) => u.name === l.unitName && u.factor === l.factor) ?? prod.units.find((u) => u.factor === l.factor);
        if (!unit) throw new Error(`«${prod.name}»: «${l.unitName}» birligi (×${l.factor}) endi yoʻq — tovar kartasida birlikni tiklang`);
        return { ...l, unitId: unit.id, units: prod.units };
      }),
    });
  };

  const needsDraft = Boolean(p && p.status === "draft" && canWrite && !draft);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (needsDraft) startEdit().catch((e) => setError((e as Error).message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [needsDraft, p?.id]);

  const addProduct = (prod: Product) => {
    const unit = [...prod.units].sort((a, b) => b.factor - a.factor)[0];
    const lastCost = prod.lastCost ? Math.round(prod.lastCost * unit.factor) : 0;
    setDraft(
      (draft) =>
        draft && {
          ...draft,
          lines: [
            ...draft.lines,
            {
              productId: prod.id,
              product: prod.name,
              baseUnit: prod.baseUnit,
              unitName: unit.name,
              factor: unit.factor,
              unitId: unit.id,
              units: prod.units,
              qty: 1,
              cost: lastCost,
              vatRate: prod.vatRate,
              total: lastCost,
              batchNo: "",
              expiry: null,
              salePrice: null,
            },
          ],
        },
    );
  };

  const setLine = (i: number, patch: Partial<Draft["lines"][number]>) => draft && setDraft({ ...draft, lines: draft.lines.map((l, j) => (j === i ? { ...l, ...patch } : l)) });
  const total = draft ? draft.lines.reduce((a, l) => a + l.qty * l.cost, 0) : (p?.total ?? 0);

  const save = async () => {
    if (!draft) return null;
    setBusy(true);
    setError(null);
    try {
      const body = {
        supplierId: draft.supplierId,
        kind: draft.kind,
        docNumber: draft.docNumber,
        docDate: draft.docDate || null,
        note: draft.note,
        lines: draft.lines.map((l) => ({ productId: l.productId, unitId: l.unitId, qty: l.qty, cost: l.cost, vatRate: l.vatRate, batchNo: l.batchNo, expiry: l.expiry || null, salePrice: l.salePrice })),
      };
      const saved = pid ? await api.put<Purchase>(`/api/purchases/${pid}`, body) : await api.post<Purchase>("/api/purchases", body);
      setPid(saved.id);
      onChanged();
      return saved;
    } catch (e) {
      setError((e as Error).message);
      return null;
    } finally {
      setBusy(false);
    }
  };

  const missingExpiry = draft?.lines.some((l) => !l.expiry);

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={p ? `Kirim ${p.number}` : "Yangi kirim"}
      footer={
        <>
          {p?.status === "draft" && canWrite && (
            <Button variant="danger" className="mr-auto" onClick={() => setDel(true)}>
              <Trash2 /> Oʻchirish
            </Button>
          )}
          {p?.status === "posted" && canWrite && (
            <Button variant="danger" className="mr-auto" onClick={() => setCancel(true)}>
              <Ban /> Bekor qilish
            </Button>
          )}
          {p && p.status !== "draft" && (
            <span className={cn("flex gap-2", !canWrite && "mr-auto")}>
              <DocActions
                build={() => ({
                  title: `Kirim ${p.number}`,
                  filename: `kirim-${p.number}`,
                  subtitle: `${formatDateTime(p.postedAt ?? p.createdAt)} · ${statusLabel[p.status]}`,
                  statsTitle: "Hujjat",
                  stats: [
                    { label: "Yetkazib beruvchi", value: p.kind === "opening" ? "Boshlangʻich qoldiq" : (p.supplier ?? "—"), kind: "text" },
                    { label: "Hujjat raqami / sanasi", value: [p.docNumber, p.docDate && formatDate(p.docDate)].filter(Boolean).join(" · ") || "—", kind: "text" },
                    { label: "Summa", value: p.total },
                    { label: "shu jumladan QQS", value: p.vatTotal },
                    ...(p.note ? [{ label: "Izoh", value: p.note, kind: "text" as const }] : []),
                  ],
                  tables: [
                    {
                      title: "Tovarlar",
                      columns: [{ name: "Tovar" }, { name: "Partiya" }, { name: "Muddati", kind: "date" }, { name: "Miqdor", kind: "num" }, { name: "Birlik" }, { name: "Narx", kind: "money" }, { name: "Summa", kind: "money" }],
                      rows: (p.lines ?? []).map((l) => [l.product, l.batchNo, l.expiry, l.qty, l.unitName, l.cost, l.total]),
                      totals: ["Jami", null, null, null, null, null, p.total],
                    },
                  ],
                })}
              />
            </span>
          )}
          {editable && draft && (
            <>
              <Button
                variant="soft"
                busy={busy}
                disabled={!draft.lines.length}
                onClick={async () => {
                  if (await save()) toast("Qoralama saqlandi");
                }}
              >
                Qoralama saqlash
              </Button>
              <Button
                disabled={!draft.lines.length || (draft.kind === "purchase" && !draft.supplierId)}
                onClick={async () => {
                  if (await save()) setPosting(true);
                }}
              >
                <CheckCircle2 /> Omborga oʻtkazish
              </Button>
            </>
          )}
        </>
      }
    >
      {pid && doc.loading && !p ? (
        <Loading />
      ) : draft && editable ? (
        <>
          <div className="grid gap-3 md:grid-cols-4">
            <Field label="Turi">
              <Segmented
                label="Turi"
                value={draft.kind}
                onChange={(v) => setDraft({ ...draft, kind: v })}
                options={[
                  { value: "purchase", label: "Xarid" },
                  { value: "opening", label: "Boshlangʻich" },
                ]}
              />
            </Field>
            {draft.kind === "purchase" && (
              <Field label="Yetkazib beruvchi">
                <div className="flex gap-1.5">
                  <select value={draft.supplierId ?? ""} onChange={(e) => setDraft({ ...draft, supplierId: Number(e.target.value) || null })} className="neu-inset h-12 w-full min-w-0 rounded-2xl px-4 text-[15px]">
                    <option value="">Tanlang</option>
                    {suppliers
                      .filter((s) => s.isActive)
                      .map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.name}
                        </option>
                      ))}
                  </select>
                  <button type="button" onClick={() => setNewSupplier(true)} aria-label="Yangi yetkazib beruvchi" className="neu-press grid size-12 shrink-0 cursor-pointer place-items-center rounded-2xl">
                    <Plus className="size-4" />
                  </button>
                </div>
              </Field>
            )}
            <Field label="Hujjat (faktura) raqami">
              <Input value={draft.docNumber} onChange={(e) => setDraft({ ...draft, docNumber: e.target.value })} />
            </Field>
            <Field label="Hujjat sanasi">
              <DateInput value={draft.docDate} onChange={(v) => setDraft({ ...draft, docDate: v })} />
            </Field>
          </div>
          <div className="mt-4">
            <div className="flex gap-2">
              <div className="min-w-0 flex-1">
                <ProductSearch onPick={addProduct} placeholder="Tovarni qoʻshish: nom yoki shtrix-kodni skanerlang" autoFocus />
              </div>
              <Button variant="soft" className="h-12 shrink-0" onClick={() => setNewProduct(true)}>
                <Plus /> <span className="max-sm:sr-only">Yangi tovar</span>
              </Button>
            </div>
          </div>
          {draft.lines.length === 0 ? (
            <div className="mt-4">
              <Empty>Tovar qoʻshing. Roʻyxatda yoʻq boʻlsa — «Yangi tovar» tugmasi bilan shu yerda yarating.</Empty>
            </div>
          ) : (
            <Table className="mt-4">
              <thead>
                <tr>
                  <Th>Tovar</Th>
                  <Th>Birlik</Th>
                  <Th right>Miqdor</Th>
                  <Th right>Kirim narxi (1 birlik)</Th>
                  <Th>Partiya</Th>
                  <Th>Muddati</Th>
                  <Th right>Yangi sotuv narxi</Th>
                  <Th right>Summa</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {draft.lines.map((l, i) => {
                  const markup = settings?.stock.defaultMarkupPct ?? 0;
                  const round = settings?.stock.priceRound || 100;
                  const suggested = l.cost ? Math.ceil((l.cost * (100 + markup)) / (100 * round)) * round : 0;
                  return (
                    <tr key={i}>
                      <Td className="min-w-44 font-medium">{l.product}</Td>
                      <Td>
                        <select
                          value={l.unitId}
                          onChange={(e) => {
                            const u = l.units.find((x) => x.id === Number(e.target.value))!;
                            setLine(i, { unitId: u.id, unitName: u.name, factor: u.factor });
                          }}
                          className="neu-inset h-10 rounded-full px-3 text-[13px]"
                        >
                          {l.units.map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.name}
                              {u.factor > 1 ? ` (${u.factor})` : ""}
                            </option>
                          ))}
                        </select>
                      </Td>
                      <Td right>
                        <Input aria-label="Miqdor" inputMode="numeric" value={l.qty} onFocus={(e) => e.target.select()} onChange={(e) => setLine(i, { qty: Math.max(1, Number(e.target.value.replace(/\D/g, "")) || 1) })} className="text-price h-10 w-20 text-right" />
                      </Td>
                      <Td right>
                        <MoneyInput aria-label="Tan narxi" value={l.cost} onValue={(v) => setLine(i, { cost: v })} className="h-10 w-32 text-right" />
                      </Td>
                      <Td>
                        <Input aria-label="Partiya raqami" value={l.batchNo} onChange={(e) => setLine(i, { batchNo: e.target.value })} className="h-10 w-28" />
                      </Td>
                      <Td>
                        <DateInput value={l.expiry ?? ""} onChange={(v) => setLine(i, { expiry: v || null })} className="w-40" inputClassName={`h-10 ${!l.expiry ? "outline-1 outline-brass" : ""}`} aria-label="Yaroqlilik muddati" />
                      </Td>
                      <Td right>
                        <MoneyInput aria-label="Sotuv narxi" value={l.salePrice ?? 0} onValue={(v) => setLine(i, { salePrice: v || null })} placeholder={suggested ? formatNumber(suggested) : "oʻzgarmaydi"} className="h-10 w-32 text-right" />
                        {suggested > 0 && !l.salePrice && (
                          <button type="button" onClick={() => setLine(i, { salePrice: suggested })} className="mt-1 block w-full cursor-pointer text-right text-[11.5px] text-muted underline decoration-dotted">
                            +{markup}% = {formatNumber(suggested)}
                          </button>
                        )}
                      </Td>
                      <Td right>{formatNumber(l.qty * l.cost)}</Td>
                      <Td>
                        <button type="button" aria-label="Oʻchirish" onClick={() => setDraft({ ...draft, lines: draft.lines.filter((_, j) => j !== i) })} className="grid size-9 cursor-pointer place-items-center rounded-full text-muted hover:text-sale">
                          <Trash2 className="size-4" />
                        </button>
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          )}
          <div className="mt-4 flex flex-wrap items-end justify-between gap-4">
            <Field label="Izoh" className="min-w-64 flex-1">
              <Input value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
            </Field>
            <div className="text-right">
              <p className="text-[13px] text-muted">Jami</p>
              <p className="text-price text-display text-[28px]">{formatPrice(total)}</p>
            </div>
          </div>
          {missingExpiry && draft.lines.length > 0 && <p className="mt-2 text-[12px] text-brass">Ayrim qatorlarda yaroqlilik muddati kiritilmagan — muddat nazorati ishlamaydi.</p>}
        </>
      ) : p ? (
        <>
          <div className="flex flex-wrap items-center gap-2 text-[14px] text-muted">
            <Badge tone={statusTone[p.status]}>{statusLabel[p.status]}</Badge>
            {p.kind === "opening" ? "Boshlangʻich qoldiq" : p.supplier}
            {p.docNumber && ` · hujjat ${p.docNumber}`}
            {p.docDate && ` · ${formatDate(p.docDate)}`}
            {p.postedAt && ` · oʻtkazildi ${formatDateTime(p.postedAt)}`}
          </div>
          {p.kind === "purchase" && p.status !== "draft" && <EsfBlock p={p} canWrite={canWrite} onSaved={() => (doc.reload(), onChanged())} />}
          <Table className="mt-4">
            <thead>
              <tr>
                <Th>Tovar</Th>
                <Th right>Miqdor</Th>
                <Th right>Narx</Th>
                <Th>Partiya</Th>
                <Th>Muddati</Th>
                <Th right>Summa</Th>
              </tr>
            </thead>
            <tbody>
              {p.lines?.map((l) => (
                <tr key={l.id}>
                  <Td>{l.product}</Td>
                  <Td right>
                    {l.qty} {l.unitName}
                  </Td>
                  <Td right>{formatNumber(l.cost)}</Td>
                  <Td className="text-muted">{l.batchNo || "—"}</Td>
                  <Td>{formatDate(l.expiry)}</Td>
                  <Td right>{formatNumber(l.total)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <div className="mt-4 text-right">
            <p className="text-price text-title text-[22px]">{formatPrice(p.total)}</p>
            {p.vatTotal > 0 && <p className="text-[13px] text-muted">shu jumladan QQS {formatPrice(p.vatTotal)}</p>}
          </div>
          {p.note && <p className="mt-2 text-[13px] text-muted">{p.note}</p>}
        </>
      ) : null}
      <div className="mt-3">
        <ErrorNote message={error ?? doc.error} />
      </div>

      {posting && pid && draft && (
        <PostModal
          id={pid}
          total={total}
          opening={draft.kind === "opening"}
          supplierId={draft.supplierId}
          onClose={() => setPosting(false)}
          onPosted={() => {
            setPosting(false);
            setDraft(null);
            doc.reload();
            onChanged();
            toast("Kirim omborga oʻtkazildi");
          }}
        />
      )}
      <Confirm
        open={cancel}
        danger
        title="Kirimni bekor qilasizmi?"
        text="Tovar ombordan chiqariladi, yetkazib beruvchi qarzi va buxgalteriya yozuvlari qaytariladi. Agar partiyadan sotilgan boʻlsa — bekor qilib boʻlmaydi."
        onCancel={() => setCancel(false)}
        confirmLabel="Bekor qilish"
        onConfirm={async () => {
          try {
            await api.post(`/api/purchases/${pid}/cancel`);
            setCancel(false);
            doc.reload();
            onChanged();
          } catch (e) {
            toast((e as Error).message, "bad");
          }
        }}
      />
      <Confirm
        open={del}
        danger
        title="Qoralamani oʻchirasizmi?"
        onCancel={() => setDel(false)}
        confirmLabel="Oʻchirish"
        onConfirm={async () => {
          try {
            await api.del(`/api/purchases/${pid}`);
            onChanged();
            onClose();
          } catch (e) {
            toast((e as Error).message, "bad");
          }
        }}
      />
      {newProduct && categories.data && <QuickProduct noStock categories={categories.data} onClose={() => setNewProduct(false)} onSaved={async (prod) => addProduct(await api.get<Product>(`/api/products/${prod.id}`).catch(() => prod))} />}
      {newSupplier && (
        <SupplierQuick
          onClose={() => setNewSupplier(false)}
          onCreated={(s) => {
            onSuppliersChanged();
            if (draft) setDraft({ ...draft, supplierId: s.id });
            setNewSupplier(false);
          }}
        />
      )}
    </Modal>
  );
}

/** Elektron hisob-faktura (ESF): kirim QQS faqat tasdiqlangan ESF bo'yicha hisobga olinadi. */
function EsfBlock({ p, canWrite, onSaved }: { p: Purchase; canWrite: boolean; onSaved: () => void }) {
  const toast = useToast();
  const [number, setNumber] = useState(p.esfNumber);
  const [date, setDate] = useState(p.esfDate ?? "");
  const [status, setStatus] = useState<EsfStatus>(p.esfStatus);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      await api.patch(`/api/purchases/${p.id}/esf`, { esfNumber: number, esfDate: date || null, esfStatus: status });
      toast("ESF saqlandi", "ok");
      onSaved();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="neu-inset mt-4 rounded-2xl p-4">
      <p className="mb-2 flex flex-wrap items-center gap-2 text-[14px] font-medium">
        Elektron hisob-faktura (ESF)
        <Badge tone={esfTone[p.esfStatus]}>{p.esfLabel}</Badge>
        {p.vatTotal > 0 && <span className="text-[12.5px] font-normal text-muted">QQS {formatNumber(p.vatTotal)} soʻm — kirim QQSni hisobga olish uchun ESF tasdiqlangan boʻlishi shart</span>}
      </p>
      <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="ESF raqami (Didox / Faktura.uz)">
            <Input value={number} disabled={!canWrite} onChange={(e) => setNumber(e.target.value)} />
          </Field>
          <Field label="ESF sanasi">
            <DateInput value={date} onChange={setDate} />
          </Field>
        </div>
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <Segmented
          label="ESF holati"
          value={status}
          onChange={setStatus}
          options={[
            { value: "none", label: "Yoʻq" },
            { value: "pending", label: "Kutilmoqda" },
            { value: "confirmed", label: "Tasdiqlangan" },
            { value: "rejected", label: "Rad etilgan" },
          ]}
        />
        {canWrite && (
          <Button variant="soft" busy={busy} onClick={save}>
            ESF ni saqlash
          </Button>
        )}
      </div>
    </div>
  );
}

function PostModal({ id, total, opening, supplierId, onClose, onPosted }: { id: number; supplierId: number | null; total: number; opening: boolean; onClose: () => void; onPosted: () => void }) {
  const [paid, setPaid] = useState(0);
  const vendor = useData(() => supplierId ? api.get<Supplier>(`/api/suppliers/${supplierId}`) : Promise.resolve(null), [supplierId]);
  const remaining = (vendor.data?.debt ?? 0) + total - paid;
  const [method, setMethod] = useState("cash");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title="Omborga oʻtkazish"
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Orqaga
          </Button>
          <Button
            busy={busy}
            disabled={paid > total}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await api.post(`/api/purchases/${id}/post`, { paidNow: opening ? 0 : paid, payMethod: method });
                onPosted();
              } catch (e) {
                setError((e as Error).message);
                setBusy(false);
              }
            }}
          >
            Tasdiqlash
          </Button>
        </>
      }
    >
      <p className="text-[14px] text-muted">
        Kirim summasi: <span className="text-price text-ink">{formatPrice(total)}</span>. Tovarlar partiya va muddat bilan omborga qoʻshiladi, buxgalteriyada provodka yoziladi.
      </p>
      {!opening && (
        <div className="mt-4 flex flex-col gap-3">
          <Field label="Hozir toʻlanadigan summa" error={paid > total ? "Toʻlov kirim summasidan oshdi" : null} hint={vendor.data && paid <= total ? `Hozir ${vendor.data.debt < 0 ? "bo‘nak" : "qarz"} ${formatPrice(Math.abs(vendor.data.debt))}. O‘tkazilgach ${remaining < 0 ? "bo‘nak" : "qarz"} ${formatPrice(Math.abs(remaining))}.` : undefined}>
            <MoneyInput autoFocus value={paid} onValue={setPaid} />
          </Field>
          <ErrorNote message={vendor.error} />
          <div className="flex flex-wrap gap-2">
            {vendor.data && vendor.data.debt < 0 && <Button variant="soft" className="h-9" onClick={() => setPaid(Math.max(0, total + (vendor.data?.debt ?? 0)))}>Bo‘nakdan qolganini to‘lash</Button>}
            <Button variant="soft" className="h-9" onClick={() => setPaid(0)}>
              Hozir to‘lamaslik (0)
            </Button>
            <Button variant="soft" className="h-9" onClick={() => setPaid(total)}>
              Toʻliq toʻlash
            </Button>
          </div>
          {paid > 0 && (
            <Field label="Toʻlov usuli">
              <Segmented
                label="Usul"
                value={method}
                onChange={setMethod}
                options={[
                  { value: "cash", label: "Kassadan naqd" },
                  { value: "bank", label: "Bank" },
                  { value: "card", label: "Karta" },
                ]}
              />
            </Field>
          )}
        </div>
      )}
      <div className="mt-3">
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}

function SupplierQuick({ onClose, onCreated }: { onClose: () => void; onCreated: (s: Supplier) => void }) {
  const [f, setF] = useState({ name: "", phone: "", inn: "" });
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal
      open
      onClose={onClose}
      title="Yangi yetkazib beruvchi"
      footer={
        <Button
          disabled={!f.name.trim()}
          onClick={async () => {
            try {
              onCreated(await api.post<Supplier>("/api/suppliers", f));
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        >
          Saqlash
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Nomi">
          <Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </Field>
        <Field label="Telefon">
          <Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
        </Field>
        <Field label="STIR (INN)">
          <Input value={f.inn} onChange={(e) => setF({ ...f, inn: e.target.value })} />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
