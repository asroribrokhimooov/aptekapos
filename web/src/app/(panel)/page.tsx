"use client";

import Link from "next/link";
import { useState } from "react";
import { AlertTriangle, CalendarClock, PackageMinus, ShoppingCart, UserRound } from "lucide-react";
import { api, type Shift } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, isoDate, formatDate, formatNumber, formatPrice, formatShort, formatTime } from "@/lib/utils";
import { Delta, LineChart, ShareBars, pct } from "@/components/charts";
import { Badge, Card, Empty, ErrorNote, Loading, PageHeader, Segmented, Stat, monthLabel, buttonStyles } from "@/components/ui";
import { IntegrityCard } from "@/components/integrity";

type Summary = {
  count: number;
  revenue: number;
  returns: number;
  returnsCount: number;
  net: number;
  grossProfit?: number;
  vat: number;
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
  balances: { cash: number; bank: number; transit: number } | null;
  debts: { receivable: number };
  prevSeries?: number[];
  hours?: { hour: number; today: number; count: number; avg: number }[];
  prevMonth?: Summary;
  recent?: { id: number; number: string; createdAt: string; total: number; status: string; method: string; customer: string | null }[];
  stock?: { value: number; products: number } | null;
};

const paymentColor = { cash: "#64e3c4", card: "#91c4ff", transfer: "#c2a9ff", credit: "#ffd18e" };
const PAY = [
  { key: "cash", label: "Naqd", color: "var(--series-3)" },
  { key: "card", label: "Karta", color: "var(--series-1)" },
  { key: "transfer", label: "Oʻtkazma", color: "var(--series-7)" },
  { key: "credit", label: "Nasiya", color: "var(--series-4)" },
] as const;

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
  const paidToday = t.cash + t.card + t.transfer + t.credit;
  const periodSum = data.series.reduce((a, p) => a + p[metric], 0);
  const prevSum = (data.prevSeries ?? []).reduce((a, v) => a + v, 0);
  const best = data.series.reduce<Dashboard["series"][number] | null>((b, p) => (!b || p[metric] > b[metric] ? p : b), null);
  const monthName = monthLabel(isoDate().slice(0, 7)).split(" ")[0];

  return (
    <>
      <PageHeader
        title={`Salom, ${me?.fullName?.split(" ")[0] || me?.username || ""}`}
        description={"Bugun, " + formatDate(isoDate())}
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

      {/* Bugun: katta karta (savdo + to'lov turlari) va yon ko'rsatkichlar */}
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <div className="summary-hero relative flex min-w-0 flex-col justify-between overflow-hidden rounded-[var(--radius-card)] p-5 md:p-6">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-[16px] text-muted">Bugungi sof savdo</p>
              <p className="hero-sales text-price mt-3 leading-tight font-semibold tracking-tight">{formatPrice(t.net)}</p>
              <p className="mt-2 flex items-center gap-2 text-[13px] text-muted">
                <Delta value={pct(t.net, y.net)} /> kechaga nisbatan ({formatShort(y.net)})
              </p>
            </div>
            <div className="text-right text-[13px] text-muted">
              <p>
                <b className="text-price text-[18px] text-ink">{formatNumber(t.count)}</b> chek
              </p>
              <p>oʻrtacha {formatPrice(t.avgCheck)}</p>
            </div>
          </div>
          <p className="mt-5 text-xs text-blue-100">Qaytarishdan oldingi toʻlovlar</p>
          <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-sunken" aria-hidden>
            {paidToday > 0 && PAY.map((m) => t[m.key] > 0 && <span key={m.key} className="bar-grow-x" style={{ width: `${(t[m.key] / paidToday) * 100}%`, background: paymentColor[m.key] }} />)}
          </div>
          <div className="pay-breakdown mt-4 grid">
            {PAY.map((m) => (
              <div key={m.key} className="min-w-0">
                <span className="flex items-center gap-1.5 text-[12px] text-muted">
                  <span className="size-2 rounded-full" style={{ background: paymentColor[m.key] }} />
                  {m.label}
                  {paidToday > 0 && t[m.key] > 0 && <span>{Math.round((t[m.key] / paidToday) * 100)}%</span>}
                </span>
                <span className={cn("text-price block font-semibold", m.key === "credit" && t.credit > 0 && "text-warn")}>{formatNumber(t[m.key])}</span>
              </div>
            ))}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          {finance && t.grossProfit !== undefined ? (
            <Stat label="Yalpi foyda" value={formatPrice(t.grossProfit)} hint={t.net - t.vat ? `${((t.grossProfit / (t.net - t.vat)) * 100).toFixed(1)}% marja` : "—"} tone={t.grossProfit < 0 ? "bad" : undefined} />
          ) : (
            <Stat label="Chegirmalar" value={formatPrice(t.discount)} />
          )}
          <Stat label="Qaytarishlar" value={formatPrice(t.returns)} hint={`${t.returnsCount} ta`} tone={t.returns ? "warn" : undefined} />
          <Stat label="Xarajatlar" value={formatPrice(t.expenses)} hint="bugun" />
          {can("customers") && <Stat label="Qarz toʻlandi" value={formatPrice(t.debtPaid)} hint={`mijozlar qarzi ${formatShort(data.debts.receivable)}`} />}
        </div>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_380px] xl:items-stretch">
        <div className="flex min-w-0 flex-col gap-6">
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
              name={metric === "revenue" ? "Sof savdo" : metric === "profit" ? "Yalpi foyda" : "Cheklar"}
              color={metric === "profit" ? "var(--series-3)" : metric === "count" ? "var(--series-7)" : "var(--series-1)"}
              points={data.series.map((p) => ({ date: p.date, value: p[metric], sub: metric === "count" ? undefined : `${p.count} chek` }))}
              second={
                metric === "revenue" && data.prevSeries?.length === data.series.length
                  ? { label: `Oldingi ${days} kun`, points: data.series.map((p, i) => ({ date: p.date, value: data.prevSeries![i] })), color: "var(--series-other)", dashed: true }
                  : undefined
              }
              format={metric === "count" ? (v) => `${formatNumber(v)} chek` : formatPrice}
            />
            <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <MiniStat label={`${days} kun jami`} value={metric === "count" ? formatNumber(periodSum) : formatShort(periodSum)} extra={metric === "revenue" ? <Delta value={pct(periodSum, prevSum)} /> : undefined} />
              <MiniStat label="Kunlik oʻrtacha" value={metric === "count" ? formatNumber(Math.round(periodSum / data.series.length)) : formatShort(Math.round(periodSum / data.series.length))} />
              <MiniStat label="Eng yaxshi kun" value={best ? (metric === "count" ? formatNumber(best[metric]) : formatShort(best[metric])) : "—"} hint={best ? formatDate(best.date) : undefined} />
              <MiniStat label="Savdo boʻlgan kunlar" value={`${data.series.filter((p) => p.count > 0).length} / ${data.series.length}`} />
            </div>
          </Card>
          {data.balances && (
            <Card title="Pul qoldigʻi">
              <div className="grid gap-3 sm:grid-cols-3">
                <MiniStat label="Jami naqd (5010)" hint="kassa qutisi + seyf" value={formatPrice(data.balances.cash)} />
                <MiniStat label="Bank (5110)" value={formatPrice(data.balances.bank)} />
                <MiniStat label="Tranzit (5710)" hint="bankka tushmagan" value={formatPrice(data.balances.transit)} />
              </div>
            </Card>
          )}
        </div>
        <div className="flex flex-col gap-6">
          {data.shift ? (
            <Card className="flex flex-col xl:grow" title="Ochiq smena" actions={<Link href={`/shifts?id=${data.shift.id}`} className="-my-2 inline-flex h-10 items-center rounded-full px-3 text-[13px] text-muted hover:bg-sunken hover:text-ink">Batafsil</Link>}>
              <p className="flex items-center gap-2 text-[14px] text-muted">
                <span className="size-2 animate-pulse rounded-full bg-ok" /> #{data.shift.number} · {data.shift.cashier} · {formatTime(data.shift.openedAt)} dan
              </p>
              <div className="mt-4 grid grow grid-cols-2 gap-3">
                <MiniStat label="Savdo" value={formatPrice(data.shift.report?.net)} />
                <MiniStat label="Kassa qutisida" hint="smena boshidagi + shu smenadagi naqd" value={formatPrice(data.shift.report?.expectedCash)} />
              </div>
            </Card>
          ) : (
            <Card title="Smena">
              <p className="text-[14px] text-muted">Hozir ochiq smena yoʻq.</p>
            </Card>
          )}
          <Card className="flex flex-col xl:grow" title={`Oy natijasi · ${monthName}`}>
            <div className="flex items-end justify-between gap-3">
              <div>
                <p className="text-[12px] text-muted">Sof savdo</p>
                <p className="text-price text-[24px] font-semibold">{formatShort(data.month.net)}</p>
              </div>
              {data.prevMonth && (
                <div className="text-right text-[12px] text-muted">
                  <Delta value={pct(data.month.net, data.prevMonth.net)} />
                  <p>oʻtgan oyning shu kunigacha {formatShort(data.prevMonth.net)}</p>
                </div>
              )}
            </div>
            <div className="mt-4 grid grow grid-cols-2 gap-3">
              {finance && data.month.grossProfit !== undefined && <MiniStat label="Yalpi foyda" value={formatShort(data.month.grossProfit)} extra={data.prevMonth?.grossProfit !== undefined ? <Delta value={pct(data.month.grossProfit, data.prevMonth.grossProfit)} /> : undefined} />}
              <MiniStat label="Xarajat" value={formatShort(data.month.expenses)} extra={data.prevMonth ? <Delta value={pct(data.month.expenses, data.prevMonth.expenses)} invert /> : undefined} />
              <MiniStat label="Cheklar" value={formatNumber(data.month.count)} hint={`oʻrtacha ${formatShort(data.month.avgCheck)}`} />
              {data.stock && <MiniStat label="Ombor (tannarx)" value={formatShort(data.stock.value)} hint={`${formatNumber(data.stock.products)} xil tovar`} />}
            </div>
          </Card>

        </div>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2 xl:grid-cols-3">
        {data.hours && (
          <Card title="Bugun soatlar boʻyicha" className="xl:col-span-1">
            <HourBars hours={data.hours} />
          </Card>
        )}
        <Card title="Bugun eng koʻp sotilgan">
          {top.length ? (
            <ShareBars rows={top.map((r) => ({ key: r.name + r.unit, name: `${r.name} · ${r.qty} ${r.unit}`, revenue: r.revenue, share: (r.revenue / topSum) * 100 }))} />
          ) : (
            <p className="text-[14px] text-muted">Bugun hali sotuv yoʻq</p>
          )}
        </Card>
        <Card title="Oxirgi cheklar" actions={can("sales") ? <Link href="/sales" className="-my-2 inline-flex h-10 items-center rounded-full px-3 text-[13px] text-muted hover:bg-sunken hover:text-ink">Hammasi</Link> : undefined}>
          {data.recent?.length ? (
            <ul className="flex flex-col">
              {data.recent.map((r) => (
                <li key={r.id} className="flex items-center gap-3 border-b border-line/50 py-2 text-[14px] last:border-0">
                  <span className="grid size-9 shrink-0 place-items-center rounded-full bg-sunken text-[11px] font-semibold text-muted">{formatTime(r.createdAt)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">
                      № {r.number}
                      {r.customer && <span className="text-muted"> · {r.customer}</span>}
                    </span>
                    <span className="block text-[12px] text-muted">{METHOD[r.method] ?? r.method}</span>
                  </span>
                  <span className={cn("text-price shrink-0 font-medium", r.status !== "completed" && "text-muted line-through")}>{formatNumber(r.total)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-[14px] text-muted">Hali sotuv yoʻq</p>
          )}
        </Card>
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
        {can("customers") && <Card
          title={
            <span className="flex items-center gap-2">
              <UserRound className="size-4 text-warn" /> Muddati oʻtgan qarzlar
            </span>
          }
          actions={<Link href="/customers?overdue=1" className="-my-2 inline-flex h-10 items-center rounded-full px-3 text-[13px] text-muted hover:bg-sunken hover:text-ink">Hammasi</Link>}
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
        </Card>}
      </div>
      {(data.alerts.fiscalPending > 0 || data.alerts.fiscalReturnsPending > 0) && (
        <p className="neu-inset mt-6 flex flex-wrap items-center gap-2 rounded-2xl px-4 py-3 text-[14px] text-warn">
          <AlertTriangle className="size-4" />
          {data.alerts.fiscalPending > 0 && <>{data.alerts.fiscalPending} ta chek ERA (fiskal) apparatida urilmagan yoki biriktirilmagan.</>}
          {data.alerts.fiscalReturnsPending > 0 && <>{data.alerts.fiscalReturnsPending} ta qaytarish ERA&apos;da urilmagan.</>}{" "}
          <Link href={data.alerts.fiscalPending?"/sales?fiscal=pending":"/sales?fiscal=pending&tab=returns"} className="underline">
            Koʻrish
          </Link>
        </p>
      )}
    </>
  );
}

const METHOD: Record<string, string> = { cash: "Naqd", card: "Karta", transfer: "Oʻtkazma", credit: "Nasiya", mixed: "Aralash toʻlov" };

/** Soatlik ustunlar: bugungi savdo (to'liq ustun) va davrdagi o'rtacha kun (ingichka chiziq). */
function HourBars({ hours }: { hours: { hour: number; today: number; count: number; avg: number }[] }) {
  const active = hours.filter((h) => h.today || h.avg);
  const from = Math.min(8, ...active.map((h) => h.hour));
  const to = Math.max(20, ...active.map((h) => h.hour));
  const shown = hours.filter((h) => h.hour >= from && h.hour <= to);
  const max = Math.max(1, ...shown.map((h) => Math.max(Math.abs(h.today), Math.abs(h.avg))));
  const now = new Date().getHours();
  const peak = shown.reduce((b, h) => (h.today > b.today ? h : b), shown[0]);
  return (
    <div>
      <div className="flex h-40 items-end gap-1" role="img" aria-label="Bugungi savdo soatlar boʻyicha">
        {shown.map((h) => (
          <div key={h.hour} className="group relative flex h-full flex-1 flex-col justify-end" title={`${h.hour}:00 — ${formatNumber(h.today)} soʻm, ${h.count} chek · oʻrtacha ${formatNumber(h.avg)}`}>
            <span className="absolute inset-x-0 border-t-2 border-dashed border-muted/50" style={{ bottom: `${(Math.abs(h.avg) / max) * 100}%` }} aria-hidden />
            <span
              className={cn("bar-grow w-full rounded-t-md transition-opacity group-hover:opacity-80", h.hour === now ? "opacity-100" : "opacity-85")}
              style={{ height: `${Math.max(h.today ? 3 : 0, (Math.abs(h.today) / max) * 100)}%`, background: h.today < 0 ? "var(--sale)" : h.hour === now ? "var(--series-1)" : "color-mix(in oklab, var(--series-1) 55%, transparent)" }}
            />
          </div>
        ))}
      </div>
      <div className="mt-1.5 flex gap-1 text-[10.5px] text-muted">
        {shown.map((h) => (
          <span key={h.hour} className="flex-1 text-center tabular-nums">
            {h.hour % 2 === 0 ? h.hour : ""}
          </span>
        ))}
      </div>
      <p className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm" style={{ background: "var(--series-1)" }} /> bugun
        </span>
        <span className="flex items-center gap-1.5">
          <span className="w-4 border-t-2 border-dashed border-muted/60" /> oʻrtacha kun
        </span>
        {peak && peak.today > 0 && <span>eng faol: {peak.hour}:00 ({formatShort(peak.today)})</span>}
      </p>
    </div>
  );
}

function MiniStat({ label, value, hint, extra }: { label: string; value: React.ReactNode; hint?: string; extra?: React.ReactNode }) {
  return (
    <div className="mini-stat neu-inset rounded-2xl" title={hint}>
      <p className="flex items-center justify-between gap-2 text-[12px] text-muted">
        {label}
        {extra}
      </p>
      <p className="metric-value text-price">{value}</p>
      {hint && <p className="metric-hint text-muted">{hint}</p>}
    </div>
  );
}
