"use client";

import { useRef, useState } from "react";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, FileText, Info, XCircle } from "lucide-react";
import { api, download } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDate, formatDateTime, formatNumber, formatPrice, formatShort } from "@/lib/utils";
import { Delta, Heatmap, ShareBars, pct } from "@/components/charts";
import { Clock, FlowChart, Gauge, Sparkline, Strip, Treemap, seriesColor, type GaugeSpec } from "@/components/insight-charts";
import { Button, Card, Empty, ErrorNote, Loading, Segmented, Table, Td, Th, useToast, type Range } from "@/components/ui";

// ---------------------------------------------------------------- turlar (backend: app/insights.py)

export type Kind = "money" | "int" | "num" | "pct" | "text" | "date" | "datetime";
type Kpi = { key: string; label: string; value: number | null; kind: Kind; prev: number | null; invert: boolean; hint: string; spark?: string };
type Point = { date: string; value: number };
type Series = { key: string; label: string; kind: Kind; points: Point[]; prev?: Point[] };
type Row = { name: string; value: number; share: number; hint: string };
type Breakdown = { key: string; title: string; kind: Kind; chart: "donut" | "bars" | "columns" | "treemap" | "strip" | "clock"; rows: Row[] };
type TableData = { key: string; title: string; columns: { label: string; kind: Kind }[]; rows: (string | number | null)[][]; totals: (string | number | null)[] | null };
type Fact = { tone: "ok" | "warn" | "bad" | "info"; text: string };
export type SectionData = { key: string; title: string; from: string; to: string; prevFrom: string; prevTo: string; kpis: Kpi[]; series: Series[]; breakdowns: Breakdown[]; heatmap: number[][] | null; tables: TableData[]; facts: Fact[]; gauges?: GaugeSpec[] };

export const SECTION_TABS = [
  { value: "sales", label: "Sotuvlar" },
  { value: "receipts", label: "Cheklar" },
  { value: "money", label: "Pul va xarajatlar" },
  { value: "suppliers", label: "Yetkazib beruvchilar" },
  { value: "counts", label: "Inventarizatsiya" },
  { value: "writeoffs", label: "Hisobdan chiqarish" },
  { value: "customers", label: "Mijozlar" },
  { value: "stock", label: "Ombor" },
] as const;
export type SectionKey = (typeof SECTION_TABS)[number]["value"];

const color = seriesColor;

export function fmt(v: string | number | null | undefined, kind: Kind) {
  if (v === null || v === undefined || v === "") return "—";
  if (kind === "money") return formatPrice(Number(v));
  if (kind === "int" || kind === "num") return formatNumber(Number(v));
  if (kind === "pct") return `${Number(v).toFixed(1)}%`;
  if (kind === "datetime") return formatDateTime(String(v));
  if (kind === "date") return formatDate(String(v));
  return String(v);
}
const short = (v: number, kind: Kind) => (kind === "money" ? formatShort(v) : kind === "pct" ? `${v.toFixed(0)}%` : formatShort(v));

// ---------------------------------------------------------------- bo'lim hisoboti

export function SectionReport({ section, range }: { section: SectionKey; range: Range }) {
  const { data, error, loading } = useData(() => api.get<SectionData>(`/api/reports/section/${section}`, { from: range.from, to: range.to }), [section, range.from, range.to]);
  if (error) return <ErrorNote message={error} />;
  if (!data || (loading && data.key !== section)) return <Loading rows={6} />;
  const gauges = data.gauges ?? [];
  return (
    <div className={cn("flex flex-col gap-6 transition-opacity duration-300", loading && "opacity-60")}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[13px] text-muted">
          {formatDate(data.from)} — {formatDate(data.to)} · solishtirish: {formatDate(data.prevFrom)} — {formatDate(data.prevTo)}
        </p>
        <ExportPair section={section} range={range} />
      </div>
      <KpiGrid kpis={data.kpis.filter((k) => !gauges.some((g) => g.kpi === k.key))} series={data.series} />
      {gauges.length > 0 ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[260px_1fr]">
          <div className="flex flex-col gap-3">
            {gauges.map((g) => {
              const k = data.kpis.find((x) => x.key === g.kpi);
              return k && k.value !== null ? <Gauge key={g.kpi} label={k.label} value={k.value} spec={g} /> : null;
            })}
          </div>
          {data.facts.length > 0 && <Facts facts={data.facts} />}
        </div>
      ) : (
        data.facts.length > 0 && <Facts facts={data.facts} />
      )}
      {data.series.length > 0 && <Trends series={data.series} />}
      {data.heatmap && (
        <Card title="Xaridorlar qachon koʻp keladi" actions={<span className="text-[12px] text-muted">hafta kuni × soat, cheklar soni</span>}>
          <Heatmap data={data.heatmap} />
        </Card>
      )}
      {data.breakdowns.some((b) => b.rows.some((r) => r.value)) && (
        <div className="grid gap-6 lg:grid-cols-2">
          {data.breakdowns
            .filter((b) => b.rows.some((r) => r.value))
            .map((b) => (
              <Card key={b.key} title={b.title} className={(b.chart === "columns" && b.rows.length > 12) || b.chart === "treemap" ? "lg:col-span-2" : undefined}>
                <BreakdownChart b={b} />
              </Card>
            ))}
        </div>
      )}
      {data.tables.map((t) => (
        <DataTable key={t.key} t={t} />
      ))}
    </div>
  );
}

