"use client";

import { useState } from "react";
import { AlertTriangle, BookOpen, Building, CalendarClock, CheckCircle2, FileSpreadsheet, FileText, LayoutDashboard, Lock, PackageX, Scale, ShieldCheck, TrendingUp, Users } from "lucide-react";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDate, formatDateTime, formatNumber, formatPrice, isoDate, monthStart } from "@/lib/utils";
import { IntegrityCard } from "@/components/integrity";
import { StatutoryCalendar } from "@/components/statutory";
import { OfficialForms } from "@/components/official-forms";
import { Assets, BookkeepingOverview, Debts, MonthClose, Shortages } from "@/components/bookkeeping";
import { Card, DateInput, DateRange, Empty, ErrorNote, ExportButton, Field, Loading, Modal, PageHeader, Pager, type Range, Stat, Table, Td, Th } from "@/components/ui";
import { type NavGroup, SectionNav, SectionTitle } from "@/components/section-nav";

type Tab = "overview" | "shortages" | "assets" | "debts" | "close" | "calendar" | "check" | "forms" | "pnl" | "balance" | "trial" | "journal";

const WITH_RANGE: Tab[] = ["overview", "pnl", "trial", "journal"];

const NAV: NavGroup<Tab>[] = [
  {
    group: "Kundalik ish",
    items: [
      { value: "overview", label: "Ish stoli", hint: "Holat, vazifalar, asosiy hisoblar", icon: LayoutDashboard, color: "#0a84ff" },
      { value: "debts", label: "Qarzdorlik va materiallar", hint: "Debitorlar yoshi, kreditorlar", icon: Users, color: "#ff9f0a" },
      { value: "shortages", label: "Kamomadlar", hint: "Javobgar shaxslar, undirish", icon: PackageX, color: "#ff453a" },
      { value: "assets", label: "Asosiy vositalar", hint: "Jihozlar va amortizatsiya", icon: Building, color: "#8e8e93" },
    ],
  },
  {
    group: "Oy oxiri",
    items: [
      { value: "close", label: "Oy yopish", hint: "Amortizatsiya, soliqlar, natija", icon: Lock, color: "#5e5ce6" },
      { value: "check", label: "Tekshiruv", hint: "Balans va qoldiqlar mosligi", icon: ShieldCheck, color: "#30a14e" },
      { value: "calendar", label: "Hisobot kalendari", hint: "Topshirish muddatlari", icon: CalendarClock, color: "#ff375f" },
    ],
  },
  {
    group: "Hisobotlar",
    items: [
      { value: "forms", label: "Rasmiy shakllar", hint: "1, 2, 4, 5-shakllar (140-son)", icon: FileText, color: "#0a84ff" },
      { value: "pnl", label: "Moliyaviy natijalar", hint: "Daromad, xarajat, foyda", icon: TrendingUp, color: "#30a14e" },
      { value: "balance", label: "Balans (hisoblar)", hint: "Aktiv va passiv sanaga", icon: Scale, color: "#bf5af2" },
      { value: "trial", label: "Aylanma-saldo", hint: "Hisoblar boʻyicha oborot", icon: FileSpreadsheet, color: "#64d2ff" },
      { value: "journal", label: "Jurnal", hint: "Barcha provodkalar", icon: BookOpen, color: "#ac8e68" },
    ],
  },
];

export default function AccountingPage() {
  const [tab, setTab] = useState<Tab>("overview");
  const [range, setRange] = useState<Range>({ from: monthStart(), to: isoDate() });
  const [card, setCard] = useState<string | null>(null);
  const item = NAV.flatMap((g) => g.items).find((i) => i.value === tab);
  return (
    <>
      <PageHeader
        title="Buxgalteriya"
        description="Har bir operatsiya ikki tomonlama provodka bilan avtomatik yoziladi (BHMS 21). Oy oxiri ishlari va hisobotlar buxgaltersiz tayyor"
      />
      <div className="lg:grid lg:grid-cols-[264px_minmax(0,1fr)] lg:items-start lg:gap-6">
        <SectionNav label="Buxgalteriya boʻlimlari" groups={NAV} value={tab} onChange={setTab} />
        <div className="min-w-0">
          <SectionTitle item={item}>{WITH_RANGE.includes(tab) && <DateRange value={range} onChange={setRange} />}</SectionTitle>
          <div key={tab} className="animate-fade">
            {tab === "overview" && <BookkeepingOverview range={range} onTab={(t) => setTab(t as Tab)} onAccount={setCard} />}
            {tab === "shortages" && <Shortages />}
            {tab === "assets" && <Assets />}
            {tab === "debts" && <Debts />}
            {tab === "close" && <MonthClose />}
            {tab === "calendar" && <StatutoryCalendar />}
            {tab === "check" && <IntegrityCard />}
            {tab === "forms" && <OfficialForms />}
            {tab === "pnl" && <Pnl range={range} />}
            {tab === "balance" && <Balance onAccount={setCard} />}
            {tab === "trial" && <Trial range={range} onAccount={setCard} />}
            {tab === "journal" && <Journal range={range} onAccount={setCard} />}
          </div>
        </div>
      </div>
      {card && <AccountCard code={card} range={range} onClose={() => setCard(null)} />}
    </>
  );
}

