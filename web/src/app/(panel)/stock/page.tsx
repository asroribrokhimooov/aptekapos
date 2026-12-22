"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { api, type Batch, type Product } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, daysAgo, formatDate, formatDateTime, formatDecimal, formatNumber, formatPrice, isoDate } from "@/lib/utils";
import { Badge, Button, Card, DateRange, Empty, ErrorNote, ExportButton, Loading, PageHeader, Pager, Segmented, Stat, Table, Td, Th, type Range } from "@/components/ui";
import { ProductSearch } from "@/components/pickers";

type Summary = { products: number; value: number; expiredValue: number; expiringBatches: number; lowStock: number; outOfStock: number; warnDays: number };
type Reorder = { productId: number; product: string; baseUnit: string; have: number; minStock: number; soldPerDay: number; daysLeft: number | null; need: number; packName: string; packFactor: number; needPacks: number; supplier: string | null };
type Move = { id: number; createdAt: string; productId: number; product: string; baseUnit: string; kind: string; label: string; qty: number; cost: number; batchId: number | null };

type Tab = "batches" | "expiring" | "expired" | "reorder" | "moves";

export default function StockPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Stock />
    </Suspense>
  );
}

function Stock() {
  const params = useSearchParams();
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "batches");
  const summary = useData(() => api.get<Summary>("/api/stock/summary"), []);
  const s = summary.data;

  return (
    <>
      <PageHeader title="Qoldiq va muddat" description="Partiyalar boʻyicha qoldiq, yaroqlilik muddati nazorati va buyurtma roʻyxati" />
      <div className="mb-6 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Ombor qiymati (tannarx)" value={formatPrice(s?.value)} />
        <Stat label="Faol tovarlar" value={formatNumber(s?.products)} hint={`${s?.outOfStock ?? 0} tasi tugagan`} />
        <Stat label="Kam qolgan" value={formatNumber(s?.lowStock)} tone={s?.lowStock ? "warn" : undefined} />
        <Stat label={`Muddati ${s?.warnDays ?? 90} kunda tugaydi`} value={`${s?.expiringBatches ?? 0} partiya`} tone={s?.expiringBatches ? "warn" : undefined} />
        <Stat label="Muddati oʻtgan qiymat" value={formatPrice(s?.expiredValue)} tone={s?.expiredValue ? "bad" : undefined} />
      </div>
      <Segmented
        className="mb-4 ub-tabs"
        label="Boʻlim"
        value={tab}
        onChange={setTab}
        options={[
          { value: "batches", label: "Partiyalar" },
          { value: "expiring", label: "Muddati yaqin" },
          { value: "expired", label: "Muddati oʻtgan" },
          { value: "reorder", label: "Buyurtma roʻyxati" },
          { value: "moves", label: "Harakatlar" },
        ]}
      />
      {tab === "batches" && <Batches />}
      {(tab === "expiring" || tab === "expired") && <Expiring expired={tab === "expired"} warnDays={s?.warnDays ?? 90} />}
      {tab === "reorder" && <ReorderList />}
      {tab === "moves" && <Moves />}
    </>
  );
}

function Batches() {
  const [product, setProduct] = useState<Product | null>(null);
  const [all, setAll] = useState(false);
  const { data, error, loading } = useData(() => api.get<Batch[]>("/api/batches", { productId: product?.id, all }), [product?.id, all]);
  return (
    <Card>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="min-w-64 flex-1">
          <ProductSearch onPick={setProduct} placeholder="Tovar boʻyicha filtr" />
        </div>
        {product && (
          <Button variant="soft" onClick={() => setProduct(null)}>
            {product.name} ✕
          </Button>
        )}
        <Segmented
          label="Qamrov"
          value={all ? "all" : "left"}
          onChange={(v) => setAll(v === "all")}
          options={[
            { value: "left", label: "Qoldigʻi bor" },
            { value: "all", label: "Hammasi" },
          ]}
        />
      </div>
      <ErrorNote message={error} />
      {loading && !data ? <Loading /> : !data?.length ? <Empty>Partiya yoʻq</Empty> : <BatchTable rows={data} />}
    </Card>
  );
}

