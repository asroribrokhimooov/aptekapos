"use client";

import { useState } from "react";
import { CalendarCheck2, CheckCircle2, ChevronRight, FileSpreadsheet, FileText, Plus } from "lucide-react";
import { api, download } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { useSession } from "@/lib/session";
import { cn, formatDate, formatDateTime, formatNumber, formatPrice, isoDate, monthStart } from "@/lib/utils";
import { Badge, Button, Card, Confirm, DateInput, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, MoneyInput, MonthInput, type Range, Segmented, Select, Stat, Table, Td, Th, useToast } from "@/components/ui";

// ---------------------------------------------------------------- turlar

type GroupAccount = { code: string; name: string; type: string; opening: number; debit: number; credit: number; closing: number };
type Group = { key: string; title: string; accounts: GroupAccount[] };
type Overview = {
  settings: { stockAccount: string; autoClose: boolean; doubtfulDays: number; shortageExpenseDays: number };
  goodsAccount: string;
  shortages: { count: number; amount: number };
  assets: { count: number; residual: number };
  doubtful: { count: number; amount: number };
  supplierPrepaid: number;
  advances: number;
  employeeDebts: number;
  lastClose: { period: string; closedAt: string; auto: boolean; summary: Record<string, number> } | null;
  previousPeriod: string;
  previousClosed: boolean;
};
type Shortage = { id: number; createdAt: string; source: string; sourceLabel: string; description: string; amount: number; resolved: number; left: number; status: "open" | "closed"; resolutions: { date: string; kind: string; amount: number; party: string; note: string; user: string }[] };
type Asset = { id: number; name: string; inventoryNo: string; account: string; accountName: string; expenseAccount: string; cost: number; salvage: number; lifeMonths: number; acquiredAt: string; accumulated: number; residual: number; monthly: number; status: "active" | "disposed"; disposedAt: string | null; note: string };
type Employee = { id: number; fullName: string };

const MONTHS = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avgust", "sentabr", "oktabr", "noyabr", "dekabr"];
export const periodLabel = (p: string) => {
  const [y, m] = p.split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
};

/** Saldo: aktiv hisobda debet (+), passivda kredit (+) — odamga tushunarli ishora bilan. */
const sideAmount = (a: GroupAccount) => (a.type === "L" || a.type === "C" || a.type === "R" ? -a.closing : a.closing);

function prevMonthRange(): Range {
  const d = new Date();
  return { from: isoDate(new Date(d.getFullYear(), d.getMonth() - 1, 1)), to: isoDate(new Date(d.getFullYear(), d.getMonth(), 0)) };
}

// ---------------------------------------------------------------- tayyor hisobotlar