type PnlRow = { code: string; name: string; key: string; amount: number };

function Pnl({ range }: { range: Range }) {
  const { data, error, loading } = useData(() => api.get<{ rows: PnlRow[]; netRevenue: number; grossProfit: number; grossMargin: number; netProfit: number; tax: number }>("/api/accounting/pnl", range), [range.from, range.to]);
  if (error) return <ErrorNote message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;
  const strong = new Set(["010", "030", "100", "270"]);
  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Sof tushum" value={formatPrice(data.netRevenue)} />
        <Stat label="Yalpi foyda" value={formatPrice(data.grossProfit)} hint={`${data.grossMargin}% marja`} />
        <Stat label="Soliq xarajati (foyda + aylanma)" value={formatPrice(data.tax)} />
        <Stat label="Sof foyda" value={formatPrice(data.netProfit)} tone={data.netProfit < 0 ? "bad" : "ok"} />
      </div>
      <Card title="Moliyaviy natijalar toʻgʻrisida hisobot" actions={<ExportButton path="/api/accounting/pnl" params={range} />}>
        <Table>
          <thead>
            <tr>
              <Th>Satr</Th>
              <Th>Koʻrsatkich</Th>
              <Th right>Summa</Th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.key} className={cn(strong.has(r.code) && "font-medium")}>
                <Td className="text-price text-muted">{r.code}</Td>
                <Td className="whitespace-pre">{r.name}</Td>
                <Td right className={cn(r.amount < 0 && "text-sale")}>
                  {formatNumber(r.amount)}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
        <p className="mt-4 text-[12px] text-muted">Soliq xarajati faqat «Soliqlar» boʻlimida hisoblab yozilgandan keyin koʻrinadi. Joriy (yopilmagan) davr foydasi balansda alohida satrda koʻrsatiladi.</p>
      </Card>
    </>
  );
}

type BalRow = { code: string; name: string; amount: number };

function Balance({ onAccount }: { onAccount: (c: string) => void }) {
  const [on, setOn] = useState(isoDate());
  const { data, error, loading } = useData(
    () => api.get<{ assets: BalRow[]; liabilities: BalRow[]; equity: BalRow[]; totalAssets: number; totalLiabilities: number; totalEquity: number; balanced: boolean }>("/api/accounting/balance-sheet", { on }),
    [on],
  );
  return (
    <Card
      title="Buxgalteriya balansi"
      actions={
        <>
          <DateInput required value={on} onChange={(v) => v && setOn(v)} className="w-44" inputClassName="h-10" aria-label="Sana" />
          <ExportButton path="/api/accounting/balance-sheet" params={{ on }} />
        </>
      }
    >
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : data ? (
        <>
          <p className={cn("mb-2 flex items-center gap-2 text-[13px]", data.balanced ? "text-ok" : "text-sale")}>
            {data.balanced ? <CheckCircle2 className="size-4" /> : <AlertTriangle className="size-4" />}
            {data.balanced ? "Aktiv = Passiv, balans toʻgʻri" : `Farq: ${formatPrice(data.totalAssets - data.totalLiabilities - data.totalEquity)}`}
          </p>
          <Table>
            <thead>
              <tr>
                <Th>Hisob</Th>
                <Th>Modda</Th>
                <Th right>Summa</Th>
              </tr>
            </thead>
            <tbody>
              <BalanceSection onAccount={onAccount} title="Aktivlar" rows={data.assets} total={data.totalAssets} />
              <BalanceSection onAccount={onAccount} title="Majburiyatlar" rows={data.liabilities} total={data.totalLiabilities} />
              <BalanceSection onAccount={onAccount} title="Xususiy kapital" rows={data.equity} total={data.totalEquity} />
              <tr className="font-semibold">
                <Td />
                <Td>Passivlar jami</Td>
                <Td right>{formatNumber(data.totalLiabilities + data.totalEquity)}</Td>
              </tr>
            </tbody>
          </Table>
        </>
      ) : null}
    </Card>
  );
}

