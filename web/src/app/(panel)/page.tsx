"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, CalendarClock, PackageMinus, ShoppingCart, UserRound } from "lucide-react";
import { api, type Shift } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { formatDate, formatNumber, formatPrice, formatShort, formatTime } from "@/lib/utils";
import { Delta, LineChart, ShareBars, pct } from "@/components/charts";
import { Badge, Card, Empty, ErrorNote, Loading, PageHeader, Segmented, Stat, buttonStyles } from "@/components/ui";
import { IntegrityCard } from "@/components/integrity";

type Summary = {
  count: number;
  revenue: number;
  returns: number;
  returnsCount: number;
  net: number;
  grossProfit?: number;
  cash: number;
  card: number;
  transfer: number;
  credit: number;
  discount: number;
  expenses: number;
  debtPaid: number;
  avgCheck: number;
};

type Dashboard = {
  today: Summary;
  yesterday: Summary;
  month: Summary;
  series: { date: string; revenue: number; profit: number; count: number }[];
  top: { name: string; revenue: number; qty: number; unit: string }[];
  alerts: {
    expiring: { batchId: number; product: string; baseUnit: string; expiry: string; daysLeft: number; qty: number }[];
    lowStock: { productId: number; product: string; baseUnit: string; have: number; min: number }[];
    overdueDebts: { id: number; name: string; phone: string; debt: number; days: number }[];
    fiscalPending: number;
    fiscalReturnsPending: number;
  };
  shift: Shift | null;
  balances: { cash: number; bank: number } | null;
  debts: { receivable: number };
};

