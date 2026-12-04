"use client";

import { useId, useRef, useState } from "react";
import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import { cn, formatPrice, formatShort } from "@/lib/utils";

const dayMonthFmt = new Intl.DateTimeFormat("ru-RU", { day: "2-digit", month: "2-digit" });
/** "2026-11-24" mahalliy sana sifatida (new Date("YYYY-MM-DD") UTC bo'lib, ba'zi vaqt mintaqalarida bir kun oldingi sanani ko'rsatardi) */
const dayMonth = {
  format(d: string) {
    const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
    return dayMonthFmt.format(m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(d));
  },
};

/** O'zgarish belgisi: rang + strelka + ishora, faqat rangga tayanmaydi. */
export function Delta({ value, invert, className }: { value: number | null | undefined; invert?: boolean; className?: string }) {
  if (value === null || value === undefined) return <span className={cn("text-[12px] text-muted", className)}>—</span>;
  const up = value > 0;
  const flat = Math.abs(value) < 0.5;
  const good = invert ? !up : up;
  const Icon = flat ? Minus : up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={cn("text-price inline-flex items-center gap-0.5 text-[12px] font-medium", flat ? "text-muted" : good ? "text-ok" : "text-sale", className)}>
      <Icon className="size-3.5" />
      {up ? "+" : ""}
      {value.toFixed(Math.abs(value) >= 100 ? 0 : 1)}%
    </span>
  );
}

export function pct(current: number, previous: number) {
  return previous > 0 ? ((current - previous) / previous) * 100 : null;
}

type Point = { date: string; value: number; sub?: string };
type Series = { points: Point[]; label: string; color?: string; dashed?: boolean };

/** «Chiroyli» shkala qadami: 1, 2, 2.5, 5 × 10ⁿ */
function niceTicks(min: number, max: number, count = 4) {
  const span = Math.max(1, max - min);
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) ?? 10 * mag;
  const lo = Math.floor(min / step) * step;
  const hi = Math.ceil(max / step) * step;
  const out: number[] = [];
  for (let v = hi; v >= lo - step / 2; v -= step) out.push(Math.round(v));
  return { lo, hi: hi === lo ? lo + step : hi, ticks: out };
}

/** Monoton kubik egri chiziq (Fritsch–Carlson): silliq, lekin nuqtalardan oshib ketmaydi. */
function smoothPath(pts: [number, number][]) {
  const n = pts.length;
  if (n === 0) return "";
  if (n < 3) return pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(2)}`).join("");
  const dx: number[] = [];
  const m: number[] = [];
  for (let i = 0; i < n - 1; i++) {
    dx.push(pts[i + 1][0] - pts[i][0]);
    m.push((pts[i + 1][1] - pts[i][1]) / (dx[i] || 1));
  }
  const t: number[] = [m[0]];
  for (let i = 1; i < n - 1; i++) t.push(m[i - 1] * m[i] <= 0 ? 0 : (m[i - 1] + m[i]) / 2);
  t.push(m[n - 2]);
  for (let i = 0; i < n - 1; i++) {
    if (m[i] === 0) {
      t[i] = 0;
      t[i + 1] = 0;
      continue;
    }
    const a = t[i] / m[i];
    const b = t[i + 1] / m[i];
    const h = a * a + b * b;
    if (h > 9) {
      const k = 3 / Math.sqrt(h);
      t[i] = k * a * m[i];
      t[i + 1] = k * b * m[i];
    }
  }
  let d = `M${pts[0][0].toFixed(1)},${pts[0][1].toFixed(2)}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    d += `C${(pts[i][0] + h).toFixed(1)},${(pts[i][1] + t[i] * h).toFixed(2)} ${(pts[i + 1][0] - h).toFixed(1)},${(pts[i + 1][1] - t[i + 1] * h).toFixed(2)} ${pts[i + 1][0].toFixed(1)},${pts[i + 1][1].toFixed(2)}`;
  }
  return d;
}

/**
 * Chiziqli grafik: silliq egri chiziq, gradient maydon, ixtiyoriy ikkinchi qator (masalan foyda yoki o'tgan davr),
 * o'rtacha qiymat chizig'i, eng yuqori nuqta belgisi. Kursor bo'yicha vertikal chiziq va tooltip.
 */