function BreakdownChart({ b }: { b: Breakdown }) {
  const f = (v: number) => fmt(v, b.kind);
  switch (b.chart) {
    case "donut":
      return <Donut rows={b.rows} kind={b.kind} />;
    case "columns":
      return <Columns rows={b.rows} kind={b.kind} />;
    case "treemap":
      return <Treemap rows={b.rows} format={f} />;
    case "strip":
      return <Strip rows={b.rows} format={f} />;
    case "clock":
      return <Clock rows={b.rows} format={(v) => `${formatNumber(v)} ta chek`} />;
    default:
      return <ShareBars rows={b.rows.map((r) => ({ key: r.name, name: r.name, revenue: r.value, share: r.share }))} value={(r) => fmt(r.revenue, b.kind)} />;
  }
}

function ExportPair({ section, range }: { section: string; range: Range }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const get = async (format: "pdf" | "xlsx") => {
    setBusy(format);
    try {
      await download(`/api/reports/section/${section}`, { from: range.from, to: range.to, format }, `hisobot-${section}.${format}`);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="flex gap-2">
      <Button variant="soft" className="h-9 px-4" busy={busy === "pdf"} onClick={() => get("pdf")}>
        {busy !== "pdf" && <FileText />} PDF
      </Button>
      <Button variant="soft" className="h-9 px-4" busy={busy === "xlsx"} onClick={() => get("xlsx")}>
        {busy !== "xlsx" && <FileSpreadsheet />} Excel
      </Button>
    </div>
  );
}

// ---------------------------------------------------------------- KPI

function KpiGrid({ kpis, series }: { kpis: Kpi[]; series: Series[] }) {
  return (
    <div className="stagger grid grid-cols-2 gap-3 md:grid-cols-4">
      {kpis.map((k) => (
        <div key={k.key} className="neu lift min-w-0 rounded-[20px] p-4">
          <p className="truncate text-[12.5px] text-muted" title={k.label}>
            {k.label}
          </p>
          <p className="text-price text-title mt-1 truncate text-[21px]" title={fmt(k.value, k.kind)}>
            {fmt(k.value, k.kind)}
          </p>
          <div className="mt-1 flex min-h-[18px] items-center gap-2 text-[12px] text-muted">
            {k.prev !== null && k.prev !== undefined && k.value !== null && k.kind !== "pct" && k.prev > 0 ? (
              <>
                <Delta value={pct(k.value, k.prev)} invert={k.invert} />
                <span className="truncate">oldingi: {fmt(k.prev, k.kind)}</span>
              </>
            ) : k.kind === "pct" && k.prev !== null && k.value !== null ? (
              <span className="truncate">
                oldingi: {fmt(k.prev, "pct")} ({k.value - k.prev >= 0 ? "+" : ""}
                {(k.value - k.prev).toFixed(1)} p.p.)
              </span>
            ) : (
              <span className="truncate">{k.hint}</span>
            )}
          </div>
          {k.spark && <Sparkline points={series.find((s) => s.key === k.spark)?.points ?? []} invert={k.invert} />}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- xulosalar

const FACT_ICON = { ok: CheckCircle2, warn: AlertTriangle, bad: XCircle, info: Info };
const FACT_TONE = { ok: "text-ok", warn: "text-warn", bad: "text-sale", info: "text-muted" };
const FACT_LABEL = { ok: "Yaxshi", warn: "Diqqat", bad: "Muammo", info: "Maʼlumot" };

function Facts({ facts }: { facts: Fact[] }) {
  return (
    <Card title="Xulosalar">
      <ul className="stagger grid gap-2 md:grid-cols-2">
        {facts.map((f, i) => {
          const Icon = FACT_ICON[f.tone];
          return (
            <li key={i} className="neu-inset flex items-start gap-3 rounded-2xl px-4 py-3 text-[14px]">
              <Icon className={cn("mt-0.5 size-4 shrink-0", FACT_TONE[f.tone])} aria-label={FACT_LABEL[f.tone]} />
              <span>{f.text}</span>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// ---------------------------------------------------------------- trendlar

function Trends({ series }: { series: Series[] }) {
  const inflow = series.find((x) => x.key === "in");
  const outflow = series.find((x) => x.key === "out");
  const flow = inflow && outflow && inflow.points.length > 1;
  const options = [...(flow ? [{ value: "flow", label: "Kirim va chiqim" }] : []), ...series.filter((x) => !flow || (x.key !== "in" && x.key !== "out")).map((x) => ({ value: x.key, label: x.label }))];
  const [active, setActive] = useState(options[0].value);
  if (flow && active === "flow") {
    const net = inflow.points.reduce((a, p) => a + p.value, 0) - outflow.points.reduce((a, p) => a + p.value, 0);
    return (
      <Card title={<Segmented label="Grafik" value={active} onChange={setActive} options={options} />} actions={<span className="text-price text-[13px] text-muted">Sof: {fmt(net, "money")}</span>}>
        <FlowChart inflow={inflow.points} outflow={outflow.points} format={(v) => fmt(v, "money")} short={(v) => short(v, "money")} />
      </Card>
    );
  }
  const s = series.find((x) => x.key === active) ?? series[0];
  const total = s.points.reduce((a, p) => a + p.value, 0);
  const isLevel = s.key === "balance" || s.key === "avg"; // qoldiq va o'rtacha — yig'ilmaydi
  return (
    <Card
      title={options.length > 1 ? <Segmented label="Grafik" value={s.key} onChange={setActive} options={options} /> : s.label}
      actions={!isLevel && <span className="text-price text-[13px] text-muted">Jami: {fmt(total, s.kind)}</span>}
    >
      <TrendChart key={s.key} s={s} />
    </Card>
  );
}

/** Kunlik qator: joriy davr (chiziq + maydon) va oldingi davr (uzuq chiziq), bitta o'q. Kursor bo'yicha tooltip. */
function TrendChart({ s, height = 240 }: { s: Series; height?: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const pts = s.points;
  const prev = s.prev && s.prev.length === pts.length ? s.prev : null;
  const W = 1000;
  const H = 100;
  const all = [...pts.map((p) => p.value), ...(prev?.map((p) => p.value) ?? [])];
  const max = Math.max(1, ...all) * 1.08;
  const min = Math.min(0, ...all) * 1.08;
  const x = (i: number) => (pts.length <= 1 ? W / 2 : (i / (pts.length - 1)) * W);
  const y = (v: number) => H - ((v - min) / (max - min || 1)) * H;
  const path = (arr: Point[]) => arr.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(2)}`).join("");
  const line = path(pts);
  const area = pts.length ? `${line}L${x(pts.length - 1).toFixed(1)},${y(0).toFixed(2)}L${x(0).toFixed(1)},${y(0).toFixed(2)}Z` : "";
  const ticks = [max, (max + min) / 2, min];
  const every = Math.max(1, Math.ceil(pts.length / 8));
  const dm = (d: string) => `${d.slice(8, 10)}.${d.slice(5, 7)}`;
  const onMove = (e: React.PointerEvent) => {
    const r = ref.current?.getBoundingClientRect();
    if (!r || !pts.length) return;
    setHover(Math.round(Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * (pts.length - 1)));
  };
  if (pts.length === 1) {
    return (
      <p className="neu-inset rounded-2xl px-4 py-6 text-center text-[14px] text-muted">
        Bir kunlik davr: <span className="text-price font-medium text-ink">{fmt(pts[0].value, s.kind)}</span>
        {prev && <> · oldingi kun: {fmt(prev[0].value, s.kind)}</>}
      </p>
    );
  }
  const a = hover !== null ? pts[hover] : null;
  return (
    <div role="img" aria-label={`${s.label}: kunlik grafik`}>
      {prev && (
        <div className="mb-3 flex items-center gap-4 text-[12px] text-muted">
          <span className="flex items-center gap-1.5">
            <span className="h-0.5 w-5 rounded-full" style={{ background: "var(--series-1)" }} /> Joriy davr
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-0 w-5 border-t-2 border-dashed border-muted" /> Oldingi davr
          </span>
        </div>
      )}
      <div className="grid grid-cols-[52px_1fr] gap-2">
        <div className="text-price relative text-right text-[11.5px] text-muted" style={{ height }} aria-hidden>
          {ticks.map((t, i) => (
            <span key={i} className="absolute right-0 -translate-y-1/2" style={{ top: `${(i / (ticks.length - 1)) * 100}%` }}>
              {short(Math.round(t), s.kind)}
            </span>
          ))}
        </div>
        <div ref={ref} className="relative touch-none" style={{ height }} onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)}>
          {ticks.map((_, i) => (
            <span key={i} aria-hidden className="absolute inset-x-0 h-px bg-line" style={{ top: `${(i / (ticks.length - 1)) * 100}%` }} />
          ))}
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
            <defs>
              <linearGradient id={`grad-${s.key}`} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor="var(--series-1)" stopOpacity="0.22" />
                <stop offset="100%" stopColor="var(--series-1)" stopOpacity="0" />
              </linearGradient>
            </defs>
            {prev && <path d={path(prev)} className="fill-none stroke-muted" strokeWidth={1.5} strokeDasharray="5 4" vectorEffect="non-scaling-stroke" opacity={0.7} />}
            <path d={area} fill={`url(#grad-${s.key})`} className="chart-draw-area" />
            <path d={line} fill="none" stroke="var(--series-1)" strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" className="chart-draw" />
          </svg>
          {a && hover !== null && (
            <>
              <span aria-hidden className="absolute inset-y-0 w-px bg-ink/30" style={{ left: `${(x(hover) / W) * 100}%` }} />
              <span aria-hidden className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-[var(--surface-raised)]" style={{ left: `${(x(hover) / W) * 100}%`, top: `${(y(a.value) / H) * 100}%`, background: "var(--series-1)" }} />
              <div className="neu pointer-events-none absolute top-1 z-10 rounded-2xl px-3 py-2 text-[12px] whitespace-nowrap" style={{ left: `${(x(hover) / W) * 100}%`, transform: `translateX(${hover > pts.length / 2 ? "calc(-100% - 10px)" : "10px"})` }}>
                <span className="block text-muted">{formatDate(a.date)}</span>
                <span className="text-price block font-medium">{fmt(a.value, s.kind)}</span>
                {prev && (
                  <span className="block text-muted">
                    oldingi ({dm(prev[hover].date)}): {fmt(prev[hover].value, s.kind)}
                  </span>
                )}
              </div>
            </>
          )}
        </div>
        <span />
        <div className="relative h-4">
          {pts.map((p, i) =>
            i % every === 0 || i === pts.length - 1 ? (
              <span key={p.date} className="text-price absolute -translate-x-1/2 text-[11.5px] whitespace-nowrap text-muted" style={{ left: `${(x(i) / W) * 100}%` }}>
                {dm(p.date)}
              </span>
            ) : null,
          )}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- donut

/** Ulushlar: halqa + ro'yxat (rang yonida nom, qiymat va foiz matnda — rangga tayanilmaydi). */
function Donut({ rows, kind }: { rows: Row[]; kind: Kind }) {
  const [hover, setHover] = useState<number | null>(null);
  const items = rows.filter((r) => r.value > 0);
  const total = items.reduce((a, r) => a + r.value, 0);
  const R = 42;
  const C = 2 * Math.PI * R;
  const gap = items.length > 1 ? 1.2 : 0; // bo'laklar orasida yupqa yuza oralig'i
  const starts = items.map((_, i) => items.slice(0, i).reduce((a, r) => a + (r.value / total) * C, 0));
  const active = hover !== null ? items[hover] : null;
  return (
    <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-start">
      <div className="relative size-44 shrink-0">
        <svg viewBox="0 0 100 100" className="size-full -rotate-90">
          <circle cx="50" cy="50" r={R} fill="none" stroke="var(--surface-sunken)" strokeWidth="12" />
          {items.map((r, i) => {
            const dash = Math.max(0, (r.value / total) * C - gap);
            return (
              <circle
                key={r.name}
                cx="50"
                cy="50"
                r={R}
                fill="none"
                stroke={color(i, r.name)}
                strokeWidth={hover === i ? 15 : 12}
                strokeDasharray={`${dash} ${C - dash}`}
                strokeDashoffset={-starts[i]}
                className="donut-seg cursor-pointer transition-[stroke-width] duration-200"
                onMouseEnter={() => setHover(i)}
                onMouseLeave={() => setHover(null)}
              />
            );
          })}
        </svg>
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center">
          <div className="max-w-[110px]">
            <p className="truncate text-[11.5px] text-muted">{active ? active.hint || active.name : "Jami"}</p>
            <p className="text-price text-[15px] font-medium">{short(active ? active.value : total, kind)}</p>
            {active && <p className="text-price text-[11.5px] text-muted">{active.share.toFixed(1)}%</p>}
          </div>
        </div>
      </div>
      <ul className="flex w-full min-w-0 flex-col gap-1.5">
        {items.map((r, i) => (
          <li key={r.name} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} className={cn("flex items-center gap-2.5 rounded-xl px-2 py-1.5 text-[13.5px] transition-colors", hover === i && "bg-sunken")}>
            <span className="size-2.5 shrink-0 rounded-full" style={{ background: color(i, r.name) }} aria-hidden />
            <span className="min-w-0 flex-1 truncate">{r.hint || r.name}</span>
            <span className="text-price shrink-0">{fmt(r.value, kind)}</span>
            <span className="text-price w-12 shrink-0 text-right text-[12px] text-muted">{r.share.toFixed(1)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- ustunlar

/** Vertikal ustunlar (soatlar, hafta kunlari, chek o'lchamlari): bitta rang, tepasi yumaloq, hover'da qiymat. */
function Columns({ rows, kind }: { rows: Row[]; kind: Kind }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  const peak = rows.reduce((best, r, i) => (r.value > rows[best].value ? i : best), 0);
  const a = hover !== null ? rows[hover] : rows[peak];
  return (
    <div>
      <p className="mb-3 h-5 text-[13px] text-muted">
        {a && a.value > 0 ? (
          <>
            {hover === null && "Eng yuqori: "}
            <span className="font-medium text-ink">{a.hint || a.name}</span> — <span className="text-price">{fmt(a.value, kind)}</span> ({a.share.toFixed(1)}%)
          </>
        ) : (
          "Maʼlumot yoʻq"
        )}
      </p>
      <div className="flex h-40 items-end gap-[3px]" onMouseLeave={() => setHover(null)}>
        {rows.map((r, i) => (
          <div key={r.name} className="flex h-full min-w-0 flex-1 cursor-default flex-col items-center justify-end gap-1.5" onMouseEnter={() => setHover(i)}>
            <span
              className="bar-grow w-full max-w-10 rounded-t-[4px] transition-opacity duration-150"
              style={{ height: `${r.value > 0 ? Math.max(2, (r.value / max) * 100) : 0}%`, background: "var(--series-1)", opacity: hover === null || hover === i ? 1 : 0.45 }}
            />
            <span className={cn("max-w-full truncate text-[11.5px]", hover === i ? "text-ink" : "text-muted")}>{r.name}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- jadval

function DataTable({ t }: { t: TableData }) {
  const [all, setAll] = useState(false);
  const LIMIT = 15;
  const rows = all ? t.rows : t.rows.slice(0, LIMIT);
  const numeric = (k: Kind) => k === "money" || k === "int" || k === "num" || k === "pct";
  return (
    <Card title={t.title} actions={<span className="text-[12px] text-muted">{t.rows.length} qator</span>}>
      {!t.rows.length ? (
        <Empty>Maʼlumot yoʻq</Empty>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                {t.columns.map((c) => (
                  <Th key={c.label} right={numeric(c.kind)}>
                    {c.label}
                  </Th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, i) => (
                <tr key={i}>
                  {r.map((v, j) => (
                    <Td key={j} right={numeric(t.columns[j].kind)} className={cn(j === 0 ? "max-w-72 truncate font-medium" : "", t.columns[j].kind === "datetime" && "whitespace-nowrap text-muted", typeof v === "number" && v < 0 && "text-sale")}>
                      {fmt(v, t.columns[j].kind)}
                    </Td>
                  ))}
                </tr>
              ))}
            </tbody>
            {t.totals && (
              <tfoot>
                <tr className="font-medium">
                  {t.totals.map((v, j) => (
                    <Td key={j} right={numeric(t.columns[j].kind)}>
                      {v === null || v === "" ? "" : fmt(v, j === 0 ? "text" : t.columns[j].kind)}
                    </Td>
                  ))}
                </tr>
              </tfoot>
            )}
          </Table>
          {t.rows.length > LIMIT && (
            <div className="mt-3 flex justify-center">
              <Button variant="ghost" className="h-9" onClick={() => setAll((v) => !v)}>
                {all ? "Qisqartirish" : `Hammasini koʻrsatish (${t.rows.length})`}
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}
