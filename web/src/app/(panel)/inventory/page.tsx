"use client";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { formatNumber as num, formatPrice as sum, formatDate } from "@/lib/utils";
import { Button, Card, Empty, ErrorNote, Loading, PageHeader, Pager, Segmented, Stat, Table, Td, Th } from "@/components/ui";
import { Sparkline, Treemap } from "@/components/insight-charts";
import { DemandDialog } from "@/components/missed-demand";
import { Seek, LinkButton } from "@/components/business-controls";

type Row = {
  id: number;
  name: string;
  unit: string;
  have: number;
  value: number;
  sold: number;
  available: number;
  rate: number;
  left: number | null;
  risk: { batch: string; expiry: string; qty: number; value: number }[];
  riskValue: number;
  unassessed: boolean;
  age: number;
  incoming: number;
  need: number;
  packs: number;
  pack: string;
  factor: number;
  trend: number[];
};
type Stock = {
  rows: Row[];
  missed: { productId: number | null; name: string; qty: number; count: number; amount: number }[];
};
const tabs = [
  ["need", "Buyurtma"],
  ["risk", "Muddat xavfi"],
  ["slow", "Sust tovarlar"],
  ["missed", "Yo‘qotilgan talab"],
  ["all", "Barcha tovarlar"],
];
export default function Inventory() {
  return (
    <Suspense fallback={<Loading />}>
      <Planner />
    </Suspense>
  );
}
function Planner() {
  const { can } = useSession();
  const params = useSearchParams();
  const [tab, setTab] = useState(tabs.find(([k]) => k === params.get("tab"))?.[0] || "need");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [days, D] = useState(30),
    [horizon, H] = useState(14),
    [lead, L] = useState(3);
  const [newDemand, show] = useState(false);
  const { data, error, reload } = useData(
    () => api.get<Stock>("/api/business/inventory", { days, horizon, lead }),
    [days, horizon, lead],
  );
  const all = data?.rows || [];
  const need = all
    .filter((r) => r.need > 0)
    .sort((a, b) => (a.left ?? (a.have ? Infinity : 0)) - (b.left ?? (b.have ? Infinity : 0)));
  const risk = all.filter((r) => r.risk.length).sort((a, b) => b.riskValue - a.riskValue);
  const unassessed = all.filter((r) => r.unassessed).length;
  const slow = all.filter((r) => r.age >= 90 && r.have).sort((a, b) => b.value - a.value);
  const missed = data?.missed || [];
  const sizes = [need.length, risk.length, slow.length, missed.length, all.length];
  const match = (row: { name: string }) => row.name.toLowerCase().includes(q.trim().toLowerCase());
  const rows = (tab === "need" ? need : tab === "risk" ? risk : tab === "slow" ? slow : all).filter(match);
  const demand = missed.filter(match);
  const total = tab === "missed" ? demand.length : rows.length;
  const pg = Math.max(1, Math.min(page, Math.ceil(total / 30)));
  const offset = (pg - 1) * 30;
  const amount = slow.slice(0, 12).reduce((a, r) => a + r.value, 0);
  return (
    <div className="ub-studio">
      <PageHeader
        title="Aqlli ombor"
        description="Sotuv tezligi, partiyalar va xarid ehtiyoji"
        actions={
          <>
            {can("stock-write") && (
              <Button variant="soft" onClick={() => show(true)}>
                Talabni qayd etish
              </Button>
            )}
            <LinkButton href="/procurement">Xaridlar</LinkButton>
          </>
        }
      />
      <div className="ub-row">
        {(
          [
            ["Sotuv tarixi", days, D, [7, 30, 90, 365]],
            ["Zaxira", horizon, H, [7, 14, 30, 60]],
            ["Yetkazish", lead, L, [0, 1, 2, 3, 5, 7, 10, 14, 21, 30]],
          ] as const
        ).map(([label, value, set, options]) => (
          <label className="ub-hint ub-row" key={label}>
            {label}
            <select
              className="input-control rounded-xl h-10 px-3"
              value={value}
              onChange={(e) => {
                set(+e.target.value);
                setPage(1);
              }}
            >
              {options.map((o) => (
                <option key={o} value={o}>
                  {o} kun
                </option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <ErrorNote message={error} />
      {!data && !error ? (
        <Loading />
      ) : (
        data && (
          <>
            <div className="ub-metrics">
              <Stat label="Buyurtma kerak" value={need.length + " ta"} hint={horizon + lead + " kunlik ehtiyoj"} />
              <Stat
                label="Muddat xavfi"
                value={unassessed && !risk.length ? "—" : sum(risk.reduce((a, r) => a + r.riskValue, 0))}
                tone={risk.length ? "warn" : undefined}
                hint={unassessed ? unassessed + " ta tovar uchun tarix qisqa" : "Taxminiy tannarx"}
              />
              <Stat
                label="90+ kun sotilmagan"
                value={sum(slow.reduce((a, r) => a + r.value, 0))}
                hint={slow.length + " ta tovar"}
              />
              <Stat
                label="Qondirilmagan talab"
                value={num(missed.reduce((a, r) => a + r.count, 0))}
                hint={"Imkoniyat · " + sum(missed.reduce((a, r) => a + r.amount, 0))}
              />
            </div>
            <Card>
              <Segmented
                className="ub-tabs"
                label="Tahlil turi"
                options={tabs.map(([value, title], i) => ({ value, label: title + " · " + sizes[i] }))}
                value={tab}
                onChange={(v) => {
                  setTab(v);
                  setQ("");
                  setPage(1);
                }}
              />
              <div className="ub-row justify-between my-4">
                <Seek
                  label="Tovarni qidiring"
                  value={q}
                  onChange={(v) => {
                    setQ(v);
                    setPage(1);
                  }}
                />
                <LinkButton href="/stock">Qoldiq va muddat</LinkButton>
              </div>
              <p className="ub-hint mb-4">
                {tab === "missed"
                  ? "Talab haqiqiy savdoga qo‘shilmaydi. Narxsiz so‘rovlar summasi nol."
                  : tab === "risk"
                    ? "Avval muddati yaqin partiya sotiladi. Kunlik o‘rtacha sotuv o‘zgarmasa ortib qolishi mumkin bo‘lgan qoldiq. 7 kundan kam tarixda baholanmaydi."
                    : tab === "slow"
                      ? "Oxirgi sotuvdan yoki tovar yaratilganidan beri 90 kun o‘tgan. Faqat yaroqli qoldiq."
                      : "Mavjud kunlardagi sof sotuv asosida " +
                        (horizon + lead) +
                        " kunlik talab va minimumning kattasi olinadi. Yo‘ldagi buyurtma, qoldiq va muddat xavfi hisobga olinadi. * Qisqa tarix."}
              </p>
              {!total ? (
                <Empty>{q ? "Mos tovar yo‘q" : "Bu guruhda yozuv yo‘q"}</Empty>
              ) : tab === "missed" ? (
                <Table>
                  <thead>
                    <tr>
                      <Th>Tovar</Th>
                      <Th right>So‘rovlar</Th>
                      <Th right>Miqdor</Th>
                      <Th right>Imkoniyat</Th>
                      <Th>Xarid</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {demand.slice(offset, offset + 30).map((r) => (
                      <tr key={r.name + "-" + r.productId}>
                        <Td>{r.name}</Td>
                        <Td right>{r.count}</Td>
                        <Td right>{num(r.qty)}</Td>
                        <Td right>{sum(r.amount)}</Td>
                        <Td>
                          <LinkButton href={r.productId ? "/procurement?product=" + r.productId : "/products"}>
                            {r.productId ? "Narxlar" : "Katalog"}
                          </LinkButton>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              ) : (
                <Table>
                  <thead>
                    <tr>
                      <Th>Tovar</Th>
                      <Th right>Qoldiq</Th>
                      <Th>Sotuv</Th>
                      <Th right>Yetadi</Th>
                      <Th>{tab === "risk" ? "Partiya · xavf" : tab === "slow" ? "Sotilmagan" : "Ehtiyoj"}</Th>
                      <Th>Xarid</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.slice(offset, offset + 30).map((r) => (
                      <tr key={r.id}>
                        <Td>
                          <strong>{r.name}</strong>
                          <p className="ub-hint">{sum(r.value)}</p>
                        </Td>
                        <Td right>
                          {num(r.have)} {r.unit}
                          {r.incoming > 0 && <p className="ub-hint">Yo‘lda {r.incoming}</p>}
                        </Td>
                        <Td>
                          <div className="w-24">
                            <Sparkline points={r.trend.map((value, i) => ({ value, date: String(i) }))} />
                          </div>
                          {r.rate} / kun{r.available < 7 ? " *" : ""}
                          <p className="ub-hint">{r.available} kun mavjud</p>
                        </Td>
                        <Td right>{r.left === null ? "—" : r.left + " kun"}</Td>
                        <Td>
                          {tab === "risk" ? (
                            r.risk.map((b, i) => (
                              <p key={i} className="mb-1">
                                {b.batch} · {formatDate(b.expiry)}
                                <br />
                                <strong className="text-warn">
                                  {b.qty} {r.unit} · {sum(b.value)}
                                </strong>
                              </p>
                            ))
                          ) : tab === "slow" ? (
                            r.age + " kun"
                          ) : (
                            <>
                              <strong>
                                {r.need} {r.unit}
                              </strong>
                              {r.factor > 1 && (
                                <p className="ub-hint">
                                  {r.packs} {r.pack}
                                </p>
                              )}
                            </>
                          )}
                        </Td>
                        <Td>
                          <LinkButton href={"/procurement?product=" + r.id + "&need=" + r.need}>Narxlar</LinkButton>
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
              )}
              <Pager page={pg} size={30} total={total} onPage={setPage} />
            </Card>
            {tab === "slow" && amount > 0 && (
              <Card title="Mablag‘ band bo‘lgan eng yirik 12 tovar">
                <Treemap
                  format={sum}
                  rows={slow
                    .slice(0, 12)
                    .map((r) => ({ name: r.name, hint: r.name, value: r.value, share: (100 * r.value) / amount }))}
                />
              </Card>
            )}
          </>
        )
      )}
      {newDemand && (
        <DemandDialog
          onClose={() => show(false)}
          onDone={() => {
            show(false);
            setTab("missed");
            setQ("");
            reload();
          }}
        />
      )}
    </div>
  );
}