export function LineChart({
  points,
  format = formatPrice,
  height = 240,
  label,
  name = "Qiymat",
  color = "var(--series-1)",
  second,
  average = true,
}: {
  points: Point[];
  format?: (v: number) => string;
  height?: number;
  label: string;
  name?: string;
  color?: string;
  second?: Series;
  average?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const gid = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const W = 1000;
  const H = 100;
  const all = [...points.map((p) => p.value), ...(second?.points.map((p) => p.value) ?? [])];
  // Qiymat manfiy bo'lishi mumkin (qaytarishlar sotuvdan ko'p bo'lgan kun, zarar) — shkala noldan pastga ham kengayadi
  const { lo, hi, ticks } = niceTicks(Math.min(0, ...all), Math.max(1, ...all));
  const x = (i: number) => (points.length <= 1 ? W / 2 : (i / (points.length - 1)) * W);
  const y = (v: number) => H - ((v - lo) / (hi - lo)) * H;
  const main = points.map((p, i) => [x(i), y(p.value)] as [number, number]);
  const line = smoothPath(main);
  const area = points.length ? `${line}L${x(points.length - 1).toFixed(1)},${y(Math.max(lo, 0)).toFixed(2)}L${x(0).toFixed(1)},${y(Math.max(lo, 0)).toFixed(2)}Z` : "";
  const line2 = second ? smoothPath(second.points.map((p, i) => [x(i), y(p.value)] as [number, number])) : "";
  const avg = points.length ? points.reduce((a, p) => a + p.value, 0) / points.length : 0;
  const peak = points.reduce((best, p, i) => (p.value > (points[best]?.value ?? -Infinity) ? i : best), 0);
  const labelEvery = Math.max(1, Math.ceil(points.length / 7));
  const c2 = second?.color ?? "var(--series-2)";

  const onMove = (e: React.PointerEvent) => {
    const rect = ref.current?.getBoundingClientRect();
    if (!rect || points.length === 0) return;
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    setHover(Math.round(ratio * (points.length - 1)));
  };

  const active = hover !== null ? points[hover] : null;
  const pctX = (i: number) => `${(x(i) / W) * 100}%`;
  const pctY = (v: number) => `${(y(v) / H) * 100}%`;

  return (
    <div role="img" aria-label={label}>
      {(second || average) && points.length > 1 && (
        <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
          <span className="flex items-center gap-1.5">
            <span className="h-[3px] w-4 rounded-full" style={{ background: color }} /> {name}
          </span>
          {second && (
            <span className="flex items-center gap-1.5">
              <span className={cn("h-[3px] w-4 rounded-full", second.dashed && "opacity-70")} style={{ background: c2 }} /> {second.label}
            </span>
          )}
          {average && (
            <span className="flex items-center gap-1.5">
              <span className="w-4 border-t border-dashed border-muted" /> oʻrtacha {format(Math.round(avg))}
            </span>
          )}
        </div>
      )}
      <div className="grid grid-cols-[52px_1fr] gap-2">
        <div className="text-price relative text-right text-[11.5px] text-muted" style={{ height }} aria-hidden>
          {ticks.map((t) => (
            <span key={t} className="absolute right-0 -translate-y-1/2" style={{ top: pctY(t) }}>
              {formatShort(t)}
            </span>
          ))}
        </div>
        <div ref={ref} className="relative touch-none" style={{ height }} onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <span key={t} aria-hidden className={cn("absolute inset-x-0 h-px", t === 0 ? "bg-line" : "bg-line/50")} style={{ top: pctY(t) }} />
          ))}
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
            <defs>
              <linearGradient id={`g${gid}`} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor={color} stopOpacity={0.32} />
                <stop offset="100%" stopColor={color} stopOpacity={0} />
              </linearGradient>
            </defs>
            <path d={area} fill={`url(#g${gid})`} className="chart-draw-area" />
            {second && <path d={line2} fill="none" stroke={c2} strokeWidth={2} strokeDasharray={second.dashed ? "5 4" : undefined} vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" className="chart-draw" />}
            <path d={line} fill="none" stroke={color} strokeWidth={2.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" strokeLinecap="round" className="chart-draw" />
          </svg>
          {average && points.length > 1 && <span aria-hidden className="absolute inset-x-0 border-t border-dashed border-muted/60" style={{ top: pctY(avg) }} />}
          {points.length > 1 && points[peak].value > 0 && hover === null && (
            <>
              <span aria-hidden className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface" style={{ left: pctX(peak), top: pctY(points[peak].value), background: color }} />
              <span
                aria-hidden
                className="text-price absolute -translate-y-[calc(100%+8px)] rounded-full bg-raised px-2 py-0.5 text-[11px] font-medium whitespace-nowrap shadow-soft-sm"
                style={{ left: pctX(peak), top: pctY(points[peak].value), transform: `translate(${peak > points.length * 0.8 ? "-100%" : peak < points.length * 0.2 ? "0" : "-50%"}, calc(-100% - 8px))` }}
              >
                ▲ {formatShort(points[peak].value)}
              </span>
            </>
          )}
          {points.length > 0 && hover === null && (
            <span aria-hidden className="absolute size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-[3px] ring-surface" style={{ left: pctX(points.length - 1), top: pctY(points[points.length - 1].value), background: color }} />
          )}
          {active && hover !== null && (
            <>
              <span aria-hidden className="absolute inset-y-0 w-px bg-ink/30" style={{ left: pctX(hover) }} />
              <span aria-hidden className="absolute size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-[3px] ring-surface" style={{ left: pctX(hover), top: pctY(active.value), background: color }} />
              {second?.points[hover] && <span aria-hidden className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface" style={{ left: pctX(hover), top: pctY(second.points[hover].value), background: c2 }} />}
              <div
                className="pointer-events-none absolute top-1 z-10 min-w-36 rounded-2xl bg-raised px-3 py-2 text-[12px] whitespace-nowrap shadow-soft-lg"
                style={{ left: pctX(hover), transform: `translateX(${hover > points.length / 2 ? "calc(-100% - 12px)" : "12px"})` }}
              >
                <span className="block text-muted">{dayMonth.format(active.date)}</span>
                <span className="mt-0.5 flex items-center justify-between gap-3">
                  <span className="flex items-center gap-1.5">
                    <span className="size-2 rounded-full" style={{ background: color }} />
                    {name}
                  </span>
                  <span className="text-price font-semibold">{format(active.value)}</span>
                </span>
                {second?.points[hover] && (
                  <span className="flex items-center justify-between gap-3">
                    <span className="flex items-center gap-1.5">
                      <span className="size-2 rounded-full" style={{ background: c2 }} />
                      {second.label}
                    </span>
                    <span className="text-price">{format(second.points[hover].value)}</span>
                  </span>
                )}
                {active.sub && <span className="mt-0.5 block text-muted">{active.sub}</span>}
              </div>
            </>
          )}
        </div>
        <span />
        <div className="relative h-4">
          {points.map((p, i) =>
            i % labelEvery === 0 || i === points.length - 1 ? (
              <span key={p.date} className="text-price absolute -translate-x-1/2 text-[11.5px] text-muted" style={{ left: pctX(i) }}>
                {dayMonth.format(p.date)}
              </span>
            ) : null,
          )}
        </div>
      </div>
    </div>
  );
}

/** Ulush ustunlari: bitta rang (kattalik), qiymat va nom matnda. */
export function ShareBars({
  rows,
  value = (r) => formatPrice(r.revenue),
}: {
  rows: { key: string; name: string; revenue: number; share: number; growth?: number | null; qty?: number }[];
  value?: (r: { key: string; revenue: number; qty?: number }) => string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.revenue));
  return (
    <ul className="flex flex-col gap-3.5">
      {rows.map((r) => (
        <li key={r.key}>
          <div className="flex items-baseline justify-between gap-3 text-[14px]">
            <span className="min-w-0 truncate">{r.name}</span>
            <span className="flex shrink-0 items-baseline gap-2">
              <span className="text-price">{value(r)}</span>
              {r.growth !== undefined && <Delta value={r.growth} />}
            </span>
          </div>
          <div className="mt-1.5 flex items-center gap-2">
            <span className="neu-inset h-2 flex-1 overflow-hidden rounded-full">
              <span className="block h-full rounded-full bg-ink" style={{ width: `${(Math.max(0, r.revenue) / max) * 100}%` }} />
            </span>
            <span className="text-price w-11 text-right text-[12px] text-muted">{r.share.toFixed(1)}%</span>
          </div>
        </li>
      ))}
    </ul>
  );
}

