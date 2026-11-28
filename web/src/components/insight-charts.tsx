"use client";

import { useState } from "react";
import { cn } from "@/lib/utils";

/** Bo'lim hisobotlari uchun qo'shimcha grafik shakllari: treemap, ulush tasmasi, sutka soati, kirim/chiqim, halqa, mini-trend.
 * Ranglar globals.css dagi tasdiqlangan turkum palitrasidan (qat'iy tartib), qiymat va foiz doim matnda ham bor. */

export type ChartKind = "money" | "int" | "num" | "pct" | "text" | "date" | "datetime";
export type ShareRow = { name: string; value: number; share: number; hint: string };
export type Point = { date: string; value: number };

const SERIES = ["var(--series-1)", "var(--series-2)", "var(--series-3)", "var(--series-4)", "var(--series-5)", "var(--series-6)", "var(--series-7)", "var(--series-8)"];
export const seriesColor = (i: number, name?: string) => (name?.startsWith("Boshqalar") || i >= SERIES.length ? "var(--series-other)" : SERIES[i]);

type Fmt = (v: number) => string;

// ---------------------------------------------------------------- mini-trend (KPI kartasida)

export function Sparkline({ points, invert = false }: { points: Point[]; invert?: boolean }) {
  if (points.length < 2) return null;
  const vals = points.map((p) => p.value);
  const max = Math.max(...vals);
  const min = Math.min(0, ...vals);
  if (max === min) return null;
  const W = 100;
  const H = 28;
  const x = (i: number) => (i / (points.length - 1)) * W;
  const y = (v: number) => H - 2 - ((v - min) / (max - min)) * (H - 4);
  const line = vals.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const half = Math.floor(vals.length / 2);
  const avg = (a: number[]) => a.reduce((s, v) => s + v, 0) / Math.max(1, a.length);
  const rising = avg(vals.slice(half)) >= avg(vals.slice(0, half));
  const good = invert ? !rising : rising;
  const stroke = good ? "var(--ok)" : "var(--sale)";
  return (
    <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" className="mt-2 h-7 w-full" aria-hidden>
      <path d={`${line}L${W},${H}L0,${H}Z`} fill={stroke} opacity={0.1} className="chart-draw-area" />
      <path d={line} fill="none" stroke={stroke} strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeLinejoin="round" className="chart-draw" />
    </svg>
  );
}

// ---------------------------------------------------------------- treemap

type Rect = { x: number; y: number; w: number; h: number };

/** Squarified treemap (Bruls va b.): to'rtburchaklar kvadratga yaqin — maydonni ko'z bilan solishtirish oson. */
function squarify(values: number[], box: Rect): Rect[] {
  const total = values.reduce((a, b) => a + b, 0);
  if (!total) return [];
  const areas = values.map((v) => (v / total) * box.w * box.h);
  const out: Rect[] = [];
  let { x, y, w, h } = box;
  let i = 0;
  const worst = (row: number[], side: number) => {
    const s = row.reduce((a, b) => a + b, 0);
    return Math.max((side * side * Math.max(...row)) / (s * s), (s * s) / (side * side * Math.min(...row)));
  };
  while (i < areas.length) {
    const side = Math.min(w, h);
    const row = [areas[i]];
    let j = i + 1;
    while (j < areas.length && worst([...row, areas[j]], side) <= worst(row, side)) row.push(areas[j++]);
    const s = row.reduce((a, b) => a + b, 0);
    if (w >= h) {
      const cw = s / h;
      let cy = y;
      for (const a of row) {
        out.push({ x, y: cy, w: cw, h: a / cw });
        cy += a / cw;
      }
      x += cw;
      w -= cw;
    } else {
      const rh = s / w;
      let cx = x;
      for (const a of row) {
        out.push({ x: cx, y, w: a / rh, h: rh });
        cx += a / rh;
      }
      y += rh;
      h -= rh;
    }
    i = j;
  }
  return out;
}

