"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDate, formatNumber, formatPrice, formatShort, isoDate, monthStart } from "@/lib/utils";
import { LineChart, ShareBars } from "@/components/charts";
import { ProductAnalytics } from "@/components/analytics";
import { SECTION_TABS, SectionReport, type SectionKey } from "@/components/insights";
import { Badge, Card, DateRange, Empty, ErrorNote, ExportButton, Loading, PageHeader, Segmented, Stat, Table, Td, Th, type Range } from "@/components/ui";

type Detail = "slices" | "turnover" | "cashbook" | "debts" | "abc" | "expenses" | "dead" | "value";
type Tab = SectionKey | "analytics" | "more";

const TABS: { value: Tab; label: string }[] = [...SECTION_TABS, { value: "analytics", label: "Tovar analitikasi" }, { value: "more", label: "Batafsil jadvallar" }];

const DETAILS: { value: Detail; label: string }[] = [
  { value: "slices", label: "Savdo kesimlari" },
  { value: "turnover", label: "Tovar aylanmasi" },
  { value: "cashbook", label: "Kassa kitobi" },
  { value: "debts", label: "Qarzlar" },
  { value: "abc", label: "ABC tahlil" },
  { value: "expenses", label: "Xarajatlar" },
  { value: "dead", label: "Sotilmayotgan" },
  { value: "value", label: "Ombor qiymati" },
];

export default function ReportsPage() {
  const [tab, setTab] = useState<Tab>("sales");
  const [detail, setDetail] = useState<Detail>("slices");
  const [range, setRange] = useState<Range>({ from: monthStart(), to: isoDate() });
  const view: Tab | Detail = tab === "more" ? detail : tab;
  const dated = !["debts", "dead", "value"].includes(view);
  return (
    <>
      <PageHeader title="Hisobotlar" description="Davrlarni solishtiring va hisobotni PDF yoki Excel shaklida oling." />
      <div className="mb-5 flex flex-col gap-3">
        <select className="input-control h-11 rounded-xl px-3 font-medium md:hidden" aria-label="Hisobot" value={tab} onChange={e => setTab(e.target.value as Tab)}>
          {TABS.map(t => <option key={t.value} value={t.value}>{t.label}</option>)}
        </select>
        <Segmented className="hidden md:flex" label="Hisobot" value={tab} onChange={setTab} options={TABS} />
        {tab === "more" && <Segmented label="Jadval" value={detail} onChange={setDetail} options={DETAILS} />}
        {dated && <DateRange value={range} onChange={setRange} />}
      </div>
      <div key={view} className="animate-fade">
        {tab !== "more" && tab !== "analytics" && <SectionReport section={tab} range={range} />}
        {view === "analytics" && <ProductAnalytics range={range} />}
        {view === "slices" && <SalesReport range={range} />}
        {view === "turnover" && <Turnover range={range} />}
        {view === "cashbook" && <Cashbook range={range} />}
        {view === "debts" && <Debts />}
        {view === "abc" && <Abc range={range} />}
        {view === "expenses" && <Expenses range={range} />}
        {view === "dead" && <DeadStock />}
        {view === "value" && <StockValue />}
      </div>
    </>
  );
}

function State({ loading, error, empty, children }: { loading: boolean; error: string | null; empty: boolean; children: React.ReactNode }) {
  if (error) return <ErrorNote message={error} />;
  if (loading) return <Loading />;
  if (empty) return <Empty>Bu davrda maʼlumot yoʻq</Empty>;
  return <>{children}</>;
}

// ---------------------------------------------------------------- Savdo

type SalesRow = { key: string; count: number; qty: number; revenue: number; discount: number; returns: number; net: number; cost: number; profit: number; margin: number };

const GROUPS = [
  { value: "day", label: "Kunlar" },
  { value: "product", label: "Tovarlar" },
  { value: "category", label: "Kategoriyalar" },
  { value: "cashier", label: "Kassirlar" },
  { value: "payment", label: "Toʻlov turi" },
  { value: "customer", label: "Mijozlar" },
  { value: "hour", label: "Soatlar" },
  { value: "weekday", label: "Hafta kunlari" },
];