const weekdays = ["Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"];

/** Faollik darajasi (GitHub uslubi): 0 — bo'sh, 1–4 — kvartillar bo'yicha. Eng kam faol katak ham ko'rinadi. */
export function heatLevel(v: number, max: number) {
  if (v <= 0 || max <= 0) return 0;
  return Math.min(4, Math.max(1, Math.ceil((v / max) * 4)));
}
const HEAT = ["var(--heat-0)", "var(--heat-1)", "var(--heat-2)", "var(--heat-3)", "var(--heat-4)"];

/** Hafta kuni × soat: cheklar soni, GitHub faollik xaritasi kabi yashil shkala. */
export function Heatmap({ data, unit = "ta chek" }: { data: number[][]; unit?: string }) {
  const [hover, setHover] = useState<{ d: number; h: number } | null>(null);
  const max = Math.max(0, ...data.flat());
  const current = hover ? data[hover.d][hover.h] : null;
  const total = data.flat().reduce((a, v) => a + v, 0);
  // Eng gavjum vaqt — matnda ham (rangni ko'ra olmaydiganlar uchun)
  let peak: { d: number; h: number; v: number } | null = null;
  data.forEach((row, d) => row.forEach((v, h) => (!peak || v > peak.v) && v > 0 && (peak = { d, h, v })));
  const p = peak as { d: number; h: number; v: number } | null;

  return (
    <div>
      <div className="mb-3 flex min-h-5 flex-wrap items-center justify-between gap-2 text-[13px] text-muted">
        <span>
          {hover ? (
            <>
              {weekdays[hover.d]}, {String(hover.h).padStart(2, "0")}:00–{String(hover.h + 1).padStart(2, "0")}:00 — <span className="text-price font-medium text-ink">{current} {unit}</span>
            </>
          ) : p ? (
            <>
              Eng gavjum: <span className="font-medium text-ink">{weekdays[p.d]}, {String(p.h).padStart(2, "0")}:00</span> ({p.v} {unit})
            </>
          ) : (
            "Bu davrda chek yoʻq"
          )}
        </span>
        <span className="text-price text-[12px]">Jami: {total}</span>
      </div>
      <div className="scrollbar-none overflow-x-auto">
        <div className="grid min-w-[560px] grid-cols-[28px_repeat(24,1fr)] gap-[3px]" onMouseLeave={() => setHover(null)}>
          <span />
          {Array.from({ length: 24 }, (_, h) => (
            <span key={h} className="text-price text-center text-[11.5px] text-muted">
              {h % 3 === 0 ? h : ""}
            </span>
          ))}
          {data.map((row, d) => (
            <div key={d} className="contents">
              <span className="text-[11.5px] leading-5 text-muted">{weekdays[d]}</span>
              {row.map((v, h) => (
                <span
                  key={h}
                  onMouseEnter={() => setHover({ d, h })}
                  title={`${weekdays[d]} ${h}:00 — ${v}`}
                  className={cn("h-5 rounded-[4px] outline-1 -outline-offset-1 outline-black/5 transition-transform duration-150 dark:outline-white/5", hover?.d === d && hover?.h === h && "scale-110 ring-2 ring-ink")}
                  style={{ backgroundColor: HEAT[heatLevel(v, max)] }}
                />
              ))}
            </div>
          ))}
        </div>
      </div>
      <div className="mt-3 flex items-center justify-end gap-1.5 text-[11.5px] text-muted">
        Kam
        {HEAT.map((c) => (
          <span key={c} className="size-3 rounded-[3px] outline-1 -outline-offset-1 outline-black/5 dark:outline-white/5" style={{ backgroundColor: c }} />
        ))}
        Koʻp
      </div>
    </div>
  );
}

/** Sparkline o'rniga oddiy ustunchalar: o'lchamlar taqsimoti. */
export function SizeBars({ sizes }: { sizes: { size: string; qty: number }[] }) {
  const max = Math.max(1, ...sizes.map((s) => s.qty));
  const total = sizes.reduce((a, s) => a + s.qty, 0) || 1;
  return (
    <div className="flex h-28 items-end gap-[2px]">
      {sizes.map((s) => (
        <div key={s.size} className="group flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1" title={`${s.size}: ${s.qty} dona`}>
          <span className="text-price text-[11.5px] text-muted opacity-0 group-hover:opacity-100">{Math.round((s.qty / total) * 100)}%</span>
          <span className="w-full max-w-8 rounded-t-[4px] bg-ink" style={{ height: `${Math.max(3, (s.qty / max) * 72)}%` }} />
          <span className="max-w-full truncate text-[11.5px] text-muted">{s.size}</span>
        </div>
      ))}
    </div>
  );
}
