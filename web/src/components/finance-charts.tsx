"use client";
import { useState } from "react";
import { formatPrice as money, formatDate } from "@/lib/utils";
import { Card, Segmented, Empty } from "./ui";
import { seriesColor } from "./insight-charts";

export type Slice = { name: string; amount: number };
export type Flow = { kind: string; amount: number };
const total = (rows: Slice[]) => rows.reduce((s, v) => s + v.amount, 0);
const compact = (v: number) =>
  v >= 1e9
    ? (v / 1e9).toFixed(2) + " mlrd"
    : v >= 1e6
      ? (v / 1e6).toFixed(2) + " mln"
      : v >= 1e4
        ? (v / 1e3).toFixed(1) + " ming"
        : String(v);
function top(rows: Slice[]) {
  const sorted = [...rows].sort((a, b) => b.amount - a.amount);
  return sorted.length > 7 ? [...sorted.slice(0, 6), { name: "Boshqa turlar", amount: total(sorted.slice(6)) }] : sorted;
}
function arc(start: number, end: number) {
  const p = (t: number, r: number) => [150 + Math.sin(t) * r, 150 - Math.cos(t) * r].join(" ");
  const large = end - start > Math.PI ? 1 : 0;
  return (
    "M" +
    p(start, 123) +
    " A123 123 0 " +
    large +
    " 1 " +
    p(end, 123) +
    " L" +
    p(end, 87) +
    " A87 87 0 " +
    large +
    " 0 " +
    p(start, 87) +
    " Z"
  );
}
export function BudgetDonut({ rows, spent }: { rows: Slice[]; spent: number }) {
  const [mode, set] = useState("3D");
  const [choice, choose] = useState(-1);
  const list = top(rows);
  const sum = total(rows);
  const active = list[choice];
  const is3d = mode === "3D";
  const parts = list.map((v, i) => {
    const a = (total(list.slice(0, i)) / sum) * Math.PI * 2;
    const b = a + (v.amount / sum) * Math.PI * 2;
    const gap = Math.min(0.055, (b - a) * 0.2);
    const lift = i === choice ? 8 : 0;
    return {
      path: arc(a + gap, b - gap),
      offset: "translate(" + Math.sin((a + b) / 2) * lift + "px," + -Math.cos((a + b) / 2) * lift + "px)",
      color: seriesColor(i),
      ...v,
    };
  });
  return (
    <Card
      title="Oylik budjet"
      actions={
        <Segmented
          label="Halqa ko‘rinishi"
          value={mode}
          onChange={set}
          options={["3D", "2D"].map((value) => ({ label: value, value }))}
        />
      }
    >
      {!sum ? (
        <Empty>Rejaga oylik budjet bandlarini kiriting</Empty>
      ) : (
        <>
          <div className="ub-donut" data-flat={!is3d}>
            <svg viewBox="0 0 300 300" aria-label="Budjet taqsimoti">
              {Array.from({ length: 27 }, (_, k) => 26 - k).map((depth) => (
                <g
                  key={depth}
                  className="ub-ring"
                  style={{
                    transform: "translateY(" + (is3d ? depth - 12 : 0) + "px) scaleY(" + (is3d ? 0.61 : 1) + ")",
                    filter: depth ? "brightness(.72)" : "none",
                    pointerEvents: depth ? "none" : "auto",
                  }}
                >
                  {parts.map((v, i) => (
                    <path
                      key={i}
                      d={v.path}
                      fill={v.color}
                      stroke={v.color}
                      strokeWidth={Math.min(5, (v.amount / sum) * 40)}
                      strokeLinejoin="round"
                      onClick={() => choose(i === choice ? -1 : i)}
                      style={{ transform: v.offset, opacity: !active || choice === i ? 1 : 0.3 }}
                    />
                  ))}
                </g>
              ))}
            </svg>
            <button type="button" onClick={() => choose(-1)} title="Jami budjet">
              <b>{compact(active?.amount ?? sum)}</b>
              <span>so‘m</span>
              <span className="sr-only">{active ? active.name + " · Jami budjetga qaytish" : "Jami budjet"}</span>
            </button>
          </div>
          <div className="ub-legend">
            {parts.map((v, i) => (
              <button type="button" key={i} aria-pressed={choice === i} onClick={() => choose(i === choice ? -1 : i)}>
                <i style={{ background: v.color }} />
                {v.name} · {Math.round((v.amount / sum) * 100)}%
              </button>
            ))}
          </div>
          <p className="ub-hint my-3 text-center">
            {active?.name || "Jami"} · {money(active?.amount ?? sum)}
          </p>
          <p className="ub-note">
            Sarflandi · {money(spent)}
            <br />
            <strong className={sum < spent ? "text-sale" : "text-ok"}>
              {sum < spent ? "Oshib ketdi" : "Qoldi"} · {money(Math.abs(sum - spent))}
            </strong>
          </p>
        </>
      )}
    </Card>
  );
}
export function CashSankey({ flows }: { flows: Flow[] }) {
  const from = top(flows.filter((f) => f.amount > 0).map((f) => ({ name: f.kind, amount: f.amount })));
  const to = top(flows.filter((f) => f.amount < 0).map((f) => ({ name: f.kind, amount: -f.amount })));
  const delta = total(from) - total(to);
  if (delta > 0) to.push({ name: "Mablag‘ o‘sishi", amount: delta });
  if (delta < 0) from.push({ name: "Qoldiqdan sarf", amount: -delta });
  const max = total(from);
  const [selection, select] = useState("");
  const draw = (list: Slice[], right: boolean) => {
    const h = Math.max(from.length, to.length) * 32;
    return list.map((r, i) => {
      const start = (total(list.slice(0, i)) * h) / max;
      const y = 12 + start + (list.length === 1 ? 40 : (80 * i) / (list.length - 1));
      const yc = start + 52;
      const w = (r.amount * h) / max;
      const color = seriesColor((i + (right ? 2 : 0)) % 8);
      const path =
        "M 6 " +
        y +
        " C 132 " +
        y +
        " 130 " +
        yc +
        " 252 " +
        yc +
        " v " +
        w +
        " C 130 " +
        (yc + w) +
        " 132 " +
        (y + w) +
        " 6 " +
        (y + w) +
        " Z";
      return (
        <g
          key={i}
          transform={right ? "translate(520,0) scale(-1,1)" : undefined}
          opacity={!selection || selection === r.name ? 1 : 0.24}
          onClick={() => select(selection === r.name ? "" : r.name)}
        >
          <title>{r.name + " · " + money(r.amount)}</title>
          <path d={path} fill={color} opacity=".51" />
          <rect x={0} y={y} height={Math.max(1, w)} width={7} rx={2} fill={color} />
        </g>
      );
    });
  };
  const h = Math.max(from.length, to.length) * 32;
  const legend = (list: Slice[], right: boolean) => (
    <div>
      <b>{right ? "Chiqim" : "Kirim"}</b>
      {list.map((r, i) => (
        <button
          key={i}
          type="button"
          aria-pressed={selection === r.name}
          onClick={() => select(selection === r.name ? "" : r.name)}
        >
          <i style={{ background: seriesColor((i + (right ? 2 : 0)) % 8) }} />
          <span>{r.name}</span>
          <strong>{money(r.amount)}</strong>
        </button>
      ))}
    </div>
  );
  return (
    <Card title="Pul qayerdan keldi va qayerga ketdi?">
      <p className="ub-hint">
        Joriy oy · hisoblararo o‘tkazmalar chiqarilgan. Har bir tur bo‘yicha sof summa, shu jumladan yo‘ldagi pul.
      </p>
      {!max ? (
        <Empty>Hozircha pul harakati yo‘q</Empty>
      ) : (
        <>
          <svg className="ub-sankey" role="img" aria-label="Kirim va chiqim taqsimoti" viewBox={"0 0 520 " + (h + 104)}>
            {draw(from, false)}
            {draw(to, true)}
            <rect x="252" y="52" width="16" height={h} fill="var(--ink)" rx={4} />
          </svg>
          <div className="ub-flowlist">
            {legend(from, false)}
            {legend(to, true)}
          </div>
        </>
      )}
    </Card>
  );
}

export function StatusBar({ rows }: { rows: { date: string; value: number }[] }) {
  const [focus, setFocus] = useState(0);
  const item = rows[Math.min(focus, rows.length - 1)];
  return (
    <div className="ub-stack">
      <div className="ub-status">
        {rows.map((r, i) => (
          <button
            type="button"
            key={i}
            aria-label={formatDate(r.date) + " · " + money(r.value)}
            aria-pressed={i === focus}
            onFocus={() => setFocus(i)}
            onClick={() => setFocus(i)}
            onMouseEnter={() => setFocus(i)}
            style={{ background: r.value < 0 ? "var(--sale)" : r.value === 0 ? "var(--warn)" : "var(--ok)" }}
          />
        ))}
      </div>
      <p className="ub-hint">
        {formatDate(item.date)} · {money(item.value)} ·{" "}
        {item.value < 0 ? "Yetishmaydi" : item.value === 0 ? "Qoldiq yo‘q" : "Ijobiy qoldiq"}
      </p>
    </div>
  );
}
