"use client";

import { useRef, useState } from "react";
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

/** Bitta qatorli chiziq + maydon. Kursor bo'yicha vertikal chiziq va tooltip. */
export function LineChart({ points, format = formatPrice, height = 220, label }: { points: Point[]; format?: (v: number) => string; height?: number; label: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<number | null>(null);
  const W = 1000;
  const H = 100;
  // Qiymat manfiy bo'lishi mumkin (qaytarishlar sotuvdan ko'p bo'lgan kun, zarar) — shkala noldan pastga ham kengayadi
  const max = Math.max(1, ...points.map((p) => p.value)) * 1.08;
  const min = Math.min(0, ...points.map((p) => p.value)) * 1.08;
  const x = (i: number) => (points.length <= 1 ? W / 2 : (i / (points.length - 1)) * W);
  const y = (v: number) => H - ((v - min) / (max - min)) * H;
  const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(2)}`).join("");
  const area = points.length ? `${line}L${x(points.length - 1).toFixed(1)},${y(0).toFixed(2)}L${x(0).toFixed(1)},${y(0).toFixed(2)}Z` : "";
  const ticks = [max, (max + min) / 2, min];
  const labelEvery = Math.max(1, Math.ceil(points.length / 7));

  const onMove = (e: React.PointerEvent) => {
    const rect = ref.current?.getBoundingClientRect();
    if (!rect || points.length === 0) return;
    const ratio = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    setHover(Math.round(ratio * (points.length - 1)));
  };

  const active = hover !== null ? points[hover] : null;

  return (
    <div role="img" aria-label={label}>
      <div className="grid grid-cols-[48px_1fr] gap-2">
        <div className="text-price relative text-right text-[11.5px] text-muted" style={{ height }} aria-hidden>
          {ticks.map((t, i) => (
            <span key={i} className="absolute right-0 -translate-y-1/2" style={{ top: `${(i / (ticks.length - 1)) * 100}%` }}>
              {formatShort(Math.round(t))}
            </span>
          ))}
        </div>
        <div ref={ref} className="relative touch-none" style={{ height }} onPointerMove={onMove} onPointerDown={onMove} onPointerLeave={() => setHover(null)}>
          {ticks.map((_, i) => (
            <span key={i} aria-hidden className="absolute inset-x-0 h-px bg-line" style={{ top: `${(i / (ticks.length - 1)) * 100}%` }} />
          ))}
          <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="absolute inset-0 size-full overflow-visible">
            <path d={area} className="fill-ink/[0.07]" />
            <path d={line} className="fill-none stroke-ink" strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
          </svg>
          {active && hover !== null && (
            <>
              <span aria-hidden className="absolute inset-y-0 w-px bg-ink/40" style={{ left: `${(x(hover) / W) * 100}%` }} />
              <span
                aria-hidden
                className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-ink ring-2 ring-surface"
                style={{ left: `${(x(hover) / W) * 100}%`, top: `${(y(active.value) / H) * 100}%` }}
              />
              <div
                className="neu pointer-events-none absolute top-1 z-10 rounded-2xl px-3 py-2 text-[12px] whitespace-nowrap"
                style={{ left: `${(x(hover) / W) * 100}%`, transform: `translateX(${hover > points.length / 2 ? "calc(-100% - 10px)" : "10px"})` }}
              >
                <span className="block text-muted">{dayMonth.format(active.date)}</span>
                <span className="text-price block font-medium">{format(active.value)}</span>
                {active.sub && <span className="block text-muted">{active.sub}</span>}
              </div>
            </>
          )}
        </div>
        <span />
        <div className="relative h-4">
          {points.map((p, i) =>
            i % labelEvery === 0 || i === points.length - 1 ? (
              <span key={p.date} className="text-price absolute -translate-x-1/2 text-[11.5px] text-muted" style={{ left: `${(x(i) / W) * 100}%` }}>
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
