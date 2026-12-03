"use client";

import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDecimal, formatNumber, formatPrice } from "@/lib/utils";
import { Delta, Heatmap, ShareBars } from "@/components/charts";
import { Badge, Card, Empty, ErrorNote, ExportButton, Input, Loading, Segmented, Select, Stat, Table, Td, Th, type Range } from "@/components/ui";

type Trend = "new" | "up" | "flat" | "down" | "stopped" | "none";

export type AnalyticsItem = {
  rank: number;
  productId: number;
  product: string;
  category: string;
  unit: string;
  factor: number;
  qty: number;
  unitQty: number;
  prevUnitQty: number;
  growth: number | null;
  trend: Trend;
  trendLabel: string;
  receipts: number;
  revenue: number;
  profit: number;
  margin: number | null;
  share: number;
  avgDaily: number;
  stockUnit: number;
  stockValue: number;
  daysLeft: number | null;
  reorder: number;
  series: number[];
};

type Data = {
  from: string;
  to: string;
  summary: { days: number; productsSold: number; revenue: number; profit: number; growing: number; falling: number; reorder: number; notSelling: number };
  items: AnalyticsItem[];
  heatmap: number[][];
};

const TONE: Record<Trend, "ok" | "warn" | "bad" | "neutral" | "accent"> = { new: "accent", up: "ok", flat: "neutral", down: "warn", stopped: "bad", none: "neutral" };