function BatchTable({ rows,active }: { rows: Batch[];active?:number }) {
  return (
    <Table>
      <thead>
        <tr>
          <Th>Tovar</Th>
          <Th>Partiya</Th>
          <Th>Muddati</Th>
          <Th right>Kirdi</Th>
          <Th right>Qoldiq</Th>
          <Th right>Birlik tannarxi</Th>
          <Th right>Qiymat</Th>
          <Th>Yetkazib beruvchi</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((b) => (
          <tr key={b.id} className={b.id===active?"bg-brass/10":undefined}>
            <Td className="min-w-40 font-medium">{b.product}</Td>
            <Td className="text-muted">{b.batchNo || "—"}</Td>
            <Td className="whitespace-nowrap">
              {formatDate(b.expiry)} {b.daysLeft !== null && <ExpiryBadge days={b.daysLeft} />}
            </Td>
            <Td right className="text-muted">
              {formatNumber(b.qtyIn)}
            </Td>
            <Td right>
              {formatNumber(b.qtyLeft)} <span className="text-[12px] text-muted">{b.baseUnit}</span>
            </Td>
            <Td right>{b.unitCost === null ? "—" : formatDecimal(b.unitCost)}</Td>
            <Td right>{b.value === null ? "—" : formatNumber(b.value)}</Td>
            <Td className="text-muted">{b.supplier ?? "—"}</Td>
          </tr>
        ))}
      </tbody>
    </Table>
  );
}

function ExpiryBadge({ days }: { days: number }) {
  return <Badge tone={days < 0 ? "bad" : days <= 30 ? "bad" : days <= 90 ? "warn" : "neutral"}>{days < 0 ? `${-days} kun oʻtgan` : `${days} kun`}</Badge>;
}

function Expiring({ expired, warnDays }: { expired: boolean; warnDays: number }) {
  const [days, setDays] = useState("");
  const batchId=Number(useSearchParams().get("batch"));
  const { data, error, loading } = useData(() => api.get<{ items: Batch[]; value: number }>("/api/stock/expiring", { days: days || warnDays, expired }), [days, warnDays, expired]);
  return (
    <Card
      title={expired ? "Muddati oʻtgan partiyalar" : "Muddati yaqinlashayotganlar"}
      actions={
        <>
          {!expired && (
            <Segmented
              label="Kun"
              value={days || String(warnDays)}
              onChange={setDays}
              options={Array.from(new Set(["30", "60", "90", "180",String(warnDays)])).sort((a,b)=>+a-+b).map((d) => ({ value: d, label: `${d} kun` }))}
            />
          )}
          <ExportButton path="/api/stock/expiring" params={{ days: days || warnDays, expired }} />
        </>
      }
    >
      <p className="mb-3 text-[13px] text-muted">
        Jami tannarx qiymati: <span className="text-price text-ink">{formatPrice(data?.value)}</span>
        {expired && " · Bularni «Hisobdan chiqarish» boʻlimida chiqaring yoki yetkazib beruvchiga qaytaring."}
      </p>
      <ErrorNote message={error} />
      {loading && !data ? <Loading /> : !data?.items.length ? <Empty>Hech narsa yoʻq</Empty> : <BatchTable rows={[...data.items].sort((a,b)=>Number(b.id===batchId)-Number(a.id===batchId))} active={batchId}/>}
    </Card>
  );
}

