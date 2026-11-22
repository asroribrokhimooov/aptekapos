"use client";

import { useState } from "react";
import { ArrowDownLeft, ArrowUpRight, Plus, Settings2 } from "lucide-react";
import { api, type Customer, type Supplier } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, formatDateTime, formatNumber, formatPrice, monthStart, isoDate } from "@/lib/utils";
import { Button, Card, DateRange, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, MoneyInput, PageHeader, Pager, Segmented, Stat, Table, Td, Th, Toggle, useToast, type Range } from "@/components/ui";
import { CustomerPicker } from "@/components/pickers";

type Op = { id: number; createdAt: string; account: "cash" | "bank"; method: string; methodLabel: string; amount: number; kind: string; kindLabel: string; category: string | null; party: string | null; taxType: string | null; taxLabel: string | null; note: string; user: string | null; shiftId: number | null };
type Cat = { id: number; name: string; account: string; isActive: boolean };
type Employee = { id: number; fullName: string; isActive: boolean };

const KINDS = [
  { value: "expense", label: "Xarajat", out: true },
  { value: "customer_payment", label: "Mijoz qarzini toʻladi", out: false },
  { value: "supplier_payment", label: "Yetkazib beruvchiga toʻlov", out: true },
  { value: "salary", label: "Ish haqi toʻlovi", out: true },
  { value: "tax", label: "Soliq toʻlovi", out: true },
  { value: "encashment", label: "Inkassatsiya (kassadan bankka)", out: true },
  { value: "withdrawal", label: "Egasi oldi", out: true },
  { value: "deposit", label: "Kassaga pul qoʻshildi", out: false },
  { value: "other_income", label: "Boshqa daromad", out: false },
];
const CASHIER_KINDS = ["expense", "customer_payment", "deposit"];
const TAXES = [
  { value: "turnover", label: "Aylanmadan olinadigan soliq" },
  { value: "vat", label: "QQS" },
  { value: "profit", label: "Foyda soligʻi" },
  { value: "pit", label: "JShDS" },
  { value: "social", label: "Ijtimoiy soliq" },
  { value: "property", label: "Mol-mulk soligʻi" },
  { value: "land", label: "Yer soligʻi" },
  { value: "other", label: "Boshqa" },
];
const ACCOUNTS: Record<string, string> = { "9410": "Sotish xarajati", "9420": "Maʼmuriy xarajat", "9430": "Boshqa operatsion xarajat" };

