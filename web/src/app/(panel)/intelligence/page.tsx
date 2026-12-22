"use client";
import { useState } from "react";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { formatPrice as sum, formatNumber as num, formatDate } from "@/lib/utils";
import { ErrorNote, Loading, PageHeader, Card, Stat, Segmented, Empty } from "@/components/ui";
import { LineChart } from "@/components/charts";
import { ActionMenu, LinkButton } from "@/components/business-controls";

type Totals = {
  net: number;
  grossProfit: number;
  expenses: number;
  count: number;
  returns: number;
  discount: number;
  revenue: number;
};
type Overview = {
  current: Totals;
  previous: Totals;
  months: Record<string, number>;
  profile: number[];
  daily: number[];
  today: string;
  overdue: number;
  missed: number;
  potential: number;
};
const margin = (t: Totals) => (t.net > 0 ? (t.grossProfit / t.net) * 100 : null);
const delta = (v: number, p: number) =>
  p > 0
    ? (((v - p) * 100) / p).toLocaleString("uz", { maximumFractionDigits: 1, signDisplay: "always" }) + "%"
    : "Taqqoslash uchun baza yo‘q";
const actions = [
  { label: "Talab va qoldiq", href: "/inventory" },
  { label: "Xarid rejalash", href: "/procurement" },
  { label: "Pulni rejalash", href: "/finance" },
];
export default function Intelligence() {
  const [days, setDays] = useState("30");
  const { data: d, error } = useData(() => api.get<Overview>("/api/business/intelligence", { days }), [days]);
  if (!d) return error ? <ErrorNote message={error} /> : <Loading />;
  const a = d.current,
    b = d.previous;
  const ma = margin(a),
    mb = margin(b);
  const profile = ["25 minggacha", "25–50 ming", "50–100 ming", "100–250 ming", "250–500 ming", "500 mingdan"];
  const max = Math.max(...d.profile);
  const factors = [
    { name: "Sof savdo", v: a.net - b.net },
    { name: "Tannarx va QQS ta’siri", v: b.net - b.grossProfit - (a.net - a.grossProfit) },
    { name: "Xarajatlar o‘zgarishi", v: b.expenses - a.expenses },
  ];
  return (
    <div className="ub-studio">
      <PageHeader
        title="Ubox Intelligence"
        description={"Savdo va yalpi foyda · " + formatDate(d.today) + " gacha"}
        actions={
          <>
            <Segmented
              value={days}
              onChange={setDays}
              label="Davr"
              options={["7", "30", "90"].map((value) => ({ value, label: value + " kun" }))}
            />
            <ActionMenu items={actions} />
          </>
        }
      />
      <div className="ub-metrics">
        <Stat label="Sof savdo" value={sum(a.net)} hint={delta(a.net, b.net)} />
        <Stat
          label="Yalpi foyda"
          value={sum(a.grossProfit)}
          tone={a.grossProfit < 0 ? "bad" : "ok"}
          hint={delta(a.grossProfit, b.grossProfit)}
        />
        <Stat
          label="Yalpi marja"
          value={ma === null ? "—" : ma.toFixed(1) + "%"}
          hint={mb === null ? "Oldingi davrda savdo yo‘q" : "Avval " + mb.toFixed(1) + "%"}
        />
        <Stat label="Xarajatlar" value={sum(a.expenses)} hint={delta(a.expenses, b.expenses)} />
      </div>
      <div className="ub-pair">
        <Card title="Sof savdo dinamikasi" actions={<LinkButton href="/reports">Hisobotlar</LinkButton>}>
          {d.daily.some((v) => v !== 0) ? (
            <LineChart
              label="Sof savdo"
              name="Savdo"
              points={d.daily.map((value, i) => {
                const dt = new Date(d.today + "T12:00:00Z");
                dt.setUTCDate(dt.getUTCDate() - d.daily.length + i + 1);
                return { value, date: dt.toISOString().slice(0, 10) };
              })}
            />
          ) : (
            <Empty>Bu davrda sof savdo yo‘q</Empty>
          )}
          <div className="ub-row justify-between text-sm mt-3">
            <span>{a.count} ta chek</span>
            <span>Chegirma · {sum(a.discount)}</span>
            <span>Qaytgan · {sum(a.returns)}</span>
          </div>
        </Card>
        <Card title="Natija nega o‘zgardi?">
          <p className="ub-hint">Oldingi {days} kunga nisbatan yalpi foydadan xarajatlar ayrilgandagi farq.</p>
          {factors.map((f) => (
            <div className="ub-record" key={f.name}>
              {f.name}
              <strong className={f.v < 0 ? "text-sale" : f.v > 0 ? "text-ok" : ""}>
                {f.v > 0 ? "+" : ""}
                {sum(f.v)}
              </strong>
            </div>
          ))}
          <p className="ub-note">
            Jami farq · <strong>{sum(factors.reduce((s, f) => s + f.v, 0))}</strong>
          </p>
          <LinkButton href="/finance">Pul rejasini ochish</LinkButton>
        </Card>
      </div>
      <div className="ub-pair">
        <Card title="Bugungi vazifalar">
          <div className="ub-record">
            <div>
              <strong>Qondirilmagan talab · {d.missed} so‘rov</strong>
              <p className="ub-hint">Taxminiy savdo imkoniyati {sum(d.potential)}</p>
            </div>
            <LinkButton href="/inventory?tab=missed">Talab</LinkButton>
          </div>
          <div className="ub-record">
            <div>
              <strong>Kechikkan nasiya</strong>
              <p className="ub-hint">{sum(d.overdue)}</p>
            </div>
            <LinkButton href="/customers?overdue=1">Mijozlar</LinkButton>
          </div>
          <div className="ub-record">
            <div>
              <strong>Yaroqlilik va ortiqcha qoldiq</strong>
              <p className="ub-hint">Partiyalarni sotuv tezligiga qarab tekshiring</p>
            </div>
            <LinkButton href="/inventory?tab=risk">Partiyalar</LinkButton>
          </div>
        </Card>
        <Card title="Chek summalari · so‘m">
          {max ? (
            profile.map((label, i) => (
              <div className="ub-profile" key={label}>
                <span>{label}</span>
                <div>
                  <i
                    style={{
                      width: (d.profile[i] / max) * 100 + "%",
                      background: d.profile[i] === max ? "var(--ub-blue)" : "var(--series-3)",
                    }}
                  />
                </div>
                <strong>{num(d.profile[i])}</strong>
              </div>
            ))
          ) : (
            <Empty>Cheklar mavjud emas</Empty>
          )}
          <p className="ub-hint mt-3">Bekor qilinmagan cheklar soni, dastlabki summa bo‘yicha.</p>
        </Card>
      </div>
      <Calendar months={d.months} today={d.today} />
    </div>
  );
}
function Calendar({ months, today }: Pick<Overview, "months" | "today">) {
  const [selected, select] = useState(today.slice(0, 7));
  const [year, month] = selected.split("-").map(Number);
  const y = Number(today.slice(0, 4));
  const prev = months[year - 1 + selected.slice(4)];
  const names = ["Yan", "Fev", "Mar", "Apr", "May", "Iyun", "Iyul", "Avg", "Sen", "Okt", "Noy", "Dek"];
  return (
    <Card title="Savdo kalendari" actions={<span className="ub-hint">Sof savdo · o‘tgan yilning shu oyiga nisbatan</span>}>
      <div className="ub-calendar">
        {[y - 2, y - 1, y].map((yr) => (
          <div key={yr}>
            <strong>{yr}</strong>
            {names.map((name, index) => {
              const key = yr + "-" + String(index + 1).padStart(2, "0"),
                value = months[key],
                old = months[yr - 1 + key.slice(4)];
              const change = value !== undefined && old > 0 && key !== today.slice(0, 7) ? (value - old) / old : null;
              return (
                <button
                  key={key}
                  disabled={value === undefined}
                  aria-pressed={key === selected}
                  onClick={() => select(key)}
                  title={value === undefined ? "Ma’lumot yo‘q" : sum(value)}
                  style={
                    change === null
                      ? {}
                      : {
                          background:
                            "color-mix(in srgb,var(--" +
                            (change < 0 ? "sale" : "ok") +
                            ") " +
                            Math.min(24, 7 + Math.abs(change) * 23) +
                            "%,var(--surface-raised))",
                        }
                  }
                >
                  {name}
                  <b>
                    {change === null
                      ? value === undefined
                        ? "—"
                        : "•"
                      : (change > 0 ? "+" : "") + (change * 100).toFixed(0) + "%"}
                  </b>
                </button>
              );
            })}
          </div>
        ))}
      </div>
      <p className="ub-note mt-4">
        {names[month - 1]} {year} · {months[selected] === undefined ? "Ma’lumot yo‘q" : sum(months[selected])}
        {selected === today.slice(0, 7)
          ? " · Joriy oy hali tugamagan"
          : prev > 0
            ? " · " + delta(months[selected], prev)
            : ""}
      </p>
    </Card>
  );
}