function BalanceSection({ title, rows, total, onAccount }: { title: string; rows: BalRow[]; total: number; onAccount: (c: string) => void }) {
  return (
    <>
      <tr>
        <Td colSpan={3} className="pt-5 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">
          {title}
        </Td>
      </tr>
      {rows.map((r) => (
        <tr key={r.code + r.name} onClick={() => r.code && onAccount(r.code)} className={cn(r.code && "cursor-pointer hover:bg-sunken/60")}>
          <Td className="text-price text-muted">{r.code}</Td>
          <Td>{r.name}</Td>
          <Td right className={cn(r.amount < 0 && "text-sale")}>
            {formatNumber(r.amount)}
          </Td>
        </tr>
      ))}
      <tr className="font-medium">
        <Td />
        <Td>Jami</Td>
        <Td right>{formatNumber(total)}</Td>
      </tr>
    </>
  );
}

type TrialRow = { code: string; name: string; type: string; openingDebit: number; openingCredit: number; debit: number; credit: number; closingDebit: number; closingCredit: number };

function Trial({ range, onAccount }: { range: Range; onAccount: (c: string) => void }) {
  const { data, error, loading } = useData(() => api.get<{ rows: TrialRow[]; totals: Omit<TrialRow, "code" | "name" | "type"> }>("/api/accounting/trial-balance", range), [range.from, range.to]);
  const n = (v: number) => (v ? formatNumber(v) : "");
  return (
    <Card title="Aylanma-saldo vedomosti" actions={<ExportButton path="/api/accounting/trial-balance" params={range} />}>
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : !data?.rows.length ? (
        <Empty>Provodka yoʻq</Empty>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Hisob</Th>
              <Th right>Boshl. Dt</Th>
              <Th right>Boshl. Kt</Th>
              <Th right>Aylanma Dt</Th>
              <Th right>Aylanma Kt</Th>
              <Th right>Oxirgi Dt</Th>
              <Th right>Oxirgi Kt</Th>
            </tr>
          </thead>
          <tbody>
            {data.rows.map((r) => (
              <tr key={r.code} onClick={() => onAccount(r.code)} className="cursor-pointer hover:bg-sunken/60">
                <Td className="min-w-56">
                  <span className="text-price text-muted">{r.code}</span> {r.name}
                </Td>
                <Td right>{n(r.openingDebit)}</Td>
                <Td right>{n(r.openingCredit)}</Td>
                <Td right>{n(r.debit)}</Td>
                <Td right>{n(r.credit)}</Td>
                <Td right className="font-medium">
                  {n(r.closingDebit)}
                </Td>
                <Td right className="font-medium">
                  {n(r.closingCredit)}
                </Td>
              </tr>
            ))}
            <tr className="font-semibold">
              <Td>Jami</Td>
              <Td right>{n(data.totals.openingDebit)}</Td>
              <Td right>{n(data.totals.openingCredit)}</Td>
              <Td right>{n(data.totals.debit)}</Td>
              <Td right>{n(data.totals.credit)}</Td>
              <Td right>{n(data.totals.closingDebit)}</Td>
              <Td right>{n(data.totals.closingCredit)}</Td>
            </tr>
          </tbody>
        </Table>
      )}
    </Card>
  );
}

type Entry = { id: number; date: string; refType: string; refId: number | null; description: string; user: string | null; lines: { account: string; name: string; debit: number; credit: number }[] };

const REF_TYPES: Record<string, string> = {
  sale: "Sotuv",
  return: "Qaytarish",
  purchase: "Kirim",
  cash: "Pul",
  payroll: "Ish haqi",
  tax: "Soliq",
  writeoff: "Hisobdan chiqarish",
  count: "Inventarizatsiya",
  opening: "Boshlangʻich",
  adjust: "Qoldiq tuzatish",
  shift: "Smena farqi",
  shortage: "Kamomad qarori",
  asset: "Asosiy vosita",
  depreciation: "Eskirish",
  reserve: "Shubhali qarz rezervi",
  baddebt: "Umidsiz qarz",
  material: "Material sarfi",
  goods: "Tovar hisobi oʻtkazmasi",
  migrate: "Hisoblar rejasi yangilanishi",
};

