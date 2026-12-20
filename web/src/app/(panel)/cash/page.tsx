"use client";

import { useState } from "react";
import { ArrowDownLeft, ArrowLeft, ArrowUpRight, Building2, Coins, HandCoins, Landmark, Minus, Package, PiggyBank, Plus, Receipt, Settings2, ShieldCheck, Truck, Users, type LucideIcon } from "lucide-react";
import { api, type Customer, type Supplier } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { cn, formatDateTime, formatNumber, formatPrice, monthStart, isoDate } from "@/lib/utils";
import { Button, Card, DateRange, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, MoneyInput, PageHeader, Pager, Segmented, Select, Stat, Table, Td, Th, Toggle, useToast, type Range } from "@/components/ui";
import { paymentRequestId } from "@/components/party";
import { CustomerPicker } from "@/components/pickers";
import { DocActions } from "@/components/doc-print";

type Op = { id: number; createdAt: string; account: "cash" | "bank" | "transit"; method: string; methodLabel: string; amount: number; kind: string; kindLabel: string; category: string | null; party: string | null; taxType: string | null; taxLabel: string | null; note: string; evidence: string; user: string | null; shiftId: number | null };
type Cat = { id: number; name: string; account: string; isActive: boolean };
type Balances = { cash: number; bank: number; transit?: number; transitCard?: number; transitTransfer?: number; cardFee: number; transferFee: number; drawer: number | null };
type Kind = { value: string; label: string; hint: string; icon: LucideIcon; out: boolean };

const KINDS: Kind[] = [
  { value: "expense", label: "Xarajat", hint: "Ijara, svet, transport, xoʻjalik…", icon: Receipt, out: true },
  { value: "supplier_payment", label: "Yetkazib beruvchiga", hint: "Tovar qarzini toʻlash", icon: Truck, out: true },
  { value: "material", label: "Material / inventar", hint: "Paket, lenta, jihoz (1010 / 1080)", icon: Package, out: true },
  { value: "tax", label: "Soliq", hint: "Soliq toʻlovi", icon: Landmark, out: true },
  { value: "encashment", label: "Bankka topshirish", hint: "Kassadagi naqdni bankka", icon: Building2, out: true },
  { value: "withdrawal", label: "Egasi oldi", hint: "Shaxsiy ehtiyojga olindi", icon: HandCoins, out: true },
  { value: "customer_payment", label: "Mijoz qarzini toʻladi", hint: "Nasiya qaytdi", icon: Users, out: false },
  { value: "bank_cash", label: "Bankdan kassaga", hint: "Bankdan naqd olindi", icon: Building2, out: false },
  { value: "deposit", label: "Pul qoʻshish", hint: "Boshlangʻich qoldiq yoki egasi qoʻshdi", icon: PiggyBank, out: false },
  { value: "other_income", label: "Boshqa daromad", hint: "Sotuvdan tashqari kirim", icon: Coins, out: false },
  { value: "claim_in", label: "Kamomad undirildi", hint: "Boshqa shaxsdan (4860)", icon: ShieldCheck, out: false },
];
const CASHIER_KINDS = ["expense", "customer_payment", "deposit"];
const TAXES = [
  { value: "turnover", label: "Aylanmadan olinadigan soliq" },
  { value: "vat", label: "QQS" },
  { value: "profit", label: "Foyda soligʻi" },
  { value: "property", label: "Mol-mulk soligʻi" },
  { value: "land", label: "Yer soligʻi" },
  { value: "dividend", label: "Dividend soligʻi (6416)" },
  { value: "sole_social", label: "YaTT ijtimoiy soligʻi" },
  { value: "other", label: "Boshqa" },
];
const ACCOUNTS: Record<string, string> = { "9410": "Sotish xarajati", "9420": "Maʼmuriy xarajat", "9430": "Boshqa operatsion xarajat" };