function SalesReport({ range }: { range: Range }) {
  const [group, setGroup] = useState("day");
  const { data, error, loading } = useData(() => api.get<{ items: SalesRow[]; totals: Omit<SalesRow, "key"> }>("/api/reports/sales", { from: range.from, to: range.to, group }), [range.from, range.to, group]);
  const t = data?.totals;
  const max = Math.max(1, ...(data?.items.map((i) => i.net) ?? [1]));
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Sotuv" value={formatPrice(t?.revenue)} />
        <Stat label="Qaytarish" value={formatPrice(t?.returns)} tone={t?.returns ? "bad" : undefined} />
        <Stat label="Sof sotuv" value={formatPrice(t?.net)} />
        <Stat label="Tannarx" value={formatPrice(t?.cost)} />
        <Stat label="Yalpi foyda" value={formatPrice(t?.profit)} hint={t?.net ? `${t.margin.toFixed(1)}% marja` : undefined} tone={t && t.profit < 0 ? "bad" : "ok"} />
      </div>
      <Card
        title={
          <Segmented label="Guruhlash" value={group} onChange={setGroup} options={GROUPS} />
        }
        actions={<ExportButton path="/api/reports/sales" params={{ from: range.from, to: range.to, group }} />}
      >
        <State loading={loading && !data} error={error} empty={!data?.items.length}>
          {group === "day" && data && data.items.length > 1 && (
            <div className="mb-6">
              <LineChart
                label="Sof sotuv va yalpi foyda"
                name="Sof sotuv"
                points={data.items.map((i) => ({ date: i.key, value: i.net, sub: `${formatNumber(i.count)} chek · marja ${i.margin.toFixed(1)}%` }))}
                second={{ label: "Yalpi foyda", points: data.items.map((i) => ({ date: i.key, value: i.profit })), color: "var(--series-3)" }}
              />
            </div>
          )}
          {(group === "hour" || group === "weekday") && data && data.items.length > 0 && (
            <div className="mb-6 flex h-44 items-end gap-1.5" role="img" aria-label="Sof sotuv taqsimoti">
              {data.items.map((i) => {
                const top = Math.max(...data.items.map((x) => x.net), 1);
                const isBest = i.net === top;
                return (
                  <div key={i.key} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1" title={`${i.key}: ${formatPrice(i.net)}, ${i.count} chek`}>
                    <span className="text-price text-[10.5px] text-muted">{i.net > 0 ? formatShort(i.net) : ""}</span>
                    <span className="bar-grow w-full rounded-t-lg" style={{ height: `${Math.max(2, (i.net / top) * 100)}%`, background: isBest ? "var(--series-1)" : "color-mix(in oklab, var(--series-1) 45%, transparent)" }} />
                    <span className="truncate text-[11px] text-muted">{i.key}</span>
                  </div>
                );
              })}
            </div>
          )}
          {(group === "payment" || group === "category" || group === "cashier") && data && (
            <div className="mb-6">
              <ShareBars rows={data.items.map((i) => ({ key: i.key, name: i.key, revenue: i.net, share: t?.net ? (i.net / t.net) * 100 : 0 }))} />
            </div>
          )}
          <Table>
            <thead>
              <tr>
                <Th>{GROUPS.find((g) => g.value === group)?.label}</Th>
                <Th right>{group === "product" || group === "category" ? "Qator" : "Chek"}</Th>
                {(group === "product" || group === "category") && <Th right>Miqdor</Th>}
                <Th right>Sotuv</Th>
                <Th right>Chegirma</Th>
                <Th right>Qaytarish</Th>
                <Th right>Sof</Th>
                <Th right>Tannarx</Th>
                <Th right>Foyda</Th>
                <Th right>Marja</Th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((i) => (
                <tr key={i.key}>
                  <Td className="relative min-w-40">
                    <span className="absolute inset-y-1.5 left-0 rounded-r-full bg-brass/10" style={{ width: `${(i.net / max) * 100}%` }} aria-hidden />
                    <span className="relative">{group === "day" ? formatDate(i.key) : i.key}</span>
                  </Td>
                  <Td right>{formatNumber(i.count)}</Td>
                  {(group === "product" || group === "category") && <Td right>{formatNumber(i.qty)}</Td>}
                  <Td right>{formatNumber(i.revenue)}</Td>
                  <Td right className="text-muted">
                    {i.discount ? formatNumber(i.discount) : "—"}
                  </Td>
                  <Td right className={i.returns ? "text-sale" : "text-muted"}>
                    {i.returns ? formatNumber(i.returns) : "—"}
                  </Td>
                  <Td right className="font-medium">
                    {formatNumber(i.net)}
                  </Td>
                  <Td right className="text-muted">
                    {formatNumber(i.cost)}
                  </Td>
                  <Td right className={i.profit < 0 ? "text-sale" : ""}>
                    {formatNumber(i.profit)}
                  </Td>
                  <Td right className="text-muted">
                    {i.margin}%
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </State>
      </Card>
    </>
  );
}

// ---------------------------------------------------------------- Tovar aylanmasi

type TurnRow = { productId: number; product: string; baseUnit: string; openingQty: number; openingCost: number; inQty: number; inCost: number; outQty: number; outCost: number; soldQty: number; soldCost: number; closingQty: number; closingCost: number };

function Turnover({ range }: { range: Range }) {
  const { data, error, loading } = useData(() => api.get<{ items: TurnRow[]; totals: Record<string, number> }>("/api/reports/stock-turnover", { from: range.from, to: range.to }), [range.from, range.to]);
  const t = data?.totals;
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Davr boshiga" value={formatPrice(t?.openingCost)} />
        <Stat label="Kirim" value={formatPrice(t?.inCost)} tone="ok" />
        <Stat label="Chiqim" value={formatPrice(t?.outCost)} tone="bad" />
        <Stat label="Davr oxiriga" value={formatPrice(t?.closingCost)} />
      </div>
      <Card title="Tovar aylanma vedomosti (tannarxda)" actions={<ExportButton path="/api/reports/stock-turnover" params={range} />}>
        <State loading={loading && !data} error={error} empty={!data?.items.length}>
          <Table>
            <thead>
              <tr>
                <Th>Tovar</Th>
                <Th right>Boshiga</Th>
                <Th right>Kirim</Th>
                <Th right>Chiqim</Th>
                <Th right>shu jumladan sotuv</Th>
                <Th right>Oxiriga</Th>
                <Th right>Oxirgi qiymat</Th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((i) => (
                <tr key={i.productId}>
                  <Td className="font-medium">
                    {i.product} <span className="text-[12px] font-normal text-muted">{i.baseUnit}</span>
                  </Td>
                  <Td right>{formatNumber(i.openingQty)}</Td>
                  <Td right className="text-ok">
                    {i.inQty ? `+${formatNumber(i.inQty)}` : "—"}
                  </Td>
                  <Td right className="text-sale">
                    {i.outQty ? `−${formatNumber(i.outQty)}` : "—"}
                  </Td>
                  <Td right className="text-muted">
                    {i.soldQty ? formatNumber(i.soldQty) : "—"}
                  </Td>
                  <Td right className="font-medium">
                    {formatNumber(i.closingQty)}
                  </Td>
                  <Td right>{formatNumber(Math.round(i.closingCost))}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </State>
      </Card>
    </>
  );
}

// ---------------------------------------------------------------- Kassa kitobi

type CashRow = { date: string; opening: number; income: number; expense: number; closing: number; byKind: Record<string, number> };

function Cashbook({ range }: { range: Range }) {
  const [account, setAccount] = useState("cash");
  const { data, error, loading } = useData(() => api.get<{ opening: number; closing: number; items: CashRow[] }>("/api/reports/cashbook", { from: range.from, to: range.to, account }), [range.from, range.to, account]);
  const income = data?.items.reduce((a, i) => a + i.income, 0) ?? 0;
  const expense = data?.items.reduce((a, i) => a + i.expense, 0) ?? 0;
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Davr boshiga" value={formatPrice(data?.opening)} />
        <Stat label="Kirim" value={formatPrice(income)} tone="ok" />
        <Stat label="Chiqim" value={formatPrice(expense)} tone="bad" />
        <Stat label="Davr oxiriga" value={formatPrice(data?.closing)} />
      </div>
      <Card
        title={
          <Segmented
            label="Hisob"
            value={account}
            onChange={setAccount}
            options={[
              { value: "cash", label: "Kassa (naqd)" },
              { value: "bank", label: "Bank" },
              { value: "transit", label: "Yo‘ldagi pul" },
            ]}
          />
        }
        actions={<ExportButton path="/api/reports/cashbook" params={{ ...range, account }} />}
      >
        <State loading={loading && !data} error={error} empty={!data?.items.length}>
          <Table>
            <thead>
              <tr>
                <Th>Sana</Th>
                <Th right>Kun boshiga</Th>
                <Th right>Kirim</Th>
                <Th right>Chiqim</Th>
                <Th right>Kun oxiriga</Th>
                <Th>Tarkibi</Th>
              </tr>
            </thead>
            <tbody>
              {data?.items
                .filter((i) => i.income || i.expense)
                .map((i) => (
                  <tr key={i.date}>
                    <Td className="whitespace-nowrap">{formatDate(i.date)}</Td>
                    <Td right className="text-muted">
                      {formatNumber(i.opening)}
                    </Td>
                    <Td right className="text-ok">
                      {i.income ? formatNumber(i.income) : "—"}
                    </Td>
                    <Td right className="text-sale">
                      {i.expense ? formatNumber(i.expense) : "—"}
                    </Td>
                    <Td right className="font-medium">
                      {formatNumber(i.closing)}
                    </Td>
                    <Td className="max-w-96 text-[12px] text-muted">
                      {Object.entries(i.byKind)
                        .map(([k, v]) => `${k}: ${formatNumber(v)}`)
                        .join(" · ")}
                    </Td>
                  </tr>
                ))}
            </tbody>
          </Table>
        </State>
      </Card>
    </>
  );
}

// ---------------------------------------------------------------- Qarzlar

function Debts() {
  const { data, error, loading } = useData(
    () => api.get<{ customers: { id: number; name: string; phone: string; debt: number; since: string | null; days: number | null }[]; suppliers: { id: number; name: string; phone: string; debt: number }[]; receivable: number; payable: number; customerPrepaid: number; supplierPrepaid: number; overdueDays: number }>("/api/reports/debts"),
    [],
  );
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Bizga qarz (debitorlik)" value={formatPrice(data?.receivable)} tone="warn" />
        <Stat label="Bizning qarz (kreditorlik)" value={formatPrice(data?.payable)} tone="bad" />
        <Stat label="Qarzlar farqi" value={formatPrice((data?.receivable ?? 0) - (data?.payable ?? 0))} hint="Bo‘naklar ayirilmagan" />
        <Stat label="Berilgan bo‘nak" value={formatPrice(data?.supplierPrepaid)} hint="Yetkazib beruvchilarga" />
        {!!data?.customerPrepaid && <Stat label="Olingan bo‘nak" value={formatPrice(data.customerPrepaid)} hint="Mijozlardan" />}
      </div>
      <State loading={loading && !data} error={error} empty={false}>
        <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Mijozlar" actions={<ExportButton path="/api/reports/debts" />}>
            {data?.customers.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Mijoz</Th>
                    <Th>Qachondan</Th>
                    <Th right>Qarz</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.customers.map((c) => (
                    <tr key={c.id}>
                      <Td>
                        {c.name}
                        <span className="block text-[12px] text-muted">{c.phone}</span>
                      </Td>
                      <Td className="text-muted">
                        {formatDate(c.since)} {c.days !== null && <Badge tone={c.days >= data.overdueDays ? "bad" : "neutral"}>{c.days} kun</Badge>}
                      </Td>
                      <Td right className={c.debt > 0 ? "text-warn" : "text-ok"}>
                        {c.debt < 0 ? "Bo‘nak · " : ""}{formatNumber(Math.abs(c.debt))}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>Mijozlarda qarz yoʻq</Empty>
            )}
          </Card>
          <Card title="Yetkazib beruvchilar">
            {data?.suppliers.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Yetkazib beruvchi</Th>
                    <Th right>Qarzimiz</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.suppliers.map((s) => (
                    <tr key={s.id}>
                      <Td>
                        {s.name}
                        <span className="block text-[12px] text-muted">{s.phone}</span>
                      </Td>
                      <Td right className={s.debt > 0 ? "text-sale" : "text-ok"}>
                        {s.debt < 0 ? "Bo‘nak · " : ""}{formatNumber(Math.abs(s.debt))}
                      </Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>Yetkazib beruvchilarga qarz yoʻq</Empty>
            )}
          </Card>
        </div>
      </State>
    </>
  );
}

// ---------------------------------------------------------------- ABC

type AbcRow = { productId: number; product: string; baseUnit: string; qty: number; revenue: number; profit: number; share: number; cumulative: number; class: "A" | "B" | "C" };

function Abc({ range }: { range: Range }) {
  const { data, error, loading } = useData(() => api.get<{ items: AbcRow[]; counts: Record<"A" | "B" | "C", number> }>("/api/reports/abc", range), [range.from, range.to]);
  return (
    <>
      <div className="mb-4 grid grid-cols-3 gap-3">
        <Stat label="A — tushumning 80%" value={`${data?.counts.A ?? 0} tovar`} tone="ok" hint="Doim omborda boʻlsin" />
        <Stat label="B — keyingi 15%" value={`${data?.counts.B ?? 0} tovar`} />
        <Stat label="C — qolgan 5%" value={`${data?.counts.C ?? 0} tovar`} tone="warn" hint="Kam buyurtma qiling" />
      </div>
      <Card title="ABC tahlil (tushum boʻyicha)" actions={<ExportButton path="/api/reports/abc" params={range} />}>
        <State loading={loading && !data} error={error} empty={!data?.items.length}>
          <Table>
            <thead>
              <tr>
                <Th>Sinf</Th>
                <Th>Tovar</Th>
                <Th right>Miqdor</Th>
                <Th right>Tushum</Th>
                <Th right>Foyda</Th>
                <Th right>Ulush</Th>
                <Th right>Jamlanma</Th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((i) => (
                <tr key={i.productId}>
                  <Td>
                    <Badge tone={i.class === "A" ? "ok" : i.class === "B" ? "neutral" : "warn"}>{i.class}</Badge>
                  </Td>
                  <Td className="font-medium">{i.product}</Td>
                  <Td right>
                    {formatNumber(i.qty)} <span className="text-[12px] text-muted">{i.baseUnit}</span>
                  </Td>
                  <Td right>{formatNumber(i.revenue)}</Td>
                  <Td right className={cn(i.profit < 0 && "text-sale")}>
                    {formatNumber(i.profit)}
                  </Td>
                  <Td right>{i.share}%</Td>
                  <Td right className="text-muted">
                    {i.cumulative}%
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </State>
      </Card>
    </>
  );
}

// ---------------------------------------------------------------- Xarajatlar

function Expenses({ range }: { range: Range }) {
  const { data, error, loading } = useData(() => api.get<{ items: { category: string; account: string; count: number; amount: number }[]; total: number }>("/api/reports/expenses", range), [range.from, range.to]);
  return (
    <Card title={`Xarajatlar · ${formatPrice(data?.total)}`} actions={<ExportButton path="/api/reports/expenses" params={range} />}>
      <State loading={loading && !data} error={error} empty={!data?.items.length}>
        <ShareBars rows={(data?.items ?? []).map((i) => ({ key: i.category, name: `${i.category} · ${i.count} ta`, revenue: i.amount, share: data?.total ? (i.amount / data.total) * 100 : 0 }))} />
      </State>
    </Card>
  );
}

// ---------------------------------------------------------------- Sotilmayotgan

function DeadStock() {
  const [days, setDays] = useState("90");
  const { data, error, loading } = useData(() => api.get<{ items: { productId: number; product: string; baseUnit: string; qty: number; value: number; lastSale: string | null; nearestExpiry: string | null }[]; value: number }>("/api/reports/dead-stock", { days }), [days]);
  return (
    <Card
      title={`Sotilmayotgan tovarlar · ${formatPrice(data?.value)} muzlagan pul`}
      actions={
        <>
          <Segmented label="Davr" value={days} onChange={setDays} options={["30", "60", "90", "180"].map((d) => ({ value: d, label: `${d} kun` }))} />
          <ExportButton path="/api/reports/dead-stock" params={{ days }} />
        </>
      }
    >
      <State loading={loading && !data} error={error} empty={!data?.items.length}>
        <Table>
          <thead>
            <tr>
              <Th>Tovar</Th>
              <Th right>Qoldiq</Th>
              <Th right>Qiymat</Th>
              <Th>Oxirgi sotuv</Th>
              <Th>Yaqin muddat</Th>
            </tr>
          </thead>
          <tbody>
            {data?.items.map((i) => (
              <tr key={i.productId}>
                <Td className="font-medium">{i.product}</Td>
                <Td right>
                  {formatNumber(i.qty)} <span className="text-[12px] text-muted">{i.baseUnit}</span>
                </Td>
                <Td right>{formatNumber(Math.round(i.value))}</Td>
                <Td className="text-muted">{i.lastSale ? formatDate(i.lastSale) : "hech qachon"}</Td>
                <Td className="text-muted">{formatDate(i.nearestExpiry)}</Td>
              </tr>
            ))}
          </tbody>
        </Table>
      </State>
    </Card>
  );
}

// ---------------------------------------------------------------- Ombor qiymati

function StockValue() {
  const { data, error, loading } = useData(() => api.get<{ items: { category: string; cost: number; retail: number; products: number; markup: number }[]; cost: number; retail: number; expired: number }>("/api/reports/batches-value"), []);
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Tannarxda" value={formatPrice(data?.cost)} />
        <Stat label="Sotuv narxida" value={formatPrice(data?.retail)} />
        <Stat label="Kutilayotgan ustama" value={formatPrice((data?.retail ?? 0) - (data?.cost ?? 0))} tone="ok" />
        <Stat label="Muddati oʻtgan (tannarx)" value={formatPrice(data?.expired)} tone={data?.expired ? "bad" : undefined} />
      </div>
      <Card title="Kategoriyalar boʻyicha" actions={<ExportButton path="/api/reports/batches-value" />}>
        <State loading={loading && !data} error={error} empty={!data?.items.length}>
          <Table>
            <thead>
              <tr>
                <Th>Kategoriya</Th>
                <Th right>Tovarlar</Th>
                <Th right>Tannarx</Th>
                <Th right>Sotuv narxi</Th>
                <Th right>Ustama</Th>
              </tr>
            </thead>
            <tbody>
              {data?.items.map((i) => (
                <tr key={i.category}>
                  <Td className="font-medium">{i.category}</Td>
                  <Td right>{i.products}</Td>
                  <Td right>{formatNumber(Math.round(i.cost))}</Td>
                  <Td right>{formatNumber(i.retail)}</Td>
                  <Td right className="text-ok">
                    {formatNumber(Math.round(i.markup))}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </State>
      </Card>
    </>
  );
}