export default function CashPage() {
  const { me } = useSession();
  const cashier = me?.role === "cashier";
  const [range, setRange] = useState<Range>({ from: monthStart(), to: isoDate() });
  const [account, setAccount] = useState("");
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const [cats, setCats] = useState(false);
  const balances = useData(() => api.get<{ cash: number; bank: number; drawer: number | null }>("/api/cash/balances"), []);
  const params = { from: range.from, to: range.to, account, kind };
  const ops = useData(() => api.get<{ total: number; income: number; expense: number; items: Op[] }>("/api/cash/operations", { ...params, page, size: 100 }), [range.from, range.to, account, kind, page]);
  const reload = () => {
    balances.reload();
    ops.reload();
  };

  return (
    <>
      <PageHeader
        title="Pul va xarajatlar"
        description="Kassa va bank qoldigʻi, barcha kirim-chiqimlar"
        actions={
          <>
            {!cashier && <ExportButton path="/api/cash/operations" params={params} />}
            {!cashier && (
              <Button variant="soft" onClick={() => setCats(true)}>
                <Settings2 /> Xarajat turlari
              </Button>
            )}
            <Button onClick={() => setCreating(true)}>
              <Plus /> Operatsiya
            </Button>
          </>
        }
      />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
        {!cashier && <Stat label="Kassa (naqd)" value={formatPrice(balances.data?.cash)} />}
        {!cashier && <Stat label="Bank / karta hisobi" value={formatPrice(balances.data?.bank)} />}
        <Stat label="Hozir kassada (smena)" value={balances.data?.drawer !== null && balances.data?.drawer !== undefined ? formatPrice(balances.data.drawer) : "smena yopiq"} />
        <Stat label="Davr kirimi" value={formatPrice(ops.data?.income)} tone="ok" />
        <Stat label="Davr chiqimi" value={formatPrice(ops.data?.expense)} tone="bad" />
      </div>
      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          {!cashier && <DateRange value={range} onChange={(r) => (setRange(r), setPage(1))} />}
          <Segmented
            label="Hisob"
            value={account}
            onChange={(v) => (setAccount(v), setPage(1))}
            options={[
              { value: "", label: "Hammasi" },
              { value: "cash", label: "Kassa" },
              { value: "bank", label: "Bank" },
            ]}
          />
          <select value={kind} onChange={(e) => (setKind(e.target.value), setPage(1))} className="neu-inset h-10 rounded-full px-4 text-[13px]" aria-label="Turi">
            <option value="">Barcha turlar</option>
            <option value="sale">Sotuv</option>
            <option value="refund">Qaytarish</option>
            <option value="purchase">Kirim (xarid) toʻlovi</option>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </select>
        </div>
        <ErrorNote message={ops.error} />
        {ops.loading && !ops.data ? (
          <Loading />
        ) : !ops.data?.items.length ? (
          <Empty>Operatsiya yoʻq</Empty>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Vaqt</Th>
                  <Th>Turi</Th>
                  <Th>Tafsilot</Th>
                  <Th>Hisob</Th>
                  <Th right>Summa</Th>
                  <Th>Xodim</Th>
                </tr>
              </thead>
              <tbody>
                {ops.data.items.map((o) => (
                  <tr key={o.id}>
                    <Td className="whitespace-nowrap text-muted">{formatDateTime(o.createdAt)}</Td>
                    <Td>
                      <span className="flex items-center gap-1.5">
                        {o.amount > 0 ? <ArrowDownLeft className="size-4 text-ok" /> : <ArrowUpRight className="size-4 text-sale" />}
                        {o.kindLabel}
                      </span>
                    </Td>
                    <Td className="max-w-72 text-[13px]">
                      <span className="block truncate">{[o.category, o.taxLabel, o.party].filter(Boolean).join(" · ") || "—"}</span>
                      {o.note && <span className="block truncate text-muted">{o.note}</span>}
                    </Td>
                    <Td className="text-[13px] text-muted">
                      {o.account === "cash" ? "Kassa" : "Bank"} · {o.methodLabel}
                    </Td>
                    <Td right className={o.amount > 0 ? "text-ok" : "text-sale"}>
                      {o.amount > 0 ? "+" : "−"}
                      {formatNumber(Math.abs(o.amount))}
                    </Td>
                    <Td className="text-[13px] text-muted">{o.user ?? "—"}</Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager page={page} size={100} total={ops.data.total} onPage={setPage} />
          </>
        )}
      </Card>
      {creating && (
        <OperationModal
          cashier={cashier}
          onClose={() => setCreating(false)}
          onDone={() => {
            setCreating(false);
            reload();
          }}
        />
      )}
      {cats && <CategoriesModal onClose={() => setCats(false)} />}
    </>
  );
}

function OperationModal({ cashier, onClose, onDone }: { cashier: boolean; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState("expense");
  const [amount, setAmount] = useState(0);
  const [method, setMethod] = useState("cash");
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [picker, setPicker] = useState(false);
  const [supplierId, setSupplierId] = useState<number | null>(null);
  const [employeeId, setEmployeeId] = useState<number | null>(null);
  const [taxType, setTaxType] = useState("turnover");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cats = useData(() => api.get<Cat[]>("/api/cash/categories"), []);
  const suppliers = useData(() => (kind === "supplier_payment" ? api.get<Supplier[]>("/api/suppliers", { debt: true }) : Promise.resolve([] as Supplier[])), [kind]);
  const employees = useData(() => (kind === "salary" ? api.get<Employee[]>("/api/payroll/employees") : Promise.resolve([] as Employee[])), [kind]);
  const kinds = KINDS.filter((k) => !cashier || CASHIER_KINDS.includes(k.value));
  const supplier = suppliers.data?.find((s) => s.id === supplierId);

  const valid =
    amount > 0 &&
    (kind !== "expense" || categoryId) &&
    (kind !== "customer_payment" || customer) &&
    (kind !== "supplier_payment" || supplierId) &&
    (kind !== "salary" || employeeId);

  return (
    <Modal
      open
      onClose={onClose}
      title="Yangi operatsiya"
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button
            busy={busy}
            disabled={!valid}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await api.post("/api/cash/operations", {
                  kind,
                  amount,
                  method: kind === "encashment" ? "cash" : method,
                  categoryId: kind === "expense" ? categoryId : null,
                  customerId: kind === "customer_payment" ? customer?.id : null,
                  supplierId: kind === "supplier_payment" ? supplierId : null,
                  employeeId: kind === "salary" ? employeeId : null,
                  taxType: kind === "tax" ? taxType : null,
                  note,
                });
                toast("Saqlandi");
                onDone();
              } catch (e) {
                setError((e as Error).message);
                setBusy(false);
              }
            }}
          >
            Saqlash
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Operatsiya turi">
          <select value={kind} onChange={(e) => setKind(e.target.value)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
            {kinds.map((k) => (
              <option key={k.value} value={k.value}>
                {k.out ? "↗ " : "↙ "}
                {k.label}
              </option>
            ))}
          </select>
        </Field>
        {kind === "expense" && (
          <Field label="Xarajat turi">
            <select value={categoryId ?? ""} onChange={(e) => setCategoryId(Number(e.target.value) || null)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
              <option value="">Tanlang</option>
              {cats.data
                ?.filter((c) => c.isActive)
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
            </select>
          </Field>
        )}
        {kind === "customer_payment" && (
          <Field label="Mijoz">
            <button type="button" onClick={() => setPicker(true)} className="neu-press flex h-12 w-full cursor-pointer items-center rounded-2xl px-4 text-left text-[14px]">
              {customer ? (
                <span>
                  {customer.name} · qarz <span className="text-brass">{formatPrice(customer.debt)}</span>
                </span>
              ) : (
                <span className="text-muted">Mijozni tanlang</span>
              )}
            </button>
          </Field>
        )}
        {kind === "supplier_payment" && (
          <Field label="Yetkazib beruvchi" hint={supplier ? `Qarzimiz: ${formatPrice(supplier.debt)}` : undefined}>
            <select
              value={supplierId ?? ""}
              onChange={(e) => {
                const id = Number(e.target.value) || null;
                setSupplierId(id);
                const s = suppliers.data?.find((x) => x.id === id);
                if (s && s.debt > 0) setAmount(s.debt);
              }}
              className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]"
            >
              <option value="">Tanlang</option>
              {suppliers.data?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} — {formatNumber(s.debt)}
                </option>
              ))}
            </select>
          </Field>
        )}
        {kind === "salary" && (
          <Field label="Xodim" hint="Hisoblangan ish haqi qarzidan kamayadi">
            <select value={employeeId ?? ""} onChange={(e) => setEmployeeId(Number(e.target.value) || null)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
              <option value="">Tanlang</option>
              {employees.data
                ?.filter((x) => x.isActive)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.fullName}
                  </option>
                ))}
            </select>
          </Field>
        )}
        {kind === "tax" && (
          <Field label="Soliq turi">
            <select value={taxType} onChange={(e) => setTaxType(e.target.value)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
              {TAXES.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Summa">
          <MoneyInput autoFocus value={amount} onValue={setAmount} />
        </Field>
        {kind !== "encashment" && (
          <Field label="Usul">
            <Segmented
              label="Usul"
              value={method}
              onChange={setMethod}
              options={[
                { value: "cash", label: "Naqd (kassa)" },
                { value: "card", label: "Karta" },
                { value: "transfer", label: "Oʻtkazma" },
                ...(cashier ? [] : [{ value: "bank", label: "Bank" }]),
              ]}
            />
          </Field>
        )}
        {kind === "encashment" && <p className="text-[13px] text-muted">Naqd pul kassadan olinib bank hisobiga topshiriladi.</p>}
        <Field label="Izoh">
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
      </div>
      <CustomerPicker
        open={picker}
        onClose={() => setPicker(false)}
        onPick={(c) => {
          setCustomer(c);
          setAmount(c.debt);
          setPicker(false);
        }}
      />
    </Modal>
  );
}

function CategoriesModal({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const { data, reload } = useData(() => api.get<Cat[]>("/api/cash/categories"), []);
  const [name, setName] = useState("");
  const [account, setAccount] = useState("9430");
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  return (
    <Modal open onClose={onClose} title="Xarajat turlari" wide>
      <p className="mb-4 text-[13px] text-muted">Har bir xarajat turi buxgalteriyada tegishli hisobga yoziladi va moliyaviy natijalar hisobotida (2-shakl) koʻrinadi.</p>
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim()) return;
          run(() => api.post("/api/cash/categories", { name, account }));
          setName("");
        }}
      >
        <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Masalan: Ijara" className="min-w-48 flex-1" />
        <select value={account} onChange={(e) => setAccount(e.target.value)} className="neu-inset h-12 rounded-2xl px-4 text-[14px]">
          {Object.entries(ACCOUNTS).map(([k, v]) => (
            <option key={k} value={k}>
              {k} — {v}
            </option>
          ))}
        </select>
        <Button type="submit" disabled={!name.trim()}>
          Qoʻshish
        </Button>
      </form>
      <ul className="mt-4 flex flex-col gap-1.5">
        {data?.map((c) => (
          <li key={c.id} className={cn("neu-inset flex flex-wrap items-center gap-3 rounded-2xl px-4 py-2", !c.isActive && "opacity-60")}>
            <span className="min-w-0 flex-1 text-[14px]">{c.name}</span>
            <select value={c.account} onChange={(e) => run(() => api.patch(`/api/cash/categories/${c.id}`, { ...c, account: e.target.value }))} className="h-9 rounded-full bg-transparent px-2 text-[12px] text-muted">
              {Object.entries(ACCOUNTS).map(([k, v]) => (
                <option key={k} value={k}>
                  {k} — {v}
                </option>
              ))}
            </select>
            <Toggle checked={c.isActive} onChange={(v) => run(() => api.patch(`/api/cash/categories/${c.id}`, { ...c, isActive: v }))} label="" />
          </li>
        ))}
      </ul>
    </Modal>
  );
}