export default function CashPage() {
  const { me } = useSession();
  const cashier = me?.role === "cashier";
  const [range, setRange] = useState<Range>({ from: monthStart(), to: isoDate() });
  const [account, setAccount] = useState("");
  const [direction, setDirection] = useState("");
  const [kind, setKind] = useState("");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState<"in" | "out" | null>(null);
  const [cats, setCats] = useState(false);
  const [settling, setSettling] = useState(false);
  const [viewing, setViewing] = useState<number | null>(null);
  const balances = useData(() => api.get<Balances>("/api/cash/balances"), []);
  const [query, setQuery] = useState("");
  const q = useDebounced(query.trim(), 250);
  const params = { from: range.from, to: range.to, account, kind, direction, q };
  const ops = useData(
    () => api.get<{ total: number; income: number; expense: number; internal: number; externalIn: number; externalOut: number; opening: number | null; closing: number | null; items: Op[] }>("/api/cash/operations", { ...params, page, size: 100 }),
    [range.from, range.to, account, kind, direction, page, q],
  );
  const reload = () => {
    balances.reload();
    ops.reload();
  };
  const b = balances.data;
  const d = ops.data;

  return (
    <>
      <PageHeader
        title="Pul va xarajatlar"
        description="Kassa va bankdagi pul, har bir kirim va chiqim. Kassada yoʻq pulni chiqarib boʻlmaydi"
        actions={
          <>
            {!cashier && <ExportButton path="/api/cash/operations" params={params} />}
            {!cashier && (
              <Button variant="soft" onClick={() => setCats(true)}>
                <Settings2 /> Xarajat turlari
              </Button>
            )}
          </>
        }
      />

      <div className="mb-4 grid gap-3 sm:grid-cols-2">
        <button type="button" onClick={() => setCreating("in")} className="neu-press flex cursor-pointer items-center gap-4 rounded-[24px] p-5 text-left">
          <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-ok text-surface">
            <Plus className="size-6" />
          </span>
          <span>
            <span className="block text-[17px] font-semibold">Pul kirdi</span>
            <span className="text-[13px] text-muted">Mijoz qarzi, pul qoʻshish, boshqa daromad</span>
          </span>
        </button>
        <button type="button" onClick={() => setCreating("out")} className="neu-press flex cursor-pointer items-center gap-4 rounded-[24px] p-5 text-left">
          <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-sale text-surface">
            <Minus className="size-6" />
          </span>
          <span>
            <span className="block text-[17px] font-semibold">Pul chiqdi</span>
            <span className="text-[13px] text-muted">Xarajat, yetkazib beruvchi, soliq, bankka topshirish</span>
          </span>
        </button>
      </div>

      <ErrorNote message={balances.error} />
      <div className={cn("mb-5 grid gap-4", !cashier && "grid-cols-2 md:grid-cols-3 xl:grid-cols-5")}>
        {!cashier && <Stat label="Kassada (naqd)" value={formatPrice(b?.cash)} tone={b && b.cash < 0 ? "bad" : undefined} />}
        {!cashier && <Stat label="Bankda (5110)" value={formatPrice(b?.bank)} tone={b && b.bank < 0 ? "bad" : undefined} />}
        {!cashier && (
          <div className="flex flex-col">
            <Stat label="Yoʻlda: karta, Click/Payme (5710)" value={formatPrice(b?.transit)} hint="bankka hali tushmagan" />
            {!!b?.transit && (
              <Button variant="soft" className="mt-2 h-10 text-[13px]" onClick={() => setSettling(true)}>
                <Building2 /> Bankka tushdi
              </Button>
            )}
          </div>
        )}
        {!cashier && <Stat label="Jami pul" value={formatPrice(b ? b.cash + b.bank + (b.transit ?? 0) : undefined)} />}
        <Stat label="Hozir kassa qutisida (smena)" value={b?.drawer !== null && b?.drawer !== undefined ? formatPrice(b.drawer) : "smena yopiq"} />
      </div>

      {!cashier && d && d.opening !== null && (
        <Card className="mb-4">
          <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 text-[14px]">
            <Flow label="Davr boshida" value={d.opening} />
            <span className="text-muted">+</span>
            <Flow label="Kirim" value={d.income} tone="ok" />
            <span className="text-muted">−</span>
            <Flow label="Chiqim" value={d.expense} tone="bad" />
            <span className="text-muted">=</span>
            <Flow label="Davr oxirida" value={d.closing ?? 0} strong />
          </div>
          <p className="mt-4 text-[13px] leading-5 text-muted">
            {account === "cash" ? "Faqat kassa (naqd)" : account === "bank" ? "Faqat bank" : account === "transit" ? "Faqat yo‘ldagi pul" : "Kassa, bank va yo‘ldagi pul"}.
            {d.internal > 0 && ` Kirim va chiqimning har biriga ${formatPrice(d.internal)} ichki o‘tkazma kiradi. Tashqi kirim ${formatPrice(d.externalIn)}, tashqi chiqim ${formatPrice(d.externalOut)}.`}
          </p>
        </Card>
      )}

      <Card>
        <div className="mb-4 flex flex-wrap items-center gap-3">
          <Input aria-label="Amal, sabab yoki hujjat" maxLength={120} value={query} onChange={e => { setQuery(e.target.value); setPage(1); }} className="min-w-48 flex-1" placeholder="Amal №, sabab, hujjat, ism…" />
          {!cashier && <DateRange value={range} onChange={(r) => (setRange(r), setPage(1))} />}
          <Segmented
            label="Yoʻnalish"
            value={direction}
            onChange={(v) => (setDirection(v), setPage(1))}
            options={[
              { value: "", label: "Hammasi" },
              { value: "in", label: "Kirim" },
              { value: "out", label: "Chiqim" },
            ]}
          />
          <Segmented
            label="Hisob"
            value={account}
            onChange={(v) => (setAccount(v), setPage(1))}
            options={[
              { value: "", label: "Barcha hisoblar" },
              { value: "cash", label: "Kassa" },
              { value: "bank", label: "Bank" },
              { value: "transit", label: "Yoʻlda" },
            ]}
          />
          <select value={kind} onChange={(e) => (setKind(e.target.value), setPage(1))} className="neu-inset h-10 rounded-full px-4 text-[13px]" aria-label="Turi">
            <option value="">Barcha turlar</option>
            <option value="sale">Sotuv</option>
            <option value="refund">Qaytarish</option>
            <option value="purchase">Tovar xaridi</option>
            <option value="settle">Bankka tushdi</option>
            <option value="shift_diff">Smena farqi</option>
            <option value="asset">Asosiy vosita xaridi</option>
            <option value="asset_sale">Asosiy vosita sotildi</option>
            {KINDS.map((k) => (
              <option key={k.value} value={k.value}>
                {k.label}
              </option>
            ))}
          </select>
        </div>
        {d && (direction || kind || q || cashier) && (
          <p className="mb-3 text-[13px] text-muted">
            Tanlangan kirim <b className="text-ok">{formatNumber(d.income)}</b> · chiqim <b className="text-sale">{formatNumber(d.expense)}</b> · farq <b>{formatPrice(d.income - d.expense)}</b> · {formatNumber(d.total)} ta operatsiya
          </p>
        )}
        <ErrorNote message={ops.error} />
        {ops.loading && !d ? (
          <Loading />
        ) : !d?.items.length ? (
          <Empty>Operatsiya yoʻq</Empty>
        ) : (
          <>
            {/* Ixcham jadval: har bir operatsiya bitta qatorda (summa va boshqa ustunlar pastga tushmaydi) */}
            <Table className="[&_table]:text-[13px] [&_td]:py-2 [&_td]:whitespace-nowrap">
              <thead>
                <tr>
                  <Th>Vaqt</Th>
                  <Th>Nima</Th>
                  <Th className="w-full">Tafsilot</Th>
                  <Th>Hisob va usul</Th>
                  <Th right>Kirim</Th>
                  <Th right>Chiqim</Th>
                  <Th>Kim</Th>
                </tr>
              </thead>
              <tbody>
                {d.items.map((o) => {
                  const detail = [o.category, o.taxLabel, o.party, o.evidence].filter(Boolean).join(" · ");
                  return (
                    <tr key={o.id} onClick={() => setViewing(o.id)} className="cursor-pointer hover:bg-sunken/60">
                      <Td className="text-muted tabular-nums"><button type="button" className="row-action">№ {o.id} · {formatDateTime(o.createdAt)}</button></Td>
                      <Td>
                        <span className="flex items-center gap-1.5">
                          {o.amount > 0 ? <ArrowDownLeft className="size-3.5 shrink-0 text-ok" /> : <ArrowUpRight className="size-3.5 shrink-0 text-sale" />}
                          {o.kindLabel}
                        </span>
                      </Td>
                      <Td className="max-w-0">
                        <span className="block truncate" title={[detail, o.note].filter(Boolean).join(" — ") || undefined}>
                          {detail || (o.note ? "" : "—")}
                          {o.note && <span className="text-muted">{detail ? " — " : ""}{o.note}</span>}
                        </span>
                      </Td>
                      <Td className="text-muted">
                        {o.account === "cash" ? "Kassa" : o.account === "transit" ? "Yo‘lda" : "Bank"} · {o.methodLabel}
                      </Td>
                      <Td right className="font-medium text-ok">
                        {o.amount > 0 ? formatNumber(o.amount) : ""}
                      </Td>
                      <Td right className="font-medium text-sale">
                        {o.amount < 0 ? formatNumber(-o.amount) : ""}
                      </Td>
                      <Td className="max-w-32 truncate text-muted">{o.user ?? "—"}</Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
            <Pager page={page} size={100} total={d.total} onPage={setPage} />
          </>
        )}
      </Card>
      {creating && (
        <OperationModal
          direction={creating}
          cashier={cashier}
          balances={b ?? null}
          onClose={() => setCreating(null)}
          onDone={() => {
            setCreating(null);
            reload();
          }}
        />
      )}
      {cats && <CategoriesModal onClose={() => setCats(false)} />}
      {viewing && <OpDetail id={viewing} onClose={() => setViewing(null)} />}
      {settling && b && (
        <SettleModal
          balances={b}
          onClose={() => setSettling(false)}
          onDone={() => {
            setSettling(false);
            reload();
          }}
        />
      )}
    </>
  );
}

type OpFull = {
  id: number;
  createdAt: string;
  account: string;
  accountLabel: string;
  methodLabel: string;
  amount: number;
  kindLabel: string;
  category: string | null;
  taxLabel: string | null;
  note: string;
  user: string | null;
  customer: { id: number; name: string; phone: string; debt: number } | null;
  supplier: { id: number; name: string; phone: string; debt: number } | null;
  employee: { id: number; name: string } | null;
  shift: { id: number; number: number } | null;
  ref: { type: string; id: number | null; label: string; total: number | null } | null;
  pair: { id: number; account: string; methodLabel: string; amount: number; note: string }[];
  balanceBefore: number | null;
  balanceAfter: number | null;
  evidence: string;
  expenseVat: number | null;
};

const REF_LINK: Record<string, (id: number) => string> = {
  shift: (id) => `/shifts?id=${id}`,
};

/** Pul amalining to'liq tafsiloti (tarixdagi qatorni bosganda). */
function OpDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { data, error } = useData(() => api.get<OpFull>(`/api/cash/operations/${id}`), [id]);
  const income = (data?.amount ?? 0) > 0;
  const rows: [string, React.ReactNode][] = data
    ? [
        ["Amal turi", data.kindLabel],
        ["Sana va vaqt", formatDateTime(data.createdAt)],
        ["Hisob", data.accountLabel],
        ["Toʻlov usuli", data.methodLabel],
        ["Xarajat turi", data.category],
        ["Soliq turi", data.taxLabel],
        ["Mijoz", data.customer && `${data.customer.name}${data.customer.phone ? ` · ${data.customer.phone}` : ""} (hozirgi qarzi ${formatNumber(data.customer.debt)})`],
        ["Yetkazib beruvchi", data.supplier && `${data.supplier.name}${data.supplier.phone ? ` · ${data.supplier.phone}` : ""} (qarzimiz ${formatNumber(data.supplier.debt)})`],
        ["Xodim", data.employee?.name],
        [
          "Bogʻliq hujjat",
          data.ref &&
            (data.ref.id && REF_LINK[data.ref.type] ? (
              <a href={REF_LINK[data.ref.type](data.ref.id)} className="text-brass underline">
                {data.ref.label}
              </a>
            ) : (
              data.ref.label
            )),
        ],
        [
          "Smena",
          data.shift && (
            <a href={`/shifts?id=${data.shift.id}`} className="text-brass underline">
              #{data.shift.number}
            </a>
          ),
        ],
        ["Kim kiritdi", data.user],
        ["Sabab", data.note],
        ["Asos hujjati", data.evidence],
        ["Shu jumladan QQS", data.expenseVat ? formatPrice(data.expenseVat) : null],
        ["Amaldan oldingi qoldiq", data.balanceBefore !== null ? formatPrice(data.balanceBefore) : null],
        ["Amal raqami", `№ ${data.id}`],
      ]
    : [];
  return (
    <Modal
      open
      onClose={onClose}
      title={data ? data.kindLabel : "Amal"}
      footer={
        data && (
          <>
            <span className="mr-auto flex gap-2">
              <DocActions
                build={() => ({
                  title: `${data.kindLabel} № ${data.id}`,
                  filename: `pul-amali-${data.id}`,
                  subtitle: formatDateTime(data.createdAt),
                  statsTitle: "Amal",
                  stats: [
                    { label: income ? "Kirim" : "Chiqim", value: Math.abs(data.amount) },
                    ...rows.filter(([, v]) => typeof v === "string" && v).map(([k, v]) => ({ label: k, value: v as string, kind: "text" as const })),
                    ...(data.balanceAfter !== null ? [{ label: "Qoldiq (shu amaldan keyin)", value: data.balanceAfter }] : []),
                  ],
                })}
              />
            </span>
            <Button variant="soft" onClick={onClose}>
              Yopish
            </Button>
          </>
        )
      }
    >
      <ErrorNote message={error} />
      {!data ? (
        <Loading />
      ) : (
        <>
          <div className={cn("flex flex-wrap items-center gap-4 rounded-3xl p-5 wrap-anywhere", income ? "bg-ok/10" : "bg-sale/10")}>
            <span className={cn("grid size-12 place-items-center rounded-full", income ? "bg-ok/20 text-ok" : "bg-sale/20 text-sale")}>
              {income ? <ArrowDownLeft className="size-6" /> : <ArrowUpRight className="size-6" />}
            </span>
            <span>
              <span className="block text-[13px] text-muted">{income ? "Kirim" : "Chiqim"}</span>
              <span className={cn("text-price block text-[28px] font-semibold", income ? "text-ok" : "text-sale")}>
                {income ? "+" : "−"}
                {formatPrice(Math.abs(data.amount))}
              </span>
            </span>
            {data.balanceAfter !== null && (
              <span className="ml-auto text-right">
                <span className="block text-[12px] text-muted">Qoldiq shu amaldan keyin</span>
                <span className="text-price block text-[16px] font-medium">{formatPrice(data.balanceAfter)}</span>
              </span>
            )}
          </div>
          <dl className="mt-4 rounded-2xl bg-raised px-4 py-1 text-[14px] shadow-soft-sm">
            {rows.filter(([, v]) => v !== null && v !== undefined && v !== "").map(([k, v]) => (
              <div key={k} className="flex flex-wrap justify-between gap-4 border-b border-line/50 py-2 last:border-0">
                <dt className="text-muted">{k}</dt>
                <dd className={cn("min-w-0 wrap-anywhere text-right", (v === null || v === undefined || v === "") && "text-muted/70 italic")}>{v === null || v === undefined || v === "" ? "—" : v}</dd>
              </div>
            ))}
          </dl>
          {data.pair.length > 0 && (
            <div className="mt-4">
              <p className="mb-1.5 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">Shu amalning ikkinchi tomoni</p>
              {data.pair.map((x) => (
                <div key={x.id} className="neu-inset flex justify-between gap-3 rounded-2xl px-4 py-2.5 text-[14px]">
                  <span>
                    {x.account === "cash" ? "Kassa" : x.account === "bank" ? "Bank" : "Yoʻldagi pul"} · {x.methodLabel}
                    {x.note && <span className="block text-[12px] text-muted">{x.note}</span>}
                  </span>
                  <span className={cn("text-price", x.amount > 0 ? "text-ok" : "text-sale")}>
                    {x.amount > 0 ? "+" : "−"}
                    {formatNumber(Math.abs(x.amount))}
                  </span>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </Modal>
  );
}

function Flow({ label, value, tone, strong }: { label: string; value: number; tone?: "ok" | "bad"; strong?: boolean }) {
  return (
    <span>
      <span className="block text-[12px] text-muted">{label}</span>
      <span className={cn("text-price text-[17px]", strong && "text-[20px] font-semibold", tone === "ok" && "text-ok", tone === "bad" && "text-sale")}>{formatNumber(value)} soʻm</span>
    </span>
  );
}

function OperationModal({ direction, cashier, balances, onClose, onDone }: { direction: "in" | "out"; cashier: boolean; balances: Balances | null; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const kinds = KINDS.filter((k) => k.out === (direction === "out") && (!cashier || CASHIER_KINDS.includes(k.value)));
  const [kind, setKind] = useState<string | null>(kinds.length === 1 ? kinds[0].value : null);
  const [amount, setAmount] = useState(0);
  const [method, setMethod] = useState("cash");
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [picker, setPicker] = useState(false);
  const [supplierId, setSupplierId] = useState<number | null>(null);
  const [taxType, setTaxType] = useState("turnover");
  const [vat, setVat] = useState(0);
  const { settings } = useSession();
  const vatPayer = settings?.tax.regime === "vat";
  const dividendRate = settings?.tax.entity === "llc" ? (settings?.tax.dividendRate ?? 5) : null;
  const [note, setNote] = useState("");
  const [evidence, setEvidence] = useState("");
  const [requestId] = useState(paymentRequestId);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cats = useData(() => (kind === "expense" ? api.get<Cat[]>("/api/cash/categories") : Promise.resolve([] as Cat[])), [kind]);
  const suppliers = useData(() => (kind === "supplier_payment" ? api.get<Supplier[]>("/api/suppliers") : Promise.resolve([] as Supplier[])), [kind]);
  const [account, setAccount] = useState<"1010" | "1080">("1010");
  const supplier = suppliers.data?.find((s) => s.id === supplierId);
  const current = KINDS.find((k) => k.value === kind);
  const realMethod = kind === "encashment" ? "cash" : kind === "bank_cash" ? "bank" : cashier && kind !== "customer_payment" ? "cash" : method;
  const inTransit = kind === "customer_payment" && (realMethod === "card" || realMethod === "transfer");
  const reducing = direction === "out" || kind === "bank_cash";
  const isCash = realMethod === "cash";
  const available = balances ? (cashier ? (isCash ? balances.drawer : null) : inTransit ? (balances.transit ?? 0) : isCash ? balances.cash : balances.bank) : null;
  const short = reducing && available !== null && amount > Math.max(0, available);
  const after = available === null ? null : available + (reducing ? -amount : amount);

  const valid =
    kind &&
    amount > 0 && amount <= 1_000_000_000_000 &&
    (kind !== "expense" || !vat || vat < amount) &&
    (kind !== "other_income" || Boolean(note.trim())) &&
    !short &&
    (kind !== "expense" || categoryId) &&
    (kind !== "customer_payment" || customer) &&
    (kind !== "supplier_payment" || supplierId) &&
    (kind !== "customer_payment" || !customer || amount <= customer.debt);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const receipt = await api.post<{ id: number }>("/api/cash/operations", {
        requestId, evidence,
        kind,
        amount,
        method: realMethod,
        categoryId: kind === "expense" ? categoryId : null,
        customerId: kind === "customer_payment" ? customer?.id : null,
        supplierId: kind === "supplier_payment" ? supplierId : null,
        account: kind === "material" ? account : null,
        taxType: kind === "tax" ? taxType : null,
        vat: kind === "expense" && vatPayer ? vat : 0,
        note,
      });
      toast(`№ ${receipt.id} · ${current?.label} · ${formatNumber(amount)} soʻm saqlandi`);
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title={
        <span className="flex items-center gap-2">
          {kind && kinds.length > 1 && (
            <button type="button" disabled={busy} onClick={() => { setKind(null); setAmount(0); setMethod("cash"); setNote(""); setEvidence(""); setVat(0); setCustomer(null); setSupplierId(null); setCategoryId(null); setError(null); }} aria-label="Orqaga" className="neu-press grid size-9 cursor-pointer place-items-center rounded-full">
              <ArrowLeft className="size-4" />
            </button>
          )}
          {direction === "in" ? "Pul kirdi" : "Pul chiqdi"}
          {current ? `: ${current.label}` : ""}
        </span>
      }
      footer={
        kind && (
          <>
            <Button variant="soft" onClick={onClose}>
              Bekor
            </Button>
            <Button busy={busy} disabled={!valid} onClick={save} variant={direction === "out" ? "danger" : "ok"}>
              {direction === "out" ? "Chiqimni saqlash" : "Kirimni saqlash"}
            </Button>
          </>
        )
      }
    >
      {!kind ? (
        <div className="grid gap-2 sm:grid-cols-2">
          {kinds.map((k) => (
            <button key={k.value} type="button" onClick={() => setKind(k.value)} className="neu-press flex cursor-pointer items-center gap-3 rounded-2xl p-4 text-left">
              <span className={cn("grid size-10 shrink-0 place-items-center rounded-xl", direction === "out" ? "bg-sale/10 text-sale" : "bg-ok/10 text-ok")}>
                <k.icon className="size-5" />
              </span>
              <span className="min-w-0">
                <span className="block text-[15px] font-medium">{k.label}</span>
                <span className="block text-[12px] text-muted">{k.hint}</span>
              </span>
            </button>
          ))}
        </div>
      ) : (
        <div className="flex flex-col gap-3">
          {kind === "expense" && (
            <Field label="Nima uchun">
              <div className="flex flex-wrap gap-1.5">
                {cats.data
                  ?.filter((c) => c.isActive)
                  .map((c) => (
                    <button key={c.id} type="button" onClick={() => setCategoryId(c.id)} className={cn("h-9 cursor-pointer rounded-full px-3.5 text-[13px] font-medium", categoryId === c.id ? "bg-brass text-surface" : "neu-press text-muted")}>
                      {c.name}
                    </button>
                  ))}
              </div>
            </Field>
          )}
          {kind === "customer_payment" && (
            <Field label="Mijoz">
              <button type="button" onClick={() => setPicker(true)} className="neu-press flex h-12 w-full cursor-pointer items-center rounded-2xl px-4 text-left text-[14px]">
                {customer ? (
                  <span>
                    {customer.name} · qarzi <span className="text-warn">{formatPrice(customer.debt)}</span>
                  </span>
                ) : (
                  <span className="text-muted">Mijozni tanlang</span>
                )}
              </button>
            </Field>
          )}
          {kind === "supplier_payment" && (
            <Field label="Yetkazib beruvchi" hint={supplier ? (supplier.debt > 0 ? `Bizning qarzimiz: ${formatPrice(supplier.debt)}` : "Qarzimiz yoʻq: toʻlov oldindan toʻlov boʻlib yoziladi") : undefined}>
              <Select
                value={supplierId ?? ""}
                onChange={(e) => {
                  const id = Number(e.target.value) || null;
                  setSupplierId(id);
                  const s = suppliers.data?.find((x) => x.id === id);
                  setAmount(Math.max(0, s?.debt ?? 0));
                }}
              >
                <option value="">Tanlang</option>
                {suppliers.data?.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                    {s.debt > 0 ? ` (qarz ${formatNumber(s.debt)})` : ""}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          {kind === "material" && (
            <Segmented
              label="Hisob"
              value={account}
              onChange={setAccount}
              options={[
                { value: "1010", label: "1010 Materiallar" },
                { value: "1080", label: "1080 Inventar, xoʻjalik jihozlari" },
              ]}
            />
          )}
          {kind === "tax" && (
            <Field label="Soliq turi">
              <Select value={taxType} onChange={(e) => setTaxType(e.target.value)}>
                {TAXES.map((t) => (
                  <option key={t.value} value={t.value}>
                    {t.label}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          {kind === "bank_cash" ? (
            <p className="text-sm text-muted">Bankdagi mablag‘ kamayadi. Kassadagi naqd pul xuddi shu summaga ortadi.</p>
          ) : kind !== "encashment" ? (
            <Field label={direction === "out" ? "Pul qayerdan chiqdi" : "Pul qayerga tushdi"}>
              <Segmented
                label="Usul"
                value={method}
                onChange={setMethod}
                options={[
                  { value: "cash", label: "Naqd (kassa)" },
                  ...(!cashier || kind === "customer_payment" ? [
                    { value: "card", label: "Karta" },
                    { value: "transfer", label: "Click / Payme" },
                  ] : []),
                  ...(cashier ? [] : [{ value: "bank", label: "Bank hisob raqami" }]),
                ]}
              />
            </Field>
          ) : (
            <p className="text-[13px] text-muted">Naqd pul kassadan olinib bank hisobiga topshiriladi. Jami pul oʻzgarmaydi.</p>
          )}
          <Field label="Summa (soʻm)">
            <MoneyInput autoFocus value={amount} onValue={setAmount} className="text-[20px] font-semibold" />
          </Field>
          {amount > 1_000_000_000_000 && <ErrorNote message="Amal summasi 1 trln so‘mdan oshmasin" />}
          {kind === "customer_payment" && customer && amount > customer.debt && <ErrorNote message="To‘lov mijoz qarzidan oshdi" />}
          {kind === "supplier_payment" && supplier && amount > Math.max(0, supplier.debt) && (
            <p className="text-sm text-warn">To‘lovdan keyin bo‘nak {formatPrice(amount - supplier.debt)} bo‘ladi.</p>
          )}
          {available !== null && (
            <div className={cn("rounded-2xl px-4 py-3 text-[13px]", short ? "bg-sale/10 text-sale" : "bg-raised shadow-soft-sm")}>
              {inTransit ? "Yo‘lda" : isCash ? "Kassada" : "Bankda"} hozir: <b>{formatNumber(available)} soʻm</b>
              {amount > 0 && after !== null && (
                <>
                  {" "}
                  → operatsiyadan keyin: <b>{formatNumber(after)} soʻm</b>
                </>
              )}
              {short && <span className="mt-1 block">Pul yetarli emas. Pul haqiqatda bor boʻlsa, avval «Pul kirdi → Pul qoʻshish» bilan qoldiqni kiriting.</span>}
            </div>
          )}
          {balances && amount > 0 && (kind === "bank_cash" || kind === "encashment") && (
            <p className="text-sm text-muted">{kind === "bank_cash" ? "Kassada" : "Bankda"} amaldan keyin <b>{formatPrice((kind === "bank_cash" ? balances.cash : balances.bank) + amount)}</b></p>
          )}
          {kind === "expense" && vatPayer && vat > 0 && vat >= amount && <ErrorNote message="QQS summasi xarajatdan kichik bo‘lsin" />}
          {kind === "expense" && vatPayer && (
            <Field label="Shu jumladan QQS (hisob-faktura boʻyicha)" hint="Ijara, kommunal, xizmat: ESF dagi QQS 4410 ga yoziladi va sotuv QQSidan ayiriladi. Hisob-faktura boʻlmasa — 0">
              <MoneyInput value={vat} onValue={setVat} />
            </Field>
          )}
          {kind === "withdrawal" && amount > 0 && (
            <p className="rounded-2xl bg-raised px-4 py-3 text-[13px] shadow-soft-sm">
              {dividendRate !== null ? (
                <>
                  MChJ: egasi olgan pul — <b>dividend</b>. Qoʻlga {formatNumber(amount)} soʻm berilsa, yalpi dividend {formatNumber(Math.round((amount * 100) / (100 - dividendRate)))}, ushlanadigan soliq ({dividendRate}%){" "}
                  {formatNumber(Math.round((amount * 100) / (100 - dividendRate)) - amount)} soʻm (6416, byudjetga toʻlanadi). Dividend taqsimlanmagan foydadan (8710) beriladi.
                </>
              ) : (
                <>YaTT: tadbirkorning shaxsiy ehtiyojiga olgan puli — soliq solinmaydi, kapitaldan (8710) kamayadi.</>
              )}
            </p>
          )}
          <Field label={kind === "other_income" ? "Sabab (majburiy)" : "Sabab yoki izoh"}>
            <Input value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} placeholder={direction === "in" ? "Kimdan va nima uchun olindi" : "Kimga va nima uchun berildi"} />
          </Field>
          <Field label="Asos hujjati" hint="Ixtiyoriy. Amal raqami, vaqti va kim kiritgani avtomatik saqlanadi.">
            <Input value={evidence} maxLength={120} onChange={e => setEvidence(e.target.value)} placeholder="Chek, dalolatnoma yoki bank hujjati №" />
          </Field>
          <ErrorNote message={error} />
        </div>
      )}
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

/** Yo'ldagi pul (5710) bankka tushdi: bank ko'chirmasidagi summa kiritiladi, farqi — ekvayring komissiyasi (9410). */
function SettleModal({ balances, onClose, onDone }: { balances: Balances; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [method, setMethod] = useState<"card" | "transfer">((balances.transitCard ?? 0) > 0 ? "card" : "transfer");
  const have = method === "card" ? (balances.transitCard ?? 0) : (balances.transitTransfer ?? 0);
  const fee = method === "card" ? balances.cardFee : balances.transferFee;
  const suggested = have - fee;
  const [received, setReceived] = useState<number | null>(null);
  const value = received ?? suggested;
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ fee: number }>("/api/cash/settle", { method, expectedAmount: have, received });
      toast(`Bankka oʻtdi${r.fee ? `, komissiya ${formatNumber(r.fee)} soʻm` : ""}`, "ok");
      onDone();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      open
      onClose={onClose}
      title="Yoʻldagi pul bankka tushdi"
      footer={
        <Button onClick={save} busy={busy} disabled={have <= 0 || value > have}>
          Saqlash
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Segmented
          label="Usul"
          value={method}
          onChange={(v) => (setMethod(v), setReceived(null))}
          options={[
            { value: "card", label: `Karta (${formatNumber(balances.transitCard ?? 0)})` },
            { value: "transfer", label: `Click/Payme (${formatNumber(balances.transitTransfer ?? 0)})` },
          ]}
        />
        <Field label="Bank koʻchirmasi boʻyicha tushgan summa" hint={`Yoʻlda: ${formatNumber(have)} soʻm. Tushumlardan ${formatNumber(fee)} soʻm komissiya ayirilgach, kutilgan summa: ${formatNumber(suggested)}`}>
          <MoneyInput autoFocus value={value} onValue={setReceived} />
        </Field>
        <p className="rounded-2xl bg-raised px-4 py-3 text-[13px] shadow-soft-sm">
          Komissiya (9410): <b>{formatNumber(Math.max(0, have - value))} soʻm</b>. Provodka: Dt 5110 + Dt 9410 — Kt 5710.
        </p>
      </div>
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
        <Input aria-label="Xarajat turi nomi" value={name} onChange={(e) => setName(e.target.value)} placeholder="Masalan: Ijara" className="min-w-48 flex-1" />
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