function Journal({ range, onAccount }: { range: Range; onAccount: (c: string) => void }) {
  const [account, setAccount] = useState("");
  const [refType, setRefType] = useState("");
  const [page, setPage] = useState(1);
  const accounts = useData(() => api.get<{ code: string; name: string }[]>("/api/accounting/accounts"), []);
  const { data, error, loading } = useData(
    () => api.get<{ total: number; items: Entry[] }>("/api/accounting/journal", { ...range, account, refType, page, size: 100 }),
    [range.from, range.to, account, refType, page],
  );
  return (
    <Card
      title="Xoʻjalik operatsiyalari jurnali"
      actions={
        <>
          <select value={account} onChange={(e) => (setAccount(e.target.value), setPage(1))} className="neu-inset h-10 max-w-64 rounded-full px-4 text-[13px]" aria-label="Hisob">
            <option value="">Barcha hisoblar</option>
            {accounts.data?.map((a) => (
              <option key={a.code} value={a.code}>
                {a.code} — {a.name}
              </option>
            ))}
          </select>
          <select value={refType} onChange={(e) => (setRefType(e.target.value), setPage(1))} className="neu-inset h-10 rounded-full px-4 text-[13px]" aria-label="Manba">
            <option value="">Barcha manbalar</option>
            {Object.entries(REF_TYPES).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <ExportButton path="/api/accounting/journal" params={{ ...range, account, refType }} />
        </>
      }
    >
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : !data?.items.length ? (
        <Empty>Provodka yoʻq</Empty>
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Sana</Th>
                <Th>Mazmuni</Th>
                <Th>Debet</Th>
                <Th>Kredit</Th>
                <Th right>Summa</Th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((e) => {
                const dr = e.lines.filter((l) => l.debit > 0);
                const cr = e.lines.filter((l) => l.credit > 0);
                const rows = Math.max(dr.length, cr.length);
                return Array.from({ length: rows }, (_, i) => (
                  <tr key={`${e.id}-${i}`} className={cn(i === rows - 1 && "[&>td]:border-line")}>
                    {i === 0 && (
                      <>
                        <Td className="align-top whitespace-nowrap text-muted">
                          {formatDateTime(e.date)}
                        </Td>
                        <Td className="max-w-80 align-top">
                          {e.description}
                          <span className="block text-[12px] text-muted">
                            {REF_TYPES[e.refType] ?? e.refType}
                            {e.user && ` · ${e.user}`}
                          </span>
                        </Td>
                      </>
                    )}
                    {i > 0 && (
                      <>
                        <Td />
                        <Td />
                      </>
                    )}
                    <Td className="text-[13px]">
                      {dr[i] && (
                        <button type="button" onClick={() => onAccount(dr[i].account)} className="cursor-pointer text-left hover:underline">
                          <span className="text-price">{dr[i].account}</span> <span className="text-muted">{dr[i].name}</span>
                        </button>
                      )}
                    </Td>
                    <Td className="text-[13px]">
                      {cr[i] && (
                        <button type="button" onClick={() => onAccount(cr[i].account)} className="cursor-pointer text-left hover:underline">
                          <span className="text-price">{cr[i].account}</span> <span className="text-muted">{cr[i].name}</span>
                        </button>
                      )}
                    </Td>
                    <Td right>{formatNumber((dr[i]?.debit ?? 0) || (cr[i]?.credit ?? 0))}</Td>
                  </tr>
                ));
              })}
            </tbody>
          </Table>
          <Pager page={page} size={100} total={data.total} onPage={setPage} />
        </>
      )}
    </Card>
  );
}

function AccountCard({ code, range: initial, onClose }: { code: string; range: Range; onClose: () => void }) {
  const [range, setRange] = useState(initial);
  const { data, error, loading } = useData(
    () => api.get<{ code: string; name: string; opening: number; closing: number; items: { date: string; description: string; debit: number; credit: number; balance: number }[] }>(`/api/accounting/account/${code}`, range),
    [code, range.from, range.to],
  );
  return (
    <Modal open onClose={onClose} wide="xl" title={data ? `${data.code} — ${data.name}` : code}>
      <DateRange className="mb-4" value={range} onChange={setRange} />
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : data ? (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3">
            <Field label="Davr boshiga saldo">
              <p className="text-price text-[18px]">{formatPrice(data.opening)}</p>
            </Field>
            <Field label="Davr oxiriga saldo">
              <p className="text-price text-[18px] font-medium">{formatPrice(data.closing)}</p>
            </Field>
          </div>
          {data.items.length === 0 ? (
            <Empty>Bu davrda yozuv yoʻq</Empty>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Sana</Th>
                  <Th>Mazmuni</Th>
                  <Th right>Debet</Th>
                  <Th right>Kredit</Th>
                  <Th right>Saldo</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((i, k) => (
                  <tr key={k}>
                    <Td className="whitespace-nowrap text-muted">{formatDate(i.date)}</Td>
                    <Td className="max-w-96 truncate">{i.description}</Td>
                    <Td right>{i.debit ? formatNumber(i.debit) : ""}</Td>
                    <Td right>{i.credit ? formatNumber(i.credit) : ""}</Td>
                    <Td right className={cn(i.balance < 0 && "text-sale")}>
                      {formatNumber(i.balance)}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </>
      ) : null}
    </Modal>
  );
}