function ReorderList() {
 const selected=Number(useSearchParams().get("product"));
  const [days, setDays] = useState("30");
  const { data, error, loading } = useData(() => api.get<Reorder[]>("/api/stock/reorder", { days }), [days]);
  return (
    <Card
      title="Buyurtma roʻyxati"
      actions={
        <>
          <Segmented label="Davr" value={days} onChange={setDays} options={["14", "30", "60"].map((d) => ({ value: d, label: `${d} kunga` }))} />
          <ExportButton path="/api/stock/reorder" params={{ days }} />
        </>
      }
    >
      <p className="mb-3 text-[13px] text-muted">Minimal qoldiqdan kam yoki oxirgi {days} kunlik oʻrtacha sotuv boʻyicha {days} kunga yetmaydigan tovarlar.</p>
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : !data?.length ? (
        <Empty>Buyurtma qilish kerak boʻlgan tovar yoʻq</Empty>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Tovar</Th>
              <Th right>Qoldiq</Th>
              <Th right>Min</Th>
              <Th right>Kunlik sotuv</Th>
              <Th right>Yetadi</Th>
              <Th right>Kerak</Th>
              <Th>Yetkazib beruvchi</Th>
            </tr>
          </thead>
          <tbody>
            {[...data].sort((a,b)=>Number(b.productId===selected)-Number(a.productId===selected)).map((r) => (
              <tr key={r.productId} className={r.productId===selected?"bg-brass/10":undefined}>
                <Td className="font-medium">{r.product}</Td>
                <Td right className={cn(r.have === 0 && "text-sale")}>
                  {formatNumber(r.have)} <span className="text-[12px] text-muted">{r.baseUnit}</span>
                </Td>
                <Td right className="text-muted">
                  {r.minStock || "—"}
                </Td>
                <Td right>{r.soldPerDay || "—"}</Td>
                <Td right>{r.daysLeft !== null ? `${r.daysLeft} kun` : "—"}</Td>
                <Td right className="font-medium">
                  {r.needPacks} {r.packName}
                  {r.packFactor > 1 && <span className="block text-[12px] font-normal text-muted">{formatNumber(r.need)} {r.baseUnit}</span>}
                </Td>
                <Td className="text-muted">{r.supplier ?? "—"}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Card>
  );
}

function Moves() {
  const [range, setRange] = useState<Range>({ from: daysAgo(6), to: isoDate() });
  const [product, setProduct] = useState<Product | null>(null);
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading } = useData(
    () => api.get<{ total: number; items: Move[] }>("/api/stock/moves", { from: range.from, to: range.to, productId: product?.id, kind, page, size: 100 }),
    [range.from, range.to, product?.id, kind, page],
  );
  return (
    <Card>
      <div className="mb-4 flex flex-col gap-3">
        <DateRange value={range} onChange={(r) => (setRange(r), setPage(1))} />
        <div className="flex flex-wrap gap-3">
          <div className="min-w-64 flex-1">
            <ProductSearch onPick={(p) => (setProduct(p), setPage(1))} placeholder="Tovar boʻyicha filtr" />
          </div>
          {product && (
            <Button variant="soft" onClick={() => setProduct(null)}>
              {product.name} ✕
            </Button>
          )}
          <select value={kind} onChange={(e) => (setKind(e.target.value), setPage(1))} className="neu-inset h-12 rounded-2xl px-4 text-[14px]" aria-label="Turi">
            <option value="">Barcha harakatlar</option>
            <option value="purchase">Kirim</option>
            <option value="opening">Boshlangʻich qoldiq</option>
            <option value="sale">Sotuv</option>
            <option value="return">Mijoz qaytardi</option>
            <option value="writeoff">Hisobdan chiqarildi</option>
            <option value="supplier_return">Yetkazib beruvchiga qaytarildi</option>
            <option value="count">Inventarizatsiya</option>
          </select>
        </div>
      </div>
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : !data?.items.length ? (
        <Empty>Harakat yoʻq</Empty>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Vaqt</Th>
                <Th>Tovar</Th>
                <Th>Turi</Th>
                <Th right>Miqdor</Th>
                <Th right>Tannarx summasi</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((m) => (
                <tr key={m.id}>
                  <Td className="whitespace-nowrap text-muted">{formatDateTime(m.createdAt)}</Td>
                  <Td>{m.product}</Td>
                  <Td>{m.label}</Td>
                  <Td right className={m.qty > 0 ? "text-ok" : "text-sale"}>
                    {m.qty > 0 ? "+" : ""}
                    {formatNumber(m.qty)} <span className="text-[12px] text-muted">{m.baseUnit}</span>
                  </Td>
                  <Td right>{formatNumber(Math.abs(Math.round(m.cost)))}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
          <Pager page={page} size={100} total={data.total} onPage={setPage} />
        </>
      )}
    </Card>
  );
}