export function ReportPack({ range }: { range: Range }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const get = async (key: string, r: Range, format: "pdf" | "xlsx") => {
    setBusy(key + format);
    try {
      await download("/api/accounting/pack", { from: r.from, to: r.to, format }, `buxgalteriya.${format}`);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };
  const rows: { key: string; label: string; hint: string; range: Range }[] = [
    { key: "month", label: "Shu oy", hint: `${formatDate(monthStart())} — bugun`, range: { from: monthStart(), to: isoDate() } },
    { key: "prev", label: "Oʻtgan oy", hint: periodLabel(prevMonthRange().from.slice(0, 7)), range: prevMonthRange() },
    { key: "custom", label: "Tanlangan davr", hint: `${formatDate(range.from)} — ${formatDate(range.to)}`, range },
  ];
  return (
    <Card title="Tayyor hisobotlar">
      <p className="-mt-2 mb-3 text-[13px] text-muted">Balans, moliyaviy natijalar, aylanma-saldo, kamomadlar va asosiy vositalar — bitta faylda. Telegram botda ham bor.</p>
      <ul className="divide-y divide-line/60">
        {rows.map((r) => (
          <li key={r.key} className="flex flex-wrap items-center justify-between gap-3 py-3 first:pt-1 last:pb-0">
            <span className="min-w-0">
              <span className="block text-[14px] font-medium">{r.label}</span>
              <span className="block text-[12.5px] text-muted">{r.hint}</span>
            </span>
            <span className="flex gap-1.5">
              <Button variant="ghost" className="h-9 px-3" busy={busy === r.key + "pdf"} onClick={() => get(r.key, r.range, "pdf")}>
                {busy !== r.key + "pdf" && <FileText />} PDF
              </Button>
              <Button variant="ghost" className="h-9 px-3" busy={busy === r.key + "xlsx"} onClick={() => get(r.key, r.range, "xlsx")}>
                {busy !== r.key + "xlsx" && <FileSpreadsheet />} Excel
              </Button>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ---------------------------------------------------------------- bosh sahifa

export function BookkeepingOverview({ range, onTab, onAccount }: { range: Range; onTab: (t: string) => void; onAccount: (code: string) => void }) {
  const ov = useData(() => api.get<Overview>("/api/accounting/overview"), []);
  const groups = useData(() => api.get<{ groups: Group[] }>("/api/accounting/groups", range), [range.from, range.to]);
  const [groupKey, setGroupKey] = useState<string | null>(null);
  const o = ov.data;
  const list = groups.data?.groups ?? [];
  const g = list.find((x) => x.key === groupKey) ?? list[0];
  return (
    <div className="flex flex-col gap-5">
      <ErrorNote message={ov.error || groups.error} />
      {o ? (
        <section className="neu animate-rise grid grid-cols-2 gap-px overflow-hidden rounded-[24px] bg-line/50 lg:grid-cols-4">
          <Metric
            label="Oy yopilishi"
            value={o.previousClosed ? "Yopilgan" : "Kutilmoqda"}
            hint={o.previousClosed ? `${periodLabel(o.previousPeriod)} · ${o.lastClose?.auto ? "avtomatik" : "qoʻlda"}` : `${periodLabel(o.previousPeriod)} · ${o.settings.autoClose ? "avtomatik yopiladi" : "qoʻlda yoping"}`}
            dot={o.previousClosed ? "ok" : "warn"}
            onClick={() => onTab("close")}
          />
          <Metric label="Kamomad" value={formatPrice(o.shortages.amount)} hint={o.shortages.count ? `${o.shortages.count} ta hal qilinmagan` : "yoʻq"} dot={o.shortages.count ? "bad" : undefined} onClick={() => onTab("shortages")} />
          <Metric label="Shubhali qarzlar" value={formatPrice(o.doubtful.amount)} hint={`${o.doubtful.count} ta mijoz · ${o.settings.doubtfulDays}+ kun`} dot={o.doubtful.count ? "warn" : undefined} onClick={() => onTab("debts")} />
          <Metric label="Asosiy vositalar" value={formatPrice(o.assets.residual)} hint={`${o.assets.count} ta · qoldiq qiymat`} onClick={() => onTab("assets")} />
          <Metric label="Xodimlarga avans" value={formatPrice(o.advances)} hint="4210 · oylikdan ushlanadi" />
          <Metric label="Xodimlar qarzi" value={formatPrice(o.employeeDebts)} hint="4710 · qarz va kamomad" />
          <Metric label="Yetkazib beruvchiga boʻnak" value={formatPrice(o.supplierPrepaid)} hint="4310 · keyingi kirimda yopiladi" />
          <Metric label="Tovar hisobi" value={o.goodsAccount} hint={o.goodsAccount === "2920" ? "Chakana savdodagi tovarlar" : "Ombordagi tovarlar"} />
        </section>
      ) : (
        <Loading rows={2} />
      )}

      <Card
        title="Asosiy hisoblar"
        actions={
          list.length > 1 && g ? (
            <Segmented label="Hisob guruhi" value={g.key} onChange={setGroupKey} options={list.map((x) => ({ value: x.key, label: GROUP_SHORT[x.key] ?? x.title }))} />
          ) : undefined
        }
      >
        {groups.loading && !groups.data ? (
          <Loading />
        ) : !g ? (
          <Empty>Maʼlumot yoʻq</Empty>
        ) : (
          <div key={g.key} className="animate-fade">
            <Table>
              <thead>
                <tr>
                  <Th>Hisob</Th>
                  <Th right>Boshida</Th>
                  <Th right>Debet</Th>
                  <Th right>Kredit</Th>
                  <Th right>Qoldiq</Th>
                </tr>
              </thead>
              <tbody>
                {g.accounts.map((a) => (
                  <tr key={a.code} onClick={() => onAccount(a.code)} className="cursor-pointer">
                    <Td className="min-w-56">
                      <span className="text-price mr-2 text-muted">{a.code}</span>
                      <button type="button" className="row-action">{a.name}</button>
                    </Td>
                    <Td right className="text-muted">
                      {a.opening ? formatNumber(a.type === "L" || a.type === "C" ? -a.opening : a.opening) : "—"}
                    </Td>
                    <Td right>{a.debit ? formatNumber(a.debit) : ""}</Td>
                    <Td right>{a.credit ? formatNumber(a.credit) : ""}</Td>
                    <Td right className={cn("font-medium", sideAmount(a) < 0 && "text-sale")}>
                      {formatNumber(sideAmount(a))}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <p className="mt-3 text-[12px] text-muted">Hisob ustiga bosing — kartochkasi (barcha provodkalar) ochiladi.</p>
          </div>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 lg:items-start">
        <ReportPack range={range} />
        <QuickOps onDone={ov.reload} />
      </div>
    </div>
  );
}

const GROUP_SHORT: Record<string, string> = { goods: "Tovar", staff: "Xodimlar", partners: "Hamkorlar", taxes: "Soliqlar", losses: "Xarajatlar" };

/** Ko'rsatkich katakchasi: sokin fon, rang faqat kichik nuqtada (holat). */
function Metric({ label, value, hint, dot, onClick }: { label: string; value: string; hint?: string; dot?: "ok" | "bad" | "warn"; onClick?: () => void }) {
  const body = (
    <>
      <span className="flex items-center gap-1.5 text-[12.5px] text-muted">
        {dot && <span className={cn("size-1.5 rounded-full", dot === "ok" ? "bg-ok" : dot === "bad" ? "bg-sale" : "bg-warn")} aria-hidden />}
        {label}
      </span>
      <span className="text-price mt-1 block truncate text-[18px] font-medium">{value}</span>
      {hint && <span className="mt-0.5 block truncate text-[12px] text-muted">{hint}</span>}
      {onClick && <ChevronRight className="absolute top-1/2 right-3 size-4 -translate-y-1/2 text-muted/60 transition-transform group-hover:translate-x-0.5" aria-hidden />}
    </>
  );
  const cls = "relative min-w-0 bg-raised px-4 py-3.5 pr-8 text-left";
  return onClick ? (
    <button type="button" onClick={onClick} className={cn(cls, "group cursor-pointer transition-colors hover:bg-sunken")}>
      {body}
    </button>
  ) : (
    <div className={cls}>{body}</div>
  );
}

// ---------------------------------------------------------------- tezkor operatsiyalar (pul bilan)

const OPS = [
  { kind: "advance", label: "Xodimga avans", hint: "Dt 4210 — Kt kassa. Oylik hisoblanganda oʻzi ushlanadi", employee: true },
  { kind: "employee_loan", label: "Xodimga qarz", hint: "Dt 4710 — Kt kassa", employee: true },
  { kind: "employee_repay", label: "Xodim qarzini qaytardi", hint: "Dt kassa — Kt 4710", employee: true },
  { kind: "material", label: "Material / inventar xaridi", hint: "Dt 1010 / 1080 — Kt kassa", material: true },
  { kind: "debtor_out", label: "Turli debitorga pul berish", hint: "Dt 4810 — Kt kassa (garov, boshqa)" },
  { kind: "debtor_in", label: "Debitordan pul qaytdi", hint: "Dt kassa — Kt 4810" },
  { kind: "claim_in", label: "Kamomad puli undirildi", hint: "Dt kassa — Kt 4860" },
] as const;

function QuickOps({ onDone }: { onDone: () => void }) {
  const toast = useToast();
  const [op, setOp] = useState<(typeof OPS)[number] | null>(null);
  const [amount, setAmount] = useState(0);
  const [method, setMethod] = useState<"cash" | "card" | "transfer" | "bank">("cash");
  const [employeeId, setEmployeeId] = useState<number | null>(null);
  const [account, setAccount] = useState<"1010" | "1080">("1010");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const employees = useData(() => (op && "employee" in op ? api.get<Employee[]>("/api/payroll/employees") : Promise.resolve([] as Employee[])), [op?.kind]);
  const open = (o: (typeof OPS)[number]) => {
    setOp(o);
    setAmount(0);
    setNote("");
    setError(null);
    setEmployeeId(null);
  };
  const save = async () => {
    if (!op) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/cash/operations", { kind: op.kind, amount, method, employeeId: "employee" in op ? employeeId : null, account: "material" in op ? account : null, note });
      toast("Yozildi — provodka avtomatik tuzildi");
      setOp(null);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card title="Tezkor operatsiyalar">
      <ul className="-mx-2 divide-y divide-line/60">
        {OPS.map((o) => (
          <li key={o.kind}>
            <button type="button" onClick={() => open(o)} className="group flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl px-2 py-2.5 text-left transition-colors hover:bg-sunken">
              <span className="min-w-0">
                <span className="block text-[14px]">{o.label}</span>
                <span className="block truncate text-[12px] text-muted">{o.hint}</span>
              </span>
              <Plus className="size-4 shrink-0 text-muted transition-transform group-hover:rotate-90" />
            </button>
          </li>
        ))}
      </ul>
      <Modal
        open={!!op}
        onClose={() => setOp(null)}
        busy={busy}
        title={op?.label ?? ""}
        footer={
          <>
            <Button variant="soft" onClick={() => setOp(null)}>
              Bekor
            </Button>
            <Button busy={busy} disabled={amount <= 0 || (!!op && "employee" in op && !employeeId)} onClick={save}>
              Saqlash
            </Button>
          </>
        }
      >
        <p className="mb-4 text-[13px] text-muted">{op?.hint}</p>
        <div className="flex flex-col gap-3">
          {op && "employee" in op && (
            <Field label="Xodim">
              <Select value={employeeId ?? ""} onChange={(e) => setEmployeeId(Number(e.target.value) || null)}>
                <option value="">Tanlang</option>
                {employees.data?.map((e) => (
                  <option key={e.id} value={e.id}>
                    {e.fullName}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          {op && "material" in op && (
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
          <Field label="Summa">
            <MoneyInput value={amount} onValue={setAmount} autoFocus />
          </Field>
          <Segmented
            label="Toʻlov usuli"
            value={method}
            onChange={setMethod}
            options={[
              { value: "cash", label: "Naqd" },
              { value: "card", label: "Karta" },
              { value: "transfer", label: "Oʻtkazma" },
              { value: "bank", label: "Bank" },
            ]}
          />
          <Field label="Izoh">
            <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} />
          </Field>
          <ErrorNote message={error} />
        </div>
      </Modal>
    </Card>
  );
}

// ---------------------------------------------------------------- kamomadlar

export function Shortages() {
  const [status, setStatus] = useState<"open" | "closed" | "all">("open");
  const { data, error, loading, reload } = useData(() => api.get<{ items: Shortage[]; openTotal: number }>("/api/accounting/shortages", { status }), [status]);
  const [pick, setPick] = useState<Shortage | null>(null);
  return (
    <Card
      title="Kamomad va yoʻqotishlar (5910)"
      actions={
        <Segmented
          label="Holat"
          value={status}
          onChange={setStatus}
          options={[
            { value: "open", label: "Hal qilinmagan" },
            { value: "closed", label: "Hal qilingan" },
            { value: "all", label: "Hammasi" },
          ]}
        />
      }
    >
      <p className="-mt-2 mb-4 text-[13px] text-muted">Inventarizatsiya kamomadi, kassa kamomadi, singan va yoʻqolgan tovar shu yerga tushadi. Aybdor aniqlansa — xodimga (4710) yoki boshqa shaxsga (4860) undiriladi, aks holda xarajatga (9430) oʻtkaziladi.</p>
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : !data?.items.length ? (
        <Empty>{status === "open" ? "Hal qilinmagan kamomad yoʻq — hammasi joyida" : "Yozuv yoʻq"}</Empty>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Sana</Th>
              <Th>Manba</Th>
              <Th right>Summa</Th>
              <Th right>Qoldi</Th>
              <Th>Qaror</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {data.items.map((s) => (
              <tr key={s.id}>
                <Td className="whitespace-nowrap text-muted">{formatDateTime(s.createdAt)}</Td>
                <Td className="max-w-80">
                  <span className="block font-medium">{s.sourceLabel}</span>
                  <span className="block truncate text-[12px] text-muted">{s.description}</span>
                </Td>
                <Td right>{formatNumber(s.amount)}</Td>
                <Td right className={cn(s.left > 0 && "font-medium text-sale")}>
                  {formatNumber(s.left)}
                </Td>
                <Td className="text-[12px] text-muted">
                  {s.resolutions.map((r, i) => (
                    <span key={i} className="block">
                      {formatNumber(r.amount)} → {r.kind === "employee" ? `xodim ${r.party}` : r.kind === "third" ? r.party : "xarajat"}
                    </span>
                  ))}
                </Td>
                <Td right>
                  {s.status === "open" ? (
                    <Button variant="soft" className="h-9 px-4" onClick={() => setPick(s)}>
                      Hal qilish
                    </Button>
                  ) : (
                    <Badge tone="ok">Yopilgan</Badge>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {pick && <ResolveModal s={pick} onClose={() => setPick(null)} onDone={() => (setPick(null), reload())} />}
    </Card>
  );
}

function ResolveModal({ s, onClose, onDone }: { s: Shortage; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState<"employee" | "third" | "expense">("employee");
  const [amount, setAmount] = useState(s.left);
  const [employeeId, setEmployeeId] = useState<number | null>(null);
  const [party, setParty] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const employees = useData(() => api.get<Employee[]>("/api/payroll/employees"), []);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post(`/api/accounting/shortages/${s.id}/resolve`, { kind, amount, employeeId, party, note });
      toast("Kamomad boʻyicha qaror yozildi");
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
      title={`Kamomad №${s.id}: ${formatPrice(s.left)}`}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} onClick={save} disabled={amount <= 0 || amount > s.left || (kind === "employee" && !employeeId) || (kind === "third" && party.trim().length < 2)}>
            Tasdiqlash
          </Button>
        </>
      }
    >
      <p className="mb-4 text-[13px] text-muted">{s.description}</p>
      <div className="flex flex-col gap-3">
        <Segmented
          label="Qaror"
          value={kind}
          onChange={setKind}
          options={[
            { value: "employee", label: "Xodimdan undirish" },
            { value: "third", label: "Boshqa shaxsdan" },
            { value: "expense", label: "Xarajatga" },
          ]}
        />
        {kind === "employee" && (
          <Field label="Aybdor xodim" hint="Summa xodim qarziga (4710) yoziladi — kassaga qaytarganda «Xodim qarzini qaytardi»">
            <Select value={employeeId ?? ""} onChange={(e) => setEmployeeId(Number(e.target.value) || null)}>
              <option value="">Tanlang</option>
              {employees.data?.map((e) => (
                <option key={e.id} value={e.id}>
                  {e.fullName}
                </option>
              ))}
            </Select>
          </Field>
        )}
        {kind === "third" && (
          <Field label="Kimdan undiriladi" hint="Yetkazib beruvchi, transport tashkiloti yoki boshqa shaxs (4860)">
            <Input value={party} onChange={(e) => setParty(e.target.value)} maxLength={160} />
          </Field>
        )}
        {kind === "expense" && <p className="neu-inset rounded-2xl px-4 py-3 text-[13px] text-muted">Aybdor topilmadi — summa «Boshqa operatsion xarajatlar» (9430) ga oʻtadi va foydani kamaytiradi.</p>}
        <Field label="Summa">
          <MoneyInput value={amount} onValue={setAmount} />
        </Field>
        <Field label="Izoh (dalolatnoma raqami va h.k.)">
          <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}

// ---------------------------------------------------------------- asosiy vositalar

export function Assets() {
  const { me } = useSession();
  const { data, error, loading, reload } = useData(() => api.get<{ items: Asset[]; accounts: { code: string; name: string }[]; totals: { cost: number; accumulated: number; residual: number; monthly: number } }>("/api/accounting/assets"), []);
  const [adding, setAdding] = useState(false);
  const [dispose, setDispose] = useState<Asset | null>(null);
  return (
    <div className="flex flex-col gap-6">
      {data && (
        <div className="stagger grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Boshlangʻich qiymat (01xx)" value={formatPrice(data.totals.cost)} />
          <Stat label="Toʻplangan eskirish (0200)" value={formatPrice(data.totals.accumulated)} />
          <Stat label="Qoldiq qiymat" value={formatPrice(data.totals.residual)} tone="ok" />
          <Stat label="Oylik eskirish" value={formatPrice(data.totals.monthly)} hint="Har oy avtomatik yoziladi" />
        </div>
      )}
      <Card
        title="Asosiy vositalar"
        actions={
          <Button onClick={() => setAdding(true)}>
            <Plus /> Vosita qoʻshish
          </Button>
        }
      >
        <ErrorNote message={error} />
        {loading && !data ? (
          <Loading />
        ) : !data?.items.length ? (
          <Empty>Hali asosiy vosita yoʻq. Kompyuter, muzlatkich, kassa apparati, mebelni qoʻshing — eskirish har oy oʻzi hisoblanadi.</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Nomi</Th>
                <Th>Hisob</Th>
                <Th right>Qiymati</Th>
                <Th right>Eskirgan</Th>
                <Th right>Qoldiq</Th>
                <Th right>Oyiga</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {data.items.map((a) => (
                <tr key={a.id} className={cn(a.status !== "active" && "opacity-55")}>
                  <Td>
                    <span className="block font-medium">{a.name}</span>
                    <span className="block text-[12px] text-muted">
                      {a.inventoryNo && `№${a.inventoryNo} · `}
                      {formatDate(a.acquiredAt)} · {a.lifeMonths} oy
                    </span>
                  </Td>
                  <Td className="text-[13px]">
                    <span className="text-price">{a.account}</span> <span className="text-muted">{a.accountName.replace("Asosiy vositalar: ", "")}</span>
                  </Td>
                  <Td right>{formatNumber(a.cost)}</Td>
                  <Td right>{formatNumber(a.accumulated)}</Td>
                  <Td right className="font-medium">
                    {formatNumber(a.residual)}
                  </Td>
                  <Td right className="text-muted">
                    {formatNumber(a.monthly)}
                  </Td>
                  <Td right>
                    {a.status === "active" ? (
                      <Button variant="ghost" className="h-9 px-3" onClick={() => setDispose(a)}>
                        Chiqarish
                      </Button>
                    ) : (
                      <Badge>Chiqarilgan</Badge>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {adding && data && <AssetForm accounts={data.accounts} canPay={me?.role === "owner" || me?.role === "accountant"} onClose={() => setAdding(false)} onDone={() => (setAdding(false), reload())} />}
      {dispose && <DisposeModal a={dispose} onClose={() => setDispose(null)} onDone={() => (setDispose(null), reload())} />}
    </div>
  );
}

function AssetForm({ accounts, canPay, onClose, onDone }: { accounts: { code: string; name: string }[]; canPay: boolean; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ name: "", inventoryNo: "", account: "0150", expenseAccount: "9420", cost: 0, salvage: 0, lifeMonths: 60, acquiredAt: isoDate(), source: canPay ? "cash" : "opening", accumulated: 0, note: "" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF((s) => ({ ...s, [k]: v }));
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/accounting/assets", { ...f, accumulated: f.source === "opening" ? f.accumulated : 0 });
      toast("Asosiy vosita qabul qilindi");
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  const monthly = f.lifeMonths ? Math.round(Math.max(0, f.cost - f.salvage) / f.lifeMonths) : 0;
  return (
    <Modal
      open
      wide
      onClose={onClose}
      busy={busy}
      title="Asosiy vosita qabul qilish"
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} onClick={save} disabled={f.name.trim().length < 2 || f.cost <= 0}>
            Saqlash
          </Button>
        </>
      }
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Nomi" className="sm:col-span-2">
          <Input value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="Masalan: Dori muzlatkichi Pozis" autoFocus />
        </Field>
        <Field label="Guruh (hisob)">
          <Select value={f.account} onChange={(e) => set("account", e.target.value)}>
            {accounts.map((a) => (
              <option key={a.code} value={a.code}>
                {a.code} — {a.name.replace("Asosiy vositalar: ", "")}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Inventar raqami">
          <Input value={f.inventoryNo} onChange={(e) => set("inventoryNo", e.target.value)} />
        </Field>
        <Field label="Boshlangʻich qiymat">
          <MoneyInput value={f.cost} onValue={(v) => set("cost", v)} />
        </Field>
        <Field label="Foydali xizmat muddati (oy)" hint={`Oyiga eskirish: ${formatPrice(monthly)}`}>
          <Input type="number" min={1} max={600} value={f.lifeMonths} onChange={(e) => set("lifeMonths", Math.max(1, Number(e.target.value) || 1))} />
        </Field>
        <Field label="Qabul qilingan sana" hint="Eskirish keyingi oydan boshlanadi">
          <DateInput required value={f.acquiredAt} onChange={(v) => v && set("acquiredAt", v)} />
        </Field>
        <Field label="Eskirish xarajati">
          <Select value={f.expenseAccount} onChange={(e) => set("expenseAccount", e.target.value)}>
            <option value="9420">9420 Maʼmuriy xarajatlar</option>
            <option value="9410">9410 Sotish xarajatlari</option>
            <option value="9430">9430 Boshqa xarajatlar</option>
          </Select>
        </Field>
        <Field label="Qanday olindi" className="sm:col-span-2">
          <Segmented
            label="Manba"
            value={f.source}
            onChange={(v) => set("source", v)}
            options={[
              ...(canPay
                ? [
                    { value: "cash", label: "Naqd" },
                    { value: "card", label: "Karta" },
                    { value: "bank", label: "Bank" },
                  ]
                : []),
              { value: "opening", label: "Avvaldan bor (boshlangʻich)" },
            ]}
          />
        </Field>
        {f.source === "opening" && (
          <Field label="Shu kungacha eskirgan qismi" hint="Avvalgi yillarda hisoblangan eskirish (boʻlmasa 0)">
            <MoneyInput value={f.accumulated} onValue={(v) => set("accumulated", v)} />
          </Field>
        )}
        <Field label="Izoh" className="sm:col-span-2">
          <Input value={f.note} onChange={(e) => set("note", e.target.value)} />
        </Field>
      </div>
      <div className="mt-3">
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}

function DisposeModal({ a, onClose, onDone }: { a: Asset; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [price, setPrice] = useState(0);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    try {
      await api.post(`/api/accounting/assets/${a.id}/dispose`, { price, note });
      toast("Hisobdan chiqarildi");
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Confirm open title={`${a.name} — hisobdan chiqarish`} onCancel={onClose} onConfirm={save} busy={busy} danger confirmLabel="Chiqarish" text={`Qoldiq qiymat ${formatPrice(a.residual)} xarajatga (9430) oʻtadi. Sotilgan boʻlsa, sotuv summasini kiriting — u boshqa daromadga (9390) yoziladi.`}>
      <div className="mt-4 flex flex-col gap-3">
        <Field label="Sotuv summasi (sotilmagan boʻlsa 0)">
          <MoneyInput value={price} onValue={setPrice} />
        </Field>
        <Field label="Sabab / dalolatnoma">
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Confirm>
  );
}

// ---------------------------------------------------------------- qarzdorlik va materiallar

type AgingData = { buckets: string[]; totals: number[]; total: number; items: { id: number; name: string; phone: string; debt: number; buckets: number[]; oldest: number }[] };

const AGING_TONES = ["var(--series-3)", "var(--series-4)", "var(--series-2)", "var(--series-8)"];

/** Qarzdorlik: umumiy holat, qarz yoshi (FIFO), shubhali qarzlar va materiallar — bitta ustunda, tartib bilan. */
export function Debts() {
  const { me } = useSession();
  const toast = useToast();
  const aging = useData(() => api.get<AgingData>("/api/accounting/aging"), []);
  const doubtful = useData(() => api.get<{ days: number; total: number; reserve: number; items: { id: number; name: string; phone: string; debt: number; overdue: number; debtSince: string | null; days: number | null }[] }>("/api/accounting/doubtful"), []);
  const mats = useData(() => api.get<{ items: { code: string; name: string; balance: number }[] }>("/api/accounting/materials"), []);
  const [writeOff, setWriteOff] = useState<{ id: number; name: string; debt: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [use, setUse] = useState<{ code: string; name: string; balance: number } | null>(null);
  const a = aging.data;
  const d = doubtful.data;
  const matTotal = (mats.data?.items ?? []).reduce((t, m) => t + m.balance, 0);
  return (
    <div className="flex flex-col gap-5">
      <ErrorNote message={aging.error || doubtful.error || mats.error} />
      <section className="neu animate-rise grid grid-cols-2 gap-px overflow-hidden rounded-[24px] bg-line/50 lg:grid-cols-4">
        <Metric label="Mijozlar qarzi" value={a ? formatPrice(a.total) : "…"} hint={a ? `${a.items.length} ta mijoz` : undefined} />
        <Metric label={`Shubhali (${d?.days ?? 90}+ kun)`} value={d ? formatPrice(d.total) : "…"} hint={d?.items.length ? `${d.items.length} ta mijoz` : "yoʻq"} dot={d?.total ? "warn" : undefined} />
        <Metric label="Rezerv (4910)" value={d ? formatPrice(d.reserve) : "…"} hint="oy yopilishida tenglashadi" />
        <Metric label="Materiallar qoldigʻi" value={mats.data ? formatPrice(matTotal) : "…"} hint="1010, 1080" />
      </section>

      <Card title="Qarz yoshi" actions={<ExportButton path="/api/accounting/aging" />}>
        {aging.loading && !a ? (
          <Loading />
        ) : !a?.items.length ? (
          <p className="text-[14px] text-muted">Mijozlarda qarz yoʻq.</p>
        ) : (
          <>
            {/* Taqsimot chizig'i: har yosh oralig'i ulushi */}
            <div className="flex h-2.5 overflow-hidden rounded-full bg-sunken" role="img" aria-label="Qarz yoshi taqsimoti">
              {a.totals.map((t, i) => (t > 0 ? <span key={i} style={{ width: `${(t / Math.max(1, a.total)) * 100}%`, background: AGING_TONES[i] }} /> : null))}
            </div>
            <ul className="mt-3 mb-5 grid grid-cols-2 gap-x-6 gap-y-2 sm:grid-cols-4">
              {a.buckets.map((b, i) => (
                <li key={b} className="min-w-0">
                  <span className="flex items-center gap-1.5 text-[12.5px] text-muted">
                    <span className="size-2 rounded-full" style={{ background: AGING_TONES[i] }} aria-hidden />
                    {b} kun
                  </span>
                  <span className="text-price block truncate text-[15px] font-medium">{formatPrice(a.totals[i])}</span>
                </li>
              ))}
            </ul>
            <Table>
              <thead>
                <tr>
                  <Th>Mijoz</Th>
                  <Th right>Qarz</Th>
                  {a.buckets.map((b) => (
                    <Th key={b} right>
                      {b}
                    </Th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {a.items.map((c) => (
                  <tr key={c.id}>
                    <Td>
                      <span className="block">{c.name}</span>
                      <span className="block text-[12px] text-muted">eng eskisi {c.oldest} kun</span>
                    </Td>
                    <Td right className="font-medium">
                      {formatNumber(c.debt)}
                    </Td>
                    {c.buckets.map((v, i) => (
                      <Td key={i} right className={cn(!v && "text-muted/60")}>
                        {v ? formatNumber(v) : "—"}
                      </Td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </Table>
          </>
        )}
      </Card>

      <Card title="Shubhali qarzlar">
        <p className="-mt-2 mb-3 text-[13px] text-muted">
          {d?.days ?? 90} kundan ortiq toʻlanmagan nasiya. Rezerv (4910) oy yopilishida avtomatik tenglashtiriladi; umidsiz qarz rezervdan, yetmasa xarajatdan (9430) yopiladi.
        </p>
        {doubtful.loading && !d ? (
          <Loading />
        ) : !d?.items.length ? (
          <p className="flex items-center gap-2 text-[14px] text-muted">
            <CheckCircle2 className="size-4 text-ok" /> Muddati oʻtgan qarz yoʻq
          </p>
        ) : (
          <ul className="divide-y divide-line/60">
            {d.items.map((c) => (
              <li key={c.id} className="flex flex-wrap items-center gap-3 py-3">
                <span className="min-w-0 flex-1">
                  <span className="block truncate">{c.name}</span>
                  <span className="block text-[12px] text-muted">
                    {c.phone} · {formatDate(c.debtSince)} dan · {c.days} kun
                  </span>
                </span>
                <span className="text-right">
                  <span className="text-price block font-medium">{formatNumber(c.overdue)}</span>
                  {c.overdue !== c.debt && <span className="text-price block text-[12px] text-muted">jami {formatNumber(c.debt)}</span>}
                </span>
                {me?.role === "owner" && (
                  <Button variant="ghost" className="h-9 px-3" onClick={() => setWriteOff(c)}>
                    Umidsiz deb yopish
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title="Materiallar va inventar">
        <p className="-mt-2 mb-3 text-[13px] text-muted">Paket, kassa lentasi, xoʻjalik mollari, arzon jihozlar. Xarid — Ish stolidagi «Tezkor operatsiyalar»dan, ishlatilganda — «Sarflash».</p>
        {mats.loading && !mats.data ? (
          <Loading />
        ) : (
          <ul className="divide-y divide-line/60">
            {mats.data?.items.map((m) => (
              <li key={m.code} className="flex items-center gap-3 py-3">
                <span className="text-price w-12 shrink-0 text-[13px] text-muted">{m.code}</span>
                <span className="min-w-0 flex-1 truncate">{m.name}</span>
                <span className="text-price shrink-0 font-medium">{formatPrice(m.balance)}</span>
                <Button variant="ghost" className="h-9 px-3" disabled={m.balance <= 0} onClick={() => setUse(m)}>
                  Sarflash
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Confirm
        open={!!writeOff}
        title="Umidsiz qarzni hisobdan chiqarish"
        danger
        busy={busy}
        confirmLabel="Hisobdan chiqarish"
        text={writeOff && `${writeOff.name}: ${formatPrice(writeOff.debt)}. Avval rezervdan (4910), yetmasa xarajatdan (9430) yopiladi. Mijoz qarzi nolga tushadi.`}
        onCancel={() => setWriteOff(null)}
        onConfirm={async () => {
          if (!writeOff) return;
          setBusy(true);
          try {
            await api.post(`/api/accounting/doubtful/${writeOff.id}/write-off`, {});
            toast("Umidsiz qarz hisobdan chiqarildi");
            setWriteOff(null);
            doubtful.reload();
            aging.reload();
          } catch (e) {
            toast((e as Error).message, "bad");
          } finally {
            setBusy(false);
          }
        }}
      />
      {use && <UseMaterial m={use} onClose={() => setUse(null)} onDone={() => (setUse(null), mats.reload())} />}
    </div>
  );
}

function UseMaterial({ m, onClose, onDone }: { m: { code: string; name: string; balance: number }; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [amount, setAmount] = useState(m.balance);
  const [expenseAccount, setExpense] = useState("9420");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Confirm
      open
      title={`${m.name} — sarflash`}
      busy={busy}
      confirmLabel="Yozish"
      onCancel={onClose}
      onConfirm={async () => {
        setBusy(true);
        try {
          await api.post("/api/accounting/materials/use", { account: m.code, amount, expenseAccount, note });
          toast("Sarf yozildi");
          onDone();
        } catch (e) {
          setError((e as Error).message);
          setBusy(false);
        }
      }}
    >
      <div className="mt-2 flex flex-col gap-3">
        <Field label={`Summa (qoldiq ${formatPrice(m.balance)})`}>
          <MoneyInput value={amount} onValue={setAmount} />
        </Field>
        <Field label="Qaysi xarajatga">
          <Select value={expenseAccount} onChange={(e) => setExpense(e.target.value)}>
            <option value="9420">9420 Maʼmuriy xarajatlar</option>
            <option value="9410">9410 Sotish xarajatlari</option>
            <option value="9430">9430 Boshqa xarajatlar</option>
          </Select>
        </Field>
        <Field label="Izoh">
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Confirm>
  );
}

// ---------------------------------------------------------------- oy yopish

export function MonthClose() {
  const toast = useToast();
  const { me } = useSession();
  const ov = useData(() => api.get<Overview>("/api/accounting/overview"), []);
  const list = useData(() => api.get<{ period: string; closedAt: string; auto: boolean; summary: Record<string, number> }[]>("/api/accounting/closes"), []);
  const [period, setPeriod] = useState(() => prevMonthRange().from.slice(0, 7));
  const [busy, setBusy] = useState(false);
  const [cfgBusy, setCfgBusy] = useState(false);
  const [reopening, setReopening] = useState<string | null>(null);
  const o = ov.data;
  const reopen = async (p: string) => {
    try {
      await api.post("/api/accounting/reopen", { period: p });
      toast(`${periodLabel(p)} qayta ochildi — tuzatishdan keyin yana yoping`);
      list.reload();
      ov.reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setReopening(null);
    }
  };
  const close = async () => {
    setBusy(true);
    try {
      const r = await api.post<{ summary: Record<string, number> }>("/api/accounting/close", { period });
      toast(`${periodLabel(period)} yopildi: eskirish ${formatPrice(r.summary.depreciation)}`);
      list.reload();
      ov.reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  const saveCfg = async (patch: Partial<Overview["settings"]>) => {
    setCfgBusy(true);
    try {
      await api.patch("/api/settings/accounting", patch);
      toast("Saqlandi");
      ov.reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setCfgBusy(false);
    }
  };
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
      <Card title="Oyni yopish">
        <p className="-mt-2 mb-4 text-[13px] text-muted">Oy oxiri provodkalari: asosiy vositalar eskirishi (Dt 94xx — Kt 0200), shubhali qarzlar rezervi (4910), muddati oʻtgan kamomadlar. {o?.settings.autoClose ? "Har oy 1-kuni oʻtgan oy avtomatik yopiladi — qoʻlda yopish shart emas." : "Avtomatik yopish oʻchiq."} Yopilgan oyga yozuv kiritib boʻlmaydi (avtomatik yopilganiga — keyingi oyning 25-sanasigacha ish haqi va soliq yozish mumkin).</p>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Davr">
            <MonthInput value={period} max={prevMonthRange().from.slice(0, 7)} onChange={setPeriod} />
          </Field>
          <Button busy={busy} onClick={close} className="h-11">
            <CalendarCheck2 /> Yopish / qayta hisoblash
          </Button>
        </div>
        <div className="mt-5">
          {list.loading && !list.data ? (
            <Loading rows={3} />
          ) : !list.data?.length ? (
            <Empty>Hali yopilgan oy yoʻq</Empty>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Oy</Th>
                  <Th right>Eskirish</Th>
                  <Th right>Rezerv</Th>
                  <Th>Qachon</Th>
                  <Th />
                </tr>
              </thead>
              <tbody>
                {list.data.map((c) => (
                  <tr key={c.period}>
                    <Td className="font-medium capitalize">
                      <span className="inline-flex items-center gap-2">
                        <CheckCircle2 className="size-4 text-ok" /> {periodLabel(c.period)}
                      </span>
                    </Td>
                    <Td right>{formatNumber(c.summary.depreciation ?? 0)}</Td>
                    <Td right>{formatNumber(c.summary.reserve ?? 0)}</Td>
                    <Td className="text-[12px] text-muted">
                      {formatDateTime(c.closedAt)} {c.auto && <Badge className="ml-1">avto</Badge>}
                    </Td>
                    <Td right>
                      {c.period === list.data?.[0]?.period && (
                        <Button variant="ghost" className="h-9 px-3 text-[13px]" onClick={() => setReopening(c.period)}>
                          Qayta ochish
                        </Button>
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </div>
      </Card>
      <Confirm
        open={!!reopening}
        title={`${reopening ? periodLabel(reopening) : ""} qayta ochilsinmi?`}
        text="Ochilgan oyga tuzatish kiritish mumkin boʻladi. Hisobot allaqachon topshirilgan boʻlsa — tuzatilgan hisobot ham topshirilishi kerak. Amal jurnalga yoziladi."
        confirmLabel="Qayta ochish"
        onCancel={() => setReopening(null)}
        onConfirm={() => reopening && reopen(reopening)}
      />
      {o && me?.role === "owner" && (
        <Card title="Buxgalteriya sozlamalari">
          <div className="flex flex-col gap-4">
            <Field label="Tovar hisobi" hint="Oʻzgartirilsa, butun tovar qoldigʻi yangi hisobga avtomatik oʻtkaziladi">
              <Segmented
                label="Tovar hisobi"
                value={o.settings.stockAccount}
                onChange={(v) => saveCfg({ stockAccount: v })}
                options={[
                  { value: "2920", label: "2920 Chakana savdo (apteka)" },
                  { value: "2810", label: "2810 Ombor (ulgurji)" },
                ]}
              />
            </Field>
            <SettingNumber label="Shubhali qarz — necha kundan keyin" value={o.settings.doubtfulDays} busy={cfgBusy} onSave={(v) => saveCfg({ doubtfulDays: v })} />
            <SettingNumber label="Kamomad hal qilinmasa — necha kundan keyin xarajatga (0 — oʻtkazilmaydi)" value={o.settings.shortageExpenseDays} busy={cfgBusy} onSave={(v) => saveCfg({ shortageExpenseDays: v })} />
            <label className="flex items-center gap-3 text-[14px]">
              <input type="checkbox" className="size-4 accent-[var(--brass)]" checked={o.settings.autoClose} onChange={(e) => saveCfg({ autoClose: e.target.checked })} />
              Oy tugagach avtomatik yopilsin
            </label>
          </div>
        </Card>
      )}
    </div>
  );
}

function SettingNumber({ label, value, busy, onSave }: { label: string; value: number; busy: boolean; onSave: (v: number) => void }) {
  const [v, setV] = useState(String(value));
  return (
    <Field label={label}>
      <div className="flex gap-2">
        <Input type="number" min={0} max={3650} value={v} onChange={(e) => setV(e.target.value)} className="h-11 w-32" />
        <Button variant="soft" className="h-11" busy={busy} disabled={Number(v) === value} onClick={() => onSave(Math.max(0, Math.min(3650, Number(v) || 0)))}>
          Saqlash
        </Button>
      </div>
    </Field>
  );
}