export default function DashboardPage() {
  const { me, can } = useSession();
  const [days, setDays] = useState("14");
  const [metric, setMetric] = useState<"revenue" | "profit" | "count">("revenue");
  const { data, error, loading } = useData(() => api.get<Dashboard>("/api/dashboard", { days }), [days]);
  const finance = can("reports");

  if (loading && !data) return <Loading />;
  if (error && !data) return <ErrorNote message={error} />;
  if (!data) return null;
  const t = data.today;
  const y = data.yesterday;
  const top = data.top;
  const topSum = top.reduce((a, r) => a + r.revenue, 0) || 1;

  return (
    <>
      <PageHeader
        title={`Salom, ${me?.fullName?.split(" ")[0] || me?.username || ""}`}
        description={`Bugun, ${formatDate(new Date().toISOString())}`}
        actions={
          can("pos") && (
            <Link href="/pos" className={buttonStyles("primary")}>
              <ShoppingCart /> Kassaga oʻtish
            </Link>
          )
        }
      />

      {finance && (
        <div className="mb-4">
          <IntegrityCard compact />
        </div>
      )}

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Bugungi savdo" value={formatPrice(t.net)} hint={<Delta value={pct(t.net, y.net)} />} />
        <Stat label="Cheklar" value={formatNumber(t.count)} hint={`Oʻrtacha ${formatPrice(t.avgCheck)}`} />
        {finance && t.grossProfit !== undefined ? (
          <Stat label="Yalpi foyda" value={formatPrice(t.grossProfit)} hint={t.net ? `${((t.grossProfit / t.net) * 100).toFixed(1)}% marja` : "—"} tone={t.grossProfit < 0 ? "bad" : undefined} />
        ) : (
          <Stat label="Qaytarishlar" value={formatPrice(t.returns)} hint={`${t.returnsCount} ta`} />
        )}
        <Stat label="Xarajatlar" value={formatPrice(t.expenses)} hint={t.debtPaid ? `Qarz toʻlandi ${formatPrice(t.debtPaid)}` : "bugun"} />
      </div>

      <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Naqd" value={formatPrice(t.cash)} />
        <Stat label="Karta" value={formatPrice(t.card)} />
        <Stat label="Oʻtkazma" value={formatPrice(t.transfer)} />
        <Stat label="Nasiya" value={formatPrice(t.credit)} tone={t.credit ? "warn" : undefined} />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <Card
          title="Savdo dinamikasi"
          actions={
            <>
              <Segmented
                label="Koʻrsatkich"
                value={metric}
                onChange={setMetric}
                options={[
                  { value: "revenue", label: "Savdo" },
                  ...(finance ? [{ value: "profit" as const, label: "Foyda" }] : []),
                  { value: "count", label: "Cheklar" },
                ]}
              />
              <Segmented
                label="Davr"
                value={days}
                onChange={setDays}
                options={[
                  { value: "14", label: "14 kun" },
                  { value: "30", label: "30 kun" },
                  { value: "90", label: "90 kun" },
                ]}
              />
            </>
          }
        >
          <LineChart
            label="Kunlik"
            points={data.series.map((p) => ({ date: p.date, value: p[metric], sub: metric === "count" ? undefined : `${p.count} chek` }))}
            format={metric === "count" ? (v) => `${formatNumber(v)} chek` : formatPrice}
          />
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <MiniStat label="Shu oy savdo" value={formatShort(data.month.net)} />
            {finance && data.month.grossProfit !== undefined && <MiniStat label="Shu oy foyda" value={formatShort(data.month.grossProfit)} />}
            <MiniStat label="Shu oy xarajat" value={formatShort(data.month.expenses)} />
            <MiniStat label="Mijozlar qarzi" value={formatShort(data.debts.receivable)} />
          </div>
        </Card>

        <div className="flex flex-col gap-6">
          {data.shift ? (
            <Card title="Ochiq smena">
              <p className="text-[14px] text-muted">
                #{data.shift.number} · {data.shift.cashier} · {formatTime(data.shift.openedAt)} dan
              </p>
              <div className="mt-3 grid grid-cols-2 gap-3">
                <MiniStat label="Savdo" value={formatPrice(data.shift.report?.net)} />
                <MiniStat label="Kassa qutisida" hint="smena boshidagi + shu smenadagi naqd" value={formatPrice(data.shift.report?.expectedCash)} />
              </div>
            </Card>
          ) : (
            <Card title="Smena">
              <p className="text-[14px] text-muted">Hozir ochiq smena yoʻq.</p>
            </Card>
          )}
          {data.balances && (
            <Card title="Pul qoldigʻi">
              <div className="grid grid-cols-2 gap-3">
                <MiniStat label="Jami naqd (5010)" hint="kassa qutisi + seyf, buxgalteriya boʻyicha" value={formatPrice(data.balances.cash)} />
                <MiniStat label="Bank / karta (5110)" value={formatPrice(data.balances.bank)} />
              </div>
            </Card>
          )}
          <Card title="Bugun eng koʻp sotilgan">
            {top.length ? (
              <ShareBars rows={top.map((r) => ({ key: r.name + r.unit, name: `${r.name} · ${r.qty} ${r.unit}`, revenue: r.revenue, share: (r.revenue / topSum) * 100 }))} />
            ) : (
              <p className="text-[14px] text-muted">Bugun hali sotuv yoʻq</p>
            )}
          </Card>
        </div>
      </div>

      <h2 className="text-title mt-8 mb-3 text-[19px]">Eʼtibor bering</h2>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card
          title={
            <span className="flex items-center gap-2">
              <CalendarClock className="size-4 text-warn" /> Muddati yaqin
            </span>
          }
          actions={<Link href="/stock?tab=expiring" className="-my-2 inline-flex h-10 items-center rounded-full px-3 text-[13px] text-muted hover:bg-sunken hover:text-ink">Hammasi</Link>}
        >
          {data.alerts.expiring.length ? (
            <ul className="flex flex-col gap-2">
              {data.alerts.expiring.slice(0, 8).map((b) => (
                <li key={b.batchId} className="flex items-center justify-between gap-3 text-[14px]">
                  <span className="min-w-0 truncate">
                    {b.product} <span className="text-muted">· {b.qty} {b.baseUnit}</span>
                  </span>
                  <Badge tone={b.daysLeft < 0 ? "bad" : b.daysLeft <= 30 ? "warn" : "neutral"}>{b.daysLeft < 0 ? "oʻtgan" : `${b.daysLeft} kun`}</Badge>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>Muddati yaqin tovar yoʻq</Empty>
          )}
        </Card>
        <Card
          title={
            <span className="flex items-center gap-2">
              <PackageMinus className="size-4 text-sale" /> Kam qolgan
            </span>
          }
          actions={<Link href="/stock?tab=reorder" className="-my-2 inline-flex h-10 items-center rounded-full px-3 text-[13px] text-muted hover:bg-sunken hover:text-ink">Buyurtma roʻyxati</Link>}
        >
          {data.alerts.lowStock.length ? (
            <ul className="flex flex-col gap-2">
              {data.alerts.lowStock.slice(0, 8).map((p) => (
                <li key={p.productId} className="flex items-center justify-between gap-3 text-[14px]">
                  <span className="min-w-0 truncate">{p.product}</span>
                  <span className="text-price shrink-0 text-[13px]">
                    <span className={p.have === 0 ? "text-sale" : "text-warn"}>{p.have}</span>
                    <span className="text-muted"> / {p.min} {p.baseUnit}</span>
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>Hamma tovar yetarli</Empty>
          )}
        </Card>
        <Card
          title={
            <span className="flex items-center gap-2">
              <UserRound className="size-4 text-warn" /> Muddati oʻtgan qarzlar
            </span>
          }
          actions={<Link href="/customers?debt=1" className="-my-2 inline-flex h-10 items-center rounded-full px-3 text-[13px] text-muted hover:bg-sunken hover:text-ink">Hammasi</Link>}
        >
          {data.alerts.overdueDebts.length ? (
            <ul className="flex flex-col gap-2">
              {data.alerts.overdueDebts.slice(0, 8).map((c) => (
                <li key={c.id} className="flex items-center justify-between gap-3 text-[14px]">
                  <span className="min-w-0 truncate">
                    {c.name} <span className="text-muted">· {c.days} kun</span>
                  </span>
                  <span className="text-price shrink-0 text-sale">{formatPrice(c.debt)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>Muddati oʻtgan qarz yoʻq</Empty>
          )}
        </Card>
      </div>
      {(data.alerts.fiscalPending > 0 || data.alerts.fiscalReturnsPending > 0) && (
        <p className="neu-inset mt-6 flex flex-wrap items-center gap-2 rounded-2xl px-4 py-3 text-[14px] text-warn">
          <AlertTriangle className="size-4" />
          {data.alerts.fiscalPending > 0 && <>{data.alerts.fiscalPending} ta chek ERA (fiskal) apparatida urilmagan yoki biriktirilmagan.</>}
          {data.alerts.fiscalReturnsPending > 0 && <>{data.alerts.fiscalReturnsPending} ta qaytarish ERA&apos;da urilmagan.</>}{" "}
          <Link href="/sales?fiscal=pending" className="underline">
            Koʻrish
          </Link>
        </p>
      )}
    </>
  );
}

function MiniStat({ label, value, hint }: { label: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="neu-inset min-w-0 rounded-2xl px-4 py-3" title={hint}>
      <p className="text-[12px] text-muted">{label}</p>
      <p className="text-price mt-0.5 text-[15px] font-medium [overflow-wrap:anywhere] sm:text-[16px]">{value}</p>
      {hint && <p className="mt-0.5 text-[11.5px] leading-snug text-muted">{hint}</p>}
    </div>
  );
}