export function Treemap({ rows, format }: { rows: ShareRow[]; format: Fmt }) {
  const [hover, setHover] = useState<number | null>(null);
  const items = rows.filter((r) => r.value > 0);
  const rects = squarify(
    items.map((r) => r.value),
    { x: 0, y: 0, w: 160, h: 90 },
  );
  const a = hover !== null ? items[hover] : items[0];
  return (
    <div>
      <p className="mb-3 h-5 truncate text-[13px] text-muted">
        {a && (
          <>
            {hover === null && "Eng katta: "}
            <span className="font-medium text-ink">{a.hint || a.name}</span> — <span className="text-price">{format(a.value)}</span> ({a.share.toFixed(1)}%)
          </>
        )}
      </p>
      <div className="relative aspect-[16/9] w-full" onMouseLeave={() => setHover(null)}>
        {rects.map((r, i) => {
          const big = r.w * r.h > 900 && r.w > 26;
          return (
            <div
              key={items[i].name}
              onMouseEnter={() => setHover(i)}
              className="donut-seg absolute p-[1.5px]"
              style={{ left: `${(r.x / 160) * 100}%`, top: `${(r.y / 90) * 100}%`, width: `${(r.w / 160) * 100}%`, height: `${(r.h / 90) * 100}%`, animationDelay: `${i * 40}ms` }}
            >
              <div className={cn("relative size-full overflow-hidden rounded-[10px] transition-[filter,opacity] duration-200", hover !== null && hover !== i && "opacity-55")} style={{ background: seriesColor(i, items[i].name) }}>
                {big && (
                  <span className="absolute top-1.5 left-1.5 max-w-[calc(100%-12px)] rounded-lg bg-raised/90 px-2 py-1 text-[11.5px] leading-tight shadow-sm">
                    <span className="block truncate font-medium">{items[i].hint || items[i].name}</span>
                    <span className="text-price block text-muted">{items[i].share.toFixed(1)}%</span>
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- ulush tasmasi (100%)

export function Strip({ rows, format }: { rows: ShareRow[]; format: Fmt }) {
  const [hover, setHover] = useState<number | null>(null);
  const items = rows.filter((r) => r.value > 0);
  const total = items.reduce((s, r) => s + r.value, 0);
  return (
    <div>
      <div className="flex h-5 w-full gap-[2px] overflow-hidden rounded-full" onMouseLeave={() => setHover(null)} role="img" aria-label={items.map((r) => `${r.hint || r.name} ${r.share.toFixed(1)}%`).join(", ")}>
        {items.map((r, i) => (
          <span
            key={r.name}
            onMouseEnter={() => setHover(i)}
            className="bar-grow-x h-full min-w-[3px] transition-opacity duration-200 first:rounded-l-full last:rounded-r-full"
            style={{ width: `${(r.value / total) * 100}%`, background: seriesColor(i, r.name), opacity: hover === null || hover === i ? 1 : 0.45, animationDelay: `${i * 60}ms` }}
          />
        ))}
      </div>
      <ul className="mt-4 grid gap-1.5 sm:grid-cols-2">
        {items.map((r, i) => (
          <li key={r.name} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} className={cn("flex items-center gap-2.5 rounded-xl px-2 py-1.5 text-[13.5px] transition-colors", hover === i && "bg-sunken")}>
            <span className="size-2.5 shrink-0 rounded-full" style={{ background: seriesColor(i, r.name) }} aria-hidden />
            <span className="min-w-0 flex-1 truncate">{r.hint || r.name}</span>
            <span className="text-price shrink-0">{format(r.value)}</span>
            <span className="text-price w-12 shrink-0 text-right text-[12px] text-muted">{r.share.toFixed(1)}%</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---------------------------------------------------------------- sutka soati (24 soat, radial)

export function Clock({ rows, format }: { rows: ShareRow[]; format: Fmt }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  const peak = rows.reduce((b, r, i) => (r.value > rows[b].value ? i : b), 0);
  const R0 = 34;
  const R1 = 92;
  const C = 100;
  const a = hover !== null ? rows[hover] : rows[peak];
  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-center">
      <svg viewBox="0 0 200 200" className="size-56 shrink-0" onMouseLeave={() => setHover(null)} role="img" aria-label="Sutka davomida cheklar soni">
        <circle cx={C} cy={C} r={R1} fill="none" stroke="var(--line)" strokeDasharray="2 4" />
        <circle cx={C} cy={C} r={R0 - 4} fill="var(--surface-sunken)" />
        {rows.map((r, i) => {
          const ang = ((i + 0.5) / 24) * Math.PI * 2 - Math.PI / 2;
          const len = r.value > 0 ? Math.max(3, (r.value / max) * (R1 - R0)) : 0;
          const cos = Math.cos(ang);
          const sin = Math.sin(ang);
          return (
            <g key={r.name} onMouseEnter={() => setHover(i)} className="cursor-default">
              <line x1={C + cos * R0} y1={C + sin * R0} x2={C + cos * R1} y2={C + sin * R1} stroke="transparent" strokeWidth={10} />
              {len > 0 && (
                <line
                  x1={C + cos * R0}
                  y1={C + sin * R0}
                  x2={C + cos * (R0 + len)}
                  y2={C + sin * (R0 + len)}
                  stroke={i === peak ? "var(--series-2)" : "var(--series-1)"}
                  strokeWidth={7}
                  strokeLinecap="round"
                  opacity={hover === null || hover === i ? 1 : 0.4}
                  className="donut-seg transition-opacity duration-150"
                  style={{ animationDelay: `${i * 25}ms` }}
                />
              )}
            </g>
          );
        })}
        {[0, 6, 12, 18].map((h) => {
          const ang = (h / 24) * Math.PI * 2 - Math.PI / 2;
          return (
            <text key={h} x={C + Math.cos(ang) * (R1 + 1)} y={C + Math.sin(ang) * (R1 + 1)} textAnchor="middle" dominantBaseline="middle" className="fill-[var(--ink-muted)] text-[9px]" style={{ paintOrder: "stroke", stroke: "var(--surface-raised)", strokeWidth: 3 }}>
              {String(h).padStart(2, "0")}
            </text>
          );
        })}
        <text x={C} y={C - 4} textAnchor="middle" className="fill-[var(--ink)] text-[13px] font-medium">
          {a ? a.name + ":00" : ""}
        </text>
        <text x={C} y={C + 11} textAnchor="middle" className="fill-[var(--ink-muted)] text-[10px]">
          {a ? format(a.value) : ""}
        </text>
      </svg>
      <div className="text-[13.5px]">
        <p className="text-muted">{hover === null ? "Eng gavjum soat" : "Tanlangan soat"}</p>
        <p className="text-title text-[20px]">{a?.hint}</p>
        <p className="text-price text-muted">
          {a ? `${format(a.value)} · ${a.share.toFixed(1)}%` : ""}
        </p>
        <p className="mt-3 flex items-center gap-2 text-[12px] text-muted">
          <span className="size-2.5 rounded-full" style={{ background: "var(--series-2)" }} /> eng gavjum
          <span className="ml-2 size-2.5 rounded-full" style={{ background: "var(--series-1)" }} /> boshqa soatlar
        </p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- kirim / chiqim (kunlik, ikki tomonlama)

export function FlowChart({ inflow, outflow, format, short }: { inflow: Point[]; outflow: Point[]; format: Fmt; short: Fmt }) {
  const [hover, setHover] = useState<number | null>(null);
  const n = Math.min(inflow.length, outflow.length);
  const ins = inflow.slice(0, n).map((p) => p.value);
  const outs = outflow.slice(0, n).map((p) => p.value);
  const top = Math.max(1, ...ins);
  const bottom = Math.max(1, ...outs);
  const zero = (top / (top + bottom)) * 100; // nol chiziq balandligi (%)
  const every = Math.max(1, Math.ceil(n / 8));
  const dm = (d: string) => `${d.slice(8, 10)}.${d.slice(5, 7)}`;
  const i = hover;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-[3px]" style={{ background: "var(--series-1)" }} /> Kirim
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-[3px]" style={{ background: "var(--series-2)" }} /> Chiqim
        </span>
        <span className="text-price ml-auto text-ink">
          {i !== null ? (
            <>
              {dm(inflow[i].date)}: +{format(ins[i])} / −{format(outs[i])} = <b className={ins[i] - outs[i] >= 0 ? "text-ok" : "text-sale"}>{format(ins[i] - outs[i])}</b>
            </>
          ) : (
            <span className="text-muted">Kunga olib boring</span>
          )}
        </span>
      </div>
      <div className="grid grid-cols-[52px_1fr] gap-2">
        <div className="text-price relative h-56 text-right text-[11px] text-muted" aria-hidden>
          <span className="absolute top-0 right-0">{short(top)}</span>
          <span className="absolute right-0 -translate-y-1/2" style={{ top: `${zero}%` }}>
            0
          </span>
          <span className="absolute right-0 bottom-0">−{short(bottom)}</span>
        </div>
        <div className="relative flex h-56 items-stretch gap-[2px]" onMouseLeave={() => setHover(null)}>
          <span aria-hidden className="absolute inset-x-0 h-px bg-line" style={{ top: `${zero}%` }} />
          {ins.map((v, k) => (
            <div key={k} className="relative min-w-0 flex-1" onMouseEnter={() => setHover(k)}>
              {hover === k && <span aria-hidden className="absolute inset-0 rounded-md bg-sunken" />}
              <span
                className="bar-grow absolute inset-x-[12%] rounded-t-[4px]"
                style={{ bottom: `${100 - zero}%`, height: `${(v / (top + bottom)) * 100}%`, background: "var(--series-1)", animationDelay: `${k * 12}ms` }}
              />
              <span
                className="bar-grow-down absolute inset-x-[12%] rounded-b-[4px]"
                style={{ top: `${zero}%`, height: `${(outs[k] / (top + bottom)) * 100}%`, background: "var(--series-2)", animationDelay: `${k * 12}ms` }}
              />
            </div>
          ))}
        </div>
        <span />
        <div className="relative h-4">
          {inflow.slice(0, n).map((p, k) =>
            k % every === 0 || k === n - 1 ? (
              <span key={p.date} className="text-price absolute -translate-x-1/2 text-[11px] whitespace-nowrap text-muted" style={{ left: `${((k + 0.5) / n) * 100}%` }}>
                {dm(p.date)}
              </span>
            ) : null,
          )}
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- ko'rsatkich halqasi (me'yor bilan)

export type GaugeSpec = { kpi: string; good: number; warn: number; invert: boolean; max: number };

export function Gauge({ label, value, spec, hint }: { label: string; value: number; spec: GaugeSpec; hint?: string }) {
  const status = spec.invert ? (value <= spec.good ? "ok" : value <= spec.warn ? "warn" : "bad") : value >= spec.good ? "ok" : value >= spec.warn ? "warn" : "bad";
  const color = { ok: "var(--ok)", warn: "var(--series-4)", bad: "var(--sale)" }[status];
  const word = { ok: "Me'yorda", warn: "Diqqat", bad: "Me'yordan tashqari" }[status];
  const frac = Math.min(1, Math.max(0, value / spec.max));
  const R = 70;
  const L = Math.PI * R; // yarim aylana uzunligi
  const at = (f: number) => {
    const ang = Math.PI * (1 - f);
    return { x: 90 + Math.cos(ang) * R, y: 86 - Math.sin(ang) * R };
  };
  const ticks = [spec.good, spec.warn].map((v) => at(Math.min(1, v / spec.max)));
  return (
    <div className="neu flex flex-col items-center rounded-[22px] px-4 pt-4 pb-3">
      <p className="text-[12.5px] text-muted">{label}</p>
      <svg viewBox="0 0 180 100" className="w-full max-w-[220px]" role="img" aria-label={`${label}: ${value.toFixed(1)}%, ${word}`}>
        <path d={`M20,86 A${R},${R} 0 0 1 160,86`} fill="none" stroke="var(--surface-sunken)" strokeWidth={14} strokeLinecap="round" />
        <path d={`M20,86 A${R},${R} 0 0 1 160,86`} fill="none" stroke={color} strokeWidth={14} strokeLinecap="round" strokeDasharray={`${frac * L} ${L}`} className="gauge-arc" style={{ ["--gauge-len" as string]: `${L}` }} />
        {ticks.map((t, i) => (
          <circle key={i} cx={t.x} cy={t.y} r={2.2} fill="var(--surface-raised)" stroke="var(--ink-muted)" strokeWidth={0.8} />
        ))}
        <text x={90} y={78} textAnchor="middle" className="fill-[var(--ink)] text-[24px] font-medium" style={{ fontVariantNumeric: "tabular-nums" }}>
          {value.toFixed(1)}%
        </text>
      </svg>
      <p className="-mt-1 flex items-center gap-1.5 text-[12.5px] font-medium" style={{ color }}>
        <span className="size-2 rounded-full" style={{ background: color }} /> {word}
      </p>
      <p className="mt-1 text-center text-[11.5px] text-muted">{hint || (spec.invert ? `me'yor: ${spec.good}% gacha` : `me'yor: ${spec.good}% dan yuqori`)}</p>
    </div>
  );
}
