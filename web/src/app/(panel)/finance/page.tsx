"use client";
import { useState } from "react";
import { Plus } from "lucide-react";
import { api } from "@/lib/api";
import { formatPrice as money, formatDate } from "@/lib/utils";
import { useData } from "@/lib/use-data";
import {
  Button,
  Card,
  Confirm,
  Empty,
  ErrorNote,
  Field,
  Input,
  Loading,
  Modal,
  MoneyInput,
  PageHeader,
  Segmented,
  Stat,
  Toggle,
  useToast,
} from "@/components/ui";
import { Divider, LinkButton } from "@/components/business-controls";
import { LineChart } from "@/components/charts";
import { BudgetDonut, CashSankey, StatusBar, type Flow, type Slice } from "@/components/finance-charts";

const names = {
  receipt: "Boshqa tushum",
  debt: "Nasiya undirish",
  expense: "Xarajat",
  supplier: "Yetkazib beruvchiga",
  budget: "Oylik budjet",
};
type Kind = keyof typeof names;
type Plan = { id: number; label: string; kind: Kind; day: string; amount: number };
type Data = {
  today: string;
  plans: Plan[];
  cash: number;
  bank: number;
  transit: number;
  expenses: Slice[];
  flows: Flow[];
  history: { net: number; grossProfit: number; expenses: number };
  receivable: number;
  payable: number;
};
const route = "/api/business/finance";
const plus = (date: string, n: number) => {
  const d = new Date(date + "T12:00:00Z");
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
};
const isIn = (k: Kind) => k === "receipt" || k === "debt";
export default function Finance() {
  const { data, error, reload } = useData(() => api.get<Data>(route), []);
  const [period, setPeriod] = useState("30");
  const [dialog, show] = useState(false);
  const [close, setClose] = useState<Plan | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const toast = useToast();
  const [kind, setKind] = useState<Kind>("expense"),
    [label, setLabel] = useState(""),
    [amount, setAmount] = useState(0),
    [day, setDay] = useState("");
  const [extra, setExtra] = useState(0),
    [sales, setSales] = useState(0),
    [price, setPrice] = useState(0),
    [cost, setCost] = useState(0),
    [simulate, setSimulate] = useState(false);
  if (!data) return error ? <ErrorNote message={error} /> : <Loading />;
  const { today, plans, cash, bank, history } = data;
  const d = Number(period);
  const budgets = plans
    .filter((p) => p.kind === "budget" && p.day.slice(0, 7) === today.slice(0, 7))
    .map((p) => ({ name: p.label, amount: p.amount }));
  const scheduled = plans.filter((p) => p.kind !== "budget" && p.day >= today && p.day < plus(today, d));
  const opening = bank + cash;
  const scenario =
    history.net * (1 + sales / 100) * (1 + price / 100) -
    (history.net - history.grossProfit) * (1 + sales / 100) -
    history.expenses -
    cost;
  const points = Array.from({ length: d }, (_, i) => {
    const date = plus(today, i);
    const delta = scheduled.reduce((s, p) => (p.day <= date ? s + (isIn(p.kind) ? p.amount : -p.amount) : s), 0);
    return { date, value: opening + delta - (simulate ? extra : 0) };
  });
  const low = points.find((p) => p.value < 0);
  const mutate = async () => {
    if (busy) return;
    setBusy(true);
    setErr("");
    try {
      if (close) await api.post(route + "/" + close.id + "/close");
      else await api.post(route, { kind, label, day: day || today, amount });
      toast(close ? "Reja yopildi" : "Reja saqlandi");
      setClose(null);
      show(false);
      setLabel("");
      setAmount(0);
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="ub-studio">
      <PageHeader
        title="Ubox Finance"
        description="Pul oqimi, oylik budjet va ssenariylar"
        actions={
          <>
            <LinkButton href="/cash">Haqiqiy operatsiyalar</LinkButton>
            <Button
              onClick={() => {
                setErr("");
                setDay(today);
                show(true);
              }}
            >
              <Plus />
              Reja qo‘shish
            </Button>
          </>
        }
      />
      <div className="ub-metrics">
        <Stat label="Mavjud mablag‘" value={money(opening)} hint="Naqd + bank" />
        <Stat label="Yo‘ldagi pul" value={money(data.transit)} hint="Rejaga kiritilmagan" />
        <Stat label="Mijozlar qarzi" value={money(data.receivable)} hint="Undirilishi kutilmoqda" />
        <Stat label="Yetkazib beruvchilarga" value={money(data.payable)} hint="Jami qarz" />
      </div>
      <Card
        title="Kutilayotgan pul qoldig‘i"
        actions={
          <Segmented
            label="Prognoz"
            value={period}
            options={["7", "14", "30", "60"].map((value) => ({ value, label: value + " kun" }))}
            onChange={setPeriod}
          />
        }
      >
        <div className="ub-row mb-6 justify-between">
          <strong className="text-2xl">{money(points[d - 1].value)}</strong>
          <span className="ub-hint">
            {formatDate(points[d - 1].date)} holatiga · {scheduled.length} ta reja
          </span>
        </div>
        <LineChart points={points} label="Kun oxiridagi qoldiq" name="Qoldiq" height={194} average={false} />
        <StatusBar rows={points} />
        {low && (
          <p className="ub-note mt-3 text-sale">
            {formatDate(low.date)} kuni {money(-low.value)} yetishmasligi mumkin.
          </p>
        )}
        <p className="ub-hint mt-3">
          Faqat sanasi belgilangan ochiq rejalar hisoblanadi. Nasiya va yetkazib beruvchi qarzlari avtomatik qo‘shilmaydi.
          Amalga oshgan rejani operatsiyadan keyin yoping.
        </p>
        <Divider>Sinov hisobi</Divider>
        <Toggle label="Bugun qo‘shimcha xarid qilsam" checked={simulate} onChange={setSimulate} />
        {simulate && (
          <Field label="Qo‘shimcha xarid · so‘m">
            <MoneyInput value={extra} onValue={setExtra} />
          </Field>
        )}
      </Card>
      <div className="ub-pair">
        <Card
          title="To‘lov kalendari"
          actions={
            <Button
              variant="soft"
              onClick={() => {
                setKind("budget");
                setErr("");
                setDay(today);
                show(true);
              }}
            >
              Budjet bandi
            </Button>
          }
        >
          {!plans.length && <Empty>Reja hali qo‘shilmagan</Empty>}
          {plans.map((p) => (
            <div key={p.id} className="ub-record">
              <div className="min-w-0">
                <p className="font-semibold">{p.label}</p>
                <p className="ub-hint">
                  {names[p.kind]} · {formatDate(p.day)}
                  {p.kind !== "budget" && p.day < today ? " · muddati o‘tgan, prognozdan tashqari" : ""}
                </p>
              </div>
              <div className="ub-row">
                <b className={isIn(p.kind) ? "text-ok" : ""}>
                  {isIn(p.kind) ? "+" : p.kind === "budget" ? "" : "−"}
                  {money(p.amount)}
                </b>
                <button
                  className="ub-link"
                  onClick={() => {
                    setErr("");
                    setClose(p);
                  }}
                >
                  Yopish
                </button>
              </div>
            </div>
          ))}
        </Card>
        <BudgetDonut rows={budgets} spent={data.expenses.reduce((s, p) => s + p.amount, 0)} />
      </div>
      <div className="ub-pair">
        <CashSankey flows={data.flows} />
        <Card title="Agar narx yoki savdo o‘zgarsa">
          <div className="ub-stack">
            <p className="ub-hint">
              Oxirgi 30 to‘liq kun asosida. Tannarx va QQSning savdo hajmiga mutanosib o‘zgarishi faraz qilinadi.
            </p>
            {(
              [
                ["Sotuv hajmi", sales, setSales],
                ["Narx", price, setPrice],
              ] as const
            ).map(([n, v, set]) => (
              <label className="text-sm" key={n}>
                {n} · {v > 0 ? "+" : ""}
                {v}%
                <input
                  className="block w-full mt-2 accent-blue-600"
                  type="range"
                  min="-50"
                  max="50"
                  value={v}
                  onChange={(e) => set(+e.target.value)}
                />
              </label>
            ))}
            <Field label="Qo‘shimcha oylik xarajat">
              <MoneyInput value={cost} onValue={setCost} />
            </Field>
            <p className="ub-note">
              Taxminiy yalpi foyda minus xarajatlar
              <br />
              <strong className="text-xl">{money(Math.round(scenario))}</strong>
            </p>
            <p className="ub-hint">
              Avval · {money(history.grossProfit - history.expenses)}. Ssenariy pul kalendari va buxgalteriyaga yozilmaydi.
            </p>
          </div>
        </Card>
      </div>
      <Modal
        open={dialog}
        onClose={() => show(false)}
        busy={busy}
        title="Yangi reja"
        footer={
          <Button busy={busy} disabled={!amount || !label.trim() || !day} onClick={mutate}>
            Saqlash
          </Button>
        }
      >
        <div className="ub-stack">
          <Field label="Turi">
            <select
              className="input-control h-11 rounded-xl px-3"
              value={kind}
              onChange={(e) => setKind(e.target.value as Kind)}
            >
              {Object.entries(names).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </Field>
          <Field label={kind === "budget" ? "Budjet yo‘nalishi" : "Izoh yoki hamkor"}>
            <Input value={label} onChange={(e) => setLabel(e.target.value)} maxLength={120} />
          </Field>
          <Field label={kind === "budget" ? "Qaysi oy uchun" : "Sana"}>
            <Input
              type={kind === "budget" ? "month" : "date"}
              min={kind === "budget" ? today.slice(0, 7) : today}
              value={kind === "budget" ? day.slice(0, 7) : day}
              onChange={(e) => setDay(e.target.value + (kind === "budget" && e.target.value ? "-01" : ""))}
            />
          </Field>
          <Field label="Summa">
            <MoneyInput value={amount} onValue={setAmount} />
          </Field>
          <p className="ub-hint">Bu reja haqiqiy pulga ta’sir qilmaydi. Budjet bandi prognozda ikkinchi marta ayrilmaydi.</p>
          <ErrorNote message={err} />
        </div>
      </Modal>
      <Confirm
        open={!!close}
        title="Rejani yopish"
        text={close?.label + " · " + money(close?.amount || 0)}
        onCancel={() => setClose(null)}
        onConfirm={mutate}
        busy={busy}
      >
        <ErrorNote message={err} />
      </Confirm>
    </div>
  );
}