function Spark({ values }: { values: number[] }) {
  if (values.length < 2) return <span className="text-muted">—</span>;
  const max = Math.max(1, ...values);
  const w = 84;
  const h = 22;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * w},${h - (Math.max(0, v) / max) * (h - 2) - 1}`).join(" ");
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} className="text-ink" aria-hidden>
      <polyline points={pts} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

type Filter = "all" | "growing" | "falling" | "reorder" | "idle";
type Sort = "revenue" | "qty" | "profit" | "growth" | "daysLeft";

export function ProductAnalytics({ range }: { range: Range }) {
  const { data, error, loading } = useData(() => api.get<Data>("/api/reports/products", { from: range.from, to: range.to }), [range.from, range.to]);
  const [filter, setFilter] = useState<Filter>("all");
  const [sort, setSort] = useState<Sort>("revenue");
  const [q, setQ] = useState("");

  const items = useMemo(() => data?.items ?? [], [data]);
  const sold = items.filter((i) => i.qty > 0);
  const topQty = [...sold].sort((a, b) => b.qty / b.factor - a.qty / a.factor).slice(0, 10);
  const topProfit = [...sold].sort((a, b) => b.profit - a.profit).slice(0, 10);
  const growing = items.filter((i) => i.trend === "up" || i.trend === "new").sort((a, b) => (b.growth ?? 1e9) - (a.growth ?? 1e9) || b.revenue - a.revenue).slice(0, 8);
  const falling = items.filter((i) => i.trend === "down" || i.trend === "stopped").sort((a, b) => (a.growth ?? 0) - (b.growth ?? 0)).slice(0, 8);
  const reorder = items.filter((i) => i.reorder > 0).sort((a, b) => (a.daysLeft ?? 0) - (b.daysLeft ?? 0));

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const list = items.filter((i) => {
      if (needle && !i.product.toLowerCase().includes(needle)) return false;
      if (filter === "growing") return i.trend === "up" || i.trend === "new";
      if (filter === "falling") return i.trend === "down" || i.trend === "stopped";
      if (filter === "reorder") return i.reorder > 0;
      if (filter === "idle") return i.qty <= 0 && i.stockUnit > 0;
      return true;
    });
    const key: Record<Sort, (i: AnalyticsItem) => number> = {
      revenue: (i) => -i.revenue,
      qty: (i) => -i.qty / i.factor,
      profit: (i) => -i.profit,
      growth: (i) => -(i.growth ?? (i.trend === "new" ? 1e6 : -1e6)),
      daysLeft: (i) => i.daysLeft ?? 1e9,
    };
    return [...list].sort((a, b) => key[sort](a) - key[sort](b));
  }, [items, q, filter, sort]);

  if (error) return <ErrorNote message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;
  const s = data.summary;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Stat label="Sotilgan tovar turi" value={formatNumber(s.productsSold)} hint={`${s.days} kun ichida`} />
        <Stat label="Sof tushum" value={formatPrice(s.revenue)} />
        <Stat label="Yalpi foyda" value={formatPrice(s.profit)} tone={s.profit < 0 ? "bad" : "ok"} hint={s.revenue ? `${((s.profit / s.revenue) * 100).toFixed(1)}% marja` : undefined} />
        <Stat label="Talabi oʻsayotgan" value={formatNumber(s.growing)} tone="ok" hint="oldingi davrga nisbatan" />
        <Stat label="Talabi tushayotgan" value={formatNumber(s.falling)} tone={s.falling ? "bad" : undefined} />
        <Stat label="Buyurtma kerak" value={formatNumber(s.reorder)} tone={s.reorder ? "bad" : undefined} hint="2 haftaga yetmaydi" />
      </div>

      {!sold.length ? (
        <Card>
          <Empty>Bu davrda sotuv yoʻq. Davrni oʻzgartirib koʻring</Empty>
        </Card>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          <Card title="Eng koʻp sotilganlar" actions={<span className="text-[12px] text-muted">miqdor boʻyicha</span>}>
            <ShareBars rows={topQty.map((i) => ({ key: String(i.productId), name: i.product, revenue: i.unitQty, share: i.share, growth: i.growth }))} value={(r) => `${formatDecimal(r.revenue)} ${topQty.find((t) => String(t.productId) === r.key)?.unit ?? ""}`} />
          </Card>
          <Card title="Eng koʻp foyda keltirganlar">
            <ShareBars rows={topProfit.map((i) => ({ key: String(i.productId), name: i.product, revenue: Math.max(0, i.profit), share: s.profit > 0 ? (Math.max(0, i.profit) / s.profit) * 100 : 0 }))} />
          </Card>
          <Card title="Talabi oʻsayotganlar" actions={<span className="text-[12px] text-muted">oldingi {s.days} kunga nisbatan</span>}>
            <TrendList rows={growing} empty="Talabi oʻsgan tovar yoʻq" />
          </Card>
          <Card title="Talabi tushayotganlar">
            <TrendList rows={falling} empty="Talabi tushgan tovar yoʻq" />
          </Card>
        </div>
      )}

      {reorder.length > 0 && (
        <Card title="Tez orada tugaydi: buyurtma bering" actions={<span className="text-[12px] text-muted">30 kunlik ehtiyoj hisobida</span>}>
          <Table>
            <thead>
              <tr>
                <Th>Tovar</Th>
                <Th right>Kuniga oʻrtacha</Th>
                <Th right>Qoldiq</Th>
                <Th right>Yetadi</Th>
                <Th right>Buyurtma</Th>
              </tr>
            </thead>
            <tbody>
              {reorder.map((i) => (
                <tr key={i.productId}>
                  <Td className="font-medium">{i.product}</Td>
                  <Td right>
                    {formatDecimal(i.avgDaily)} {i.unit}
                  </Td>
                  <Td right>
                    {formatDecimal(i.stockUnit)} {i.unit}
                  </Td>
                  <Td right className={cn((i.daysLeft ?? 0) <= 3 ? "text-sale font-medium" : "text-warn")}>{i.daysLeft === 0 ? "tugagan" : `${i.daysLeft} kun`}</Td>
                  <Td right className="font-semibold">
                    {formatNumber(i.reorder)} {i.unit}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        </Card>
      )}

      <Card title="Xaridorlar qachon koʻp keladi" actions={<span className="text-[12px] text-muted">hafta kuni × soat, cheklar soni</span>}>
        <Heatmap data={data.heatmap} />
      </Card>

      <Card title="Barcha tovarlar boʻyicha" actions={<ExportButton path="/api/reports/products" params={{ from: range.from, to: range.to }} />}>
        <div className="mb-4 flex flex-wrap gap-3">
          <div className="relative min-w-56 flex-1">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Tovar nomi" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tovar nomi" className="pl-11" />
          </div>
          <Select value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="w-56" aria-label="Saralash">
            <option value="revenue">Tushum boʻyicha</option>
            <option value="qty">Sotilgan miqdor boʻyicha</option>
            <option value="profit">Foyda boʻyicha</option>
            <option value="growth">Talab oʻsishi boʻyicha</option>
            <option value="daysLeft">Tez tugaydiganlar</option>
          </Select>
        </div>
        <Segmented
          className="mb-4"
          label="Filtr"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: `Hammasi (${items.length})` },
            { value: "growing", label: `Oʻsmoqda (${s.growing})` },
            { value: "falling", label: `Tushmoqda (${s.falling})` },
            { value: "reorder", label: `Buyurtma kerak (${s.reorder})` },
            { value: "idle", label: `Sotilmayapti (${s.notSelling})` },
          ]}
        />
        {!rows.length ? (
          <Empty>Mos tovar yoʻq</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>#</Th>
                <Th>Tovar</Th>
                <Th right>Sotildi</Th>
                <Th>Dinamika</Th>
                <Th>Talab</Th>
                <Th right>Cheklar</Th>
                <Th right>Tushum</Th>
                <Th right>Foyda</Th>
                <Th right>Qoldiq</Th>
                <Th right>Yetadi</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.productId}>
                  <Td className="text-muted">{i.rank}</Td>
                  <Td>
                    <span className="font-medium">{i.product}</span>
                    <span className="block text-[12px] text-muted">{i.category}</span>
                  </Td>
                  <Td right>
                    {formatDecimal(i.unitQty)} {i.unit}
                    <span className="block text-[12px] text-muted">oldin {formatDecimal(i.prevUnitQty)}</span>
                  </Td>
                  <Td>
                    <Spark values={i.series} />
                  </Td>
                  <Td>
                    <span className="flex items-center gap-1.5">
                      <Badge tone={TONE[i.trend]}>{i.trendLabel}</Badge>
                      {i.growth !== null && <Delta value={i.growth} />}
                    </span>
                  </Td>
                  <Td right>{formatNumber(i.receipts)}</Td>
                  <Td right>
                    {formatNumber(i.revenue)}
                    <span className="block text-[12px] text-muted">{i.share.toFixed(1)}%</span>
                  </Td>
                  <Td right className={i.profit < 0 ? "text-sale" : ""}>
                    {formatNumber(i.profit)}
                    {i.margin !== null && <span className="block text-[12px] text-muted">{i.margin}%</span>}
                  </Td>
                  <Td right>
                    {formatDecimal(i.stockUnit)} {i.unit}
                  </Td>
                  <Td right className={cn(i.daysLeft !== null && i.daysLeft < 14 && "text-sale font-medium")}>{i.daysLeft === null ? "—" : `${i.daysLeft} kun`}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
    </div>
  );
}

function TrendList({ rows, empty }: { rows: AnalyticsItem[]; empty: string }) {
  if (!rows.length) return <p className="py-6 text-center text-[14px] text-muted">{empty}</p>;
  return (
    <ul className="divide-y divide-line">
      {rows.map((i) => (
        <li key={i.productId} className="flex items-center justify-between gap-3 py-2.5">
          <span className="min-w-0">
            <span className="block truncate text-[14px] font-medium">{i.product}</span>
            <span className="text-[12px] text-muted">
              {formatDecimal(i.prevUnitQty)} → {formatDecimal(i.unitQty)} {i.unit}
            </span>
          </span>
          <span className="flex shrink-0 items-center gap-2">
            <Spark values={i.series} />
            {i.growth === null ? <Badge tone="accent">Yangi</Badge> : <Delta value={i.growth} />}
          </span>
        </li>
      ))}
    </ul>
  );
}
