"use client";

import { useState } from "react";
import { Building, Calculator, ChevronDown, Coins, FileDown, HeartHandshake, Landmark, type LucideIcon, MapPinned, Percent, Plus, Receipt, TrendingUp, UserRound, Wallet } from "lucide-react";
import Link from "next/link";
import { api, REGIME_LABELS, type TaxRegime } from "@/lib/api";
import { Note, PharmaVatWarning } from "@/components/tax-notes";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, currentPeriod, formatNumber, formatPrice } from "@/lib/utils";
import { Button, Card, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, MoneyInput, monthLabel, MonthInput, PageHeader, Segmented, Table, Td, Th, useToast } from "@/components/ui";

type TaxItem = { type: string; label: string; base: number; baseLabel?: string; rate: number; amount: number; note: string; accrued: number | null; accruedAt: string | null; paid: number; auto?: boolean; manual?: boolean; outputVat?: number; inputVat?: number };
type Threshold = { income: number; limit: number; pct: number; level: "ok" | "near" | "over"; regime: TaxRegime; bhm: number; bhmValue: number };
type Summary = {
  period: string;
  regime: TaxRegime;
  entity: "llc" | "sole";
  revenue: number;
  otherIncome: number;
  items: TaxItem[];
  total: number;
  paidTotal: number;
  budgetDebt: number;
  socialDebt: number;
  debts: { account: string; name: string; amount: number }[];
  esf: { count: number; vat: number } | null;
  threshold: Threshold;
};
type Year = { year: number; months: { period: string; revenue: number; total: number; paid: number; items: Record<string, number> }[] };

const monthName = monthLabel;

/** Har soliq turi uchun belgi (rangsiz — sahifa sokin ko'rinsin). */
const TAX_ICON: Record<string, LucideIcon> = {
  turnover: Percent,
  vat: Receipt,
  profit: TrendingUp,
  pit: UserRound,
  inps: UserRound,
  social: HeartHandshake,
  sole_social: HeartHandshake,
  property: Building,
  land: MapPinned,
  dividend: Coins,
};

/** Aylanma solig'i chegarasi: yil boshidan daromad. 80% dan oshsa ogohlantiradi, 100% — QQSga o'tish vaqti. */
function ThresholdCard({ t }: { t: Threshold }) {
  if (t.regime !== "turnover") return null;
  const pct = Math.min(100, t.pct);
  return (
    <section className="neu animate-rise mb-4 rounded-[24px] p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-[14px] font-medium">Aylanma soligʻi chegarasi</p>
        <p className="text-price text-[13px] text-muted">
          {formatNumber(t.income)} / {formatNumber(t.limit)} soʻm · <span className="font-medium text-ink">{t.pct}%</span>
        </p>
      </div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Chegaraga nisbatan">
        <div className={cn("h-full rounded-full transition-[width] duration-500", t.level === "over" ? "bg-sale/80" : t.level === "near" ? "bg-warn/80" : "bg-ink/35")} style={{ width: `${Math.max(pct, 1)}%` }} />
      </div>
      <p className="mt-2 text-[12.5px] text-muted">
        {t.level === "over"
          ? "Chegara oshdi: keyingi oydan QQS toʻlovchiga oʻtish kerak — rejimni Sozlamalar → Soliq rejimida almashtiring."
          : t.level === "near"
            ? "Chegaraga yaqinlashdingiz: QQSga oʻtishga tayyorlaning (kirim hisob-fakturalaridagi QQSni yigʻing)."
            : `Yil boshidan daromad. Chegara: ${formatNumber(t.bhm)} BHM × ${formatNumber(t.bhmValue)} soʻm.`}
      </p>
    </section>
  );
}

export default function TaxesPage() {
  const { settings } = useSession();
  const toast = useToast();
  const [period, setPeriod] = useState(currentPeriod());
  const [year, setYear] = useState(new Date().getFullYear());
  const [view, setView] = useState<"month" | "year">("month");
  const [manual, setManual] = useState(false);
  const [pay, setPay] = useState<TaxItem | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const data = useData(() => api.get<Summary>("/api/taxes", { period }), [period]);
  const yearly = useData(() => (view === "year" ? api.get<Year>("/api/taxes/year", { year }) : Promise.resolve(null)), [view, year]);
  const s = data.data;

  const accrue = async (item: TaxItem) => {
    setBusy(item.type);
    try {
      await api.post("/api/taxes/accrue", { period, taxType: item.type, amount: item.manual ? item.amount : undefined });
      toast(`${item.label} hisoblab yozildi`);
      data.reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader
        title="Soliqlar"
        description={
          settings?.tax.regime === "vat"
            ? `Rejim: QQS toʻlovchi (QQS ${settings.tax.vatRate}%, foyda soligʻi ${settings.tax.profitRate}%). Sozlamalardan oʻzgartiriladi`
            : settings?.tax.regime === "vat_simple"
              ? `Rejim: ${REGIME_LABELS.vat_simple.replace("6%", `${settings.tax.simpleVatRate}%`)}, foyda soligʻi ${settings.tax.profitRate}%. Sozlamalardan oʻzgartiriladi`
              : `Rejim: aylanmadan olinadigan soliq (${settings?.tax.turnoverRate ?? 4}%). Sozlamalardan oʻzgartiriladi`
        }
      />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Segmented
          label="Koʻrinish"
          value={view}
          onChange={setView}
          options={[
            { value: "month", label: "Oylik hisob-kitob" },
            { value: "year", label: "Yillik jadval" },
          ]}
        />
        {view === "month" ? (
          <MonthInput value={period} onChange={setPeriod} />
        ) : (
          <select value={year} onChange={(e) => setYear(Number(e.target.value))} className="neu-inset h-10 rounded-full px-4 text-[13px]" aria-label="Yil">
            {[0, 1, 2].map((d) => {
              const y = new Date().getFullYear() - d;
              return (
                <option key={y} value={y}>
                  {y}
                </option>
              );
            })}
          </select>
        )}
      </div>

      {view === "month" ? (
        <>
          <ErrorNote message={data.error} />
          {data.loading && !s ? (
            <Loading />
          ) : s ? (
            <div key={s.period} className="animate-fade">
              {/* Oy xulosasi: hisoblangan / to'langan / qarz va soliq.uz hisobotlari */}
              <div className="mb-4 grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
                <section className="neu animate-rise rounded-[24px] p-5 md:p-6">
                  <p className="text-[13px] text-muted">{monthName(s.period)} · hisoblangan soliqlar</p>
                  <p className="text-price font-display mt-1 text-[clamp(28px,6vw,38px)] leading-none font-semibold">{formatPrice(s.total)}</p>
                  <PaidBar paid={s.paidTotal} total={s.total} />
                  <div className="mt-5 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-line/60 pt-4 sm:grid-cols-4">
                    <Mini label="Oy tushumi" value={formatPrice(s.revenue)} hint="qaytarishlarsiz" />
                    <Mini label="Boshqa daromad" value={formatPrice(s.otherIncome)} />
                    <Mini label="Byudjetga qarz" value={formatPrice(s.budgetDebt)} hint="641x, oy oxiriga" />
                    <Mini label="Fondlarga qarz" value={formatPrice(s.socialDebt)} hint="6520, 6521" />
                  </div>
                </section>
                <section className="neu animate-rise rounded-[24px] p-5 md:p-6">
                  <div className="mb-3 flex items-center gap-3">
                    <span className="grid size-9 place-items-center rounded-full bg-sunken text-muted">
                      <FileDown className="size-[18px]" />
                    </span>
                    <span>
                      <h2 className="text-title text-[16px]">Hisobotlar</h2>
                      <p className="text-[12px] text-muted">soliq.uz tuzilmasida, Excel</p>
                    </span>
                  </div>
                  <ul className="divide-y divide-line/60">
                    {settings?.tax.regime === "turnover" ? (
                      <ReportRow title="Aylanma soligʻi" hint="Oylik hisob-kitob">
                        <ExportButton path="/api/accounting/statutory/aylanma" params={{ period }} label="Yuklab olish" className="h-9 px-3" />
                      </ReportRow>
                    ) : (
                      <ReportRow title="QQS hisob-kitobi" hint="1-ilova (stavkalar), 2-ilova (ESF reyestri)">
                        <ExportButton path="/api/accounting/statutory/qqs" params={{ period }} label="Yuklab olish" className="h-9 px-3" />
                      </ReportRow>
                    )}
                    <ReportRow title="JShDS va ijtimoiy soliq" hint="Xodimlar kesimida, INPS bilan">
                      <ExportButton path="/api/accounting/statutory/jshds" params={{ period }} label="Yuklab olish" className="h-9 px-3" />
                    </ReportRow>
                  </ul>
                </section>
              </div>

              {s.regime === "turnover" && s.entity === "llc" && <PharmaVatWarning className="mb-4" />}
              {s.esf && s.esf.count > 0 && (
                <Note title="ESF tasdiqlanmagan" className="mb-4">
                  Shu oyda {s.esf.count} ta kirim, QQS {formatPrice(s.esf.vat)}. Kirim QQS faqat tasdiqlangan elektron hisob-faktura boʻyicha hisobga olinadi —{" "}
                  <Link href="/purchases" className="text-ink underline underline-offset-2">
                    Kirimlar
                  </Link>{" "}
                  boʻlimida ESF raqami va holatini kiriting.
                </Note>
              )}
              <ThresholdCard t={s.threshold} />

              <div className="mt-6 mb-3 flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-title text-[19px]">Soliqlar</h2>
                <Button variant="soft" onClick={() => setManual(true)}>
                  <Plus /> Mol-mulk / yer soligʻi
                </Button>
              </div>
              {s.items.length === 0 ? (
                <Empty>Bu oy uchun soliq yoʻq</Empty>
              ) : (
                <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                  {s.items.map((i) => (
                    <TaxCard key={i.type} i={i} busy={busy === i.type} onAccrue={() => accrue(i)} onPay={() => setPay(i)} />
                  ))}
                </div>
              )}

              {s.debts.length > 0 && (
                <Card title="Byudjet bilan hisob-kitob" className="mt-4">
                  <ul className="grid grid-cols-1 gap-x-6 sm:grid-cols-2">
                    {s.debts.map((d) => (
                      <li key={d.account} className="flex items-baseline justify-between gap-3 border-b border-line/60 py-2.5 text-[13.5px]">
                        <span className="min-w-0 truncate">
                          <span className="text-price text-muted">{d.account}</span> {d.name.replace(/^Byudjetga qarz: /, "")}
                        </span>
                        <span className="text-price shrink-0 font-medium">{formatNumber(d.amount)}</span>
                      </li>
                    ))}
                  </ul>
                </Card>
              )}

              <details className="group neu-inset mt-4 rounded-2xl p-4 text-[13px] text-muted">
                <summary className="flex cursor-pointer list-none items-center justify-between font-medium text-ink">
                  Qanday ishlaydi
                  <ChevronDown className="size-4 transition-transform group-open:rotate-180" />
                </summary>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  <li>«Hisoblash» tugmasi oy soligʻini buxgalteriyaga yozadi: aylanma soligʻi Dt 9820 — Kt 6411, foyda soligʻi Dt 9810 — Kt 6413, mol-mulk va yer soligʻi Dt 9430 — Kt 6415. Har soliq boʻyicha qarz oʻz subhisobida koʻrinadi. Oy davomida sotuv boʻlsa, oy oxirida qayta bosing.</li>
                  <li>Sotuvdagi QQS darhol 6412 ga yoziladi; QQS rejimida kirim QQS (4410) «Hisoblash»da zachyot qilinadi.</li>
                  <li>Dividend soligʻi (MChJ) «Pul → Egasi oldi» bilan avtomatik ushlanadi: Dt 8710 — Kt 6610, keyin Dt 6610 — Kt 6416 va kassa/bank.</li>
                  <li>Foyda soligʻi yil boshidan oʻsib boruvchi jamida hisoblanadi: oldingi oylarda yozilgani ayiriladi.</li>
                  <li>JShDS va ijtimoiy soliq «Ish haqi» vedomosti tasdiqlanganda avtomatik yoziladi.</li>
                  <li>«Toʻlash» — bankdan soliq toʻlovi (Dt 641x — Kt 5110), «Pul» boʻlimida ham koʻrinadi.</li>
                  <li>Hisob-kitob yordamchi vosita: hisobotni soliq.uz orqali topshirishdan oldin buxgalter bilan tekshiring.</li>
                </ul>
              </details>
            </div>
          ) : null}
        </>
      ) : (
        <Card title={`${year}-yil soliqlari`} actions={<ExportButton path="/api/taxes/year" params={{ year }} />}>
          <ErrorNote message={yearly.error} />
          {yearly.loading && !yearly.data ? (
            <Loading />
          ) : !yearly.data?.months.length ? (
            <Empty>Maʼlumot yoʻq</Empty>
          ) : (
            <YearTable data={yearly.data} />
          )}
        </Card>
      )}

      {manual && (
        <ManualTax
          period={period}
          onClose={() => setManual(false)}
          onDone={() => {
            setManual(false);
            data.reload();
          }}
        />
      )}
      {pay && (
        <PayTax
          item={pay}
          onClose={() => setPay(null)}
          onDone={() => {
            setPay(null);
            data.reload();
          }}
        />
      )}
    </>
  );
}

function PaidBar({ paid, total }: { paid: number; total: number }) {
  const pct = total > 0 ? Math.min(100, Math.round((paid / total) * 100)) : paid > 0 ? 100 : 0;
  return (
    <div className="mt-4">
      <div className="mb-1.5 flex justify-between text-[12.5px] text-muted">
        <span>
          Toʻlangan: <span className="text-price font-medium text-ink">{formatPrice(paid)}</span>
        </span>
        <span className="text-price">{pct}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Toʻlangan ulushi">
        <div className="h-full rounded-full bg-ok/70 transition-[width] duration-500" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function Mini({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="min-w-0">
      <p className="truncate text-[12px] text-muted">{label}</p>
      <p className="text-price mt-0.5 truncate text-[15px] font-medium">{value}</p>
      {hint && <p className="truncate text-[11.5px] text-muted">{hint}</p>}
    </div>
  );
}

function ReportRow({ title, hint, children }: { title: string; hint: string; children: React.ReactNode }) {
  return (
    <li className="flex items-center gap-3 px-3.5 py-3">
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14px] font-medium">{title}</span>
        <span className="block truncate text-[12px] text-muted">{hint}</span>
      </span>
      {children}
    </li>
  );
}

/** Bitta soliq: summa, asos va stavka, holat (yozilmagan / yozilgan / to'langan) va amallar. */
function TaxCard({ i, busy, onAccrue, onPay }: { i: TaxItem; busy: boolean; onAccrue: () => void; onPay: () => void }) {
  const Icon = TAX_ICON[i.type] ?? Landmark;
  const stale = i.accrued !== null && !i.auto && i.accrued !== i.amount;
  const due = i.accrued ?? i.amount;
  const left = Math.max(0, due - i.paid);
  const pct = due > 0 ? Math.min(100, Math.round((i.paid / due) * 100)) : 0;
  return (
    <section className="neu lift flex min-w-0 flex-col rounded-[22px] p-4">
      <div className="flex items-start gap-3">
        <span className="grid size-9 shrink-0 place-items-center rounded-full bg-sunken text-muted">
          <Icon className="size-[18px]" strokeWidth={1.9} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] leading-tight font-medium">{i.label}</span>
          <span className="mt-0.5 block text-[12px] text-muted">{i.note}</span>
        </span>
        <Status kind={i.accrued === null ? "none" : i.paid > 0 && left === 0 ? "paid" : stale ? "stale" : "accrued"} />
      </div>
      <p className="text-price mt-4 text-[22px] leading-none font-semibold">{formatNumber(i.amount)}</p>
      <p className="mt-1.5 text-[12.5px] text-muted">
        Asos: <span className="text-price text-ink">{formatNumber(i.base)}</span>
        {i.baseLabel && <> ({i.baseLabel})</>}
        {i.rate ? <> · stavka {i.rate}%</> : null}
      </p>
      {i.accrued !== null && (
        <p className="mt-0.5 text-[12.5px] text-muted">
          Yozilgan: <span className="text-price">{formatNumber(i.accrued)}</span>
        </p>
      )}
      <div className="mt-3">
        <div className="h-1 overflow-hidden rounded-full bg-sunken" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={`${i.label}: toʻlangan ulushi`}>
          <div className="h-full rounded-full bg-ok/70" style={{ width: `${pct}%` }} />
        </div>
        <p className="mt-1 flex justify-between text-[12px] text-muted">
          <span>
            Toʻlangan: <span className="text-price text-ink">{i.paid ? formatNumber(i.paid) : "—"}</span>
          </span>
          {left > 0 && <span className="text-price">qoldi {formatNumber(left)}</span>}
        </p>
      </div>
      <div className="mt-auto flex gap-2 pt-4">
        {!i.auto && (
          <Button variant="soft" className="h-9 flex-1 px-3" busy={busy} onClick={onAccrue}>
            <Calculator /> {i.accrued === null ? "Hisoblash" : "Qayta"}
          </Button>
        )}
        <Button variant="soft" className="h-9 flex-1 px-3" onClick={onPay}>
          <Wallet /> Toʻlash
        </Button>
      </div>
    </section>
  );
}

/** Holat: kichik nuqta va so'z — rangli «badge»larsiz. */
function Status({ kind }: { kind: "none" | "accrued" | "stale" | "paid" }) {
  const map = {
    none: { label: "yozilmagan", dot: "bg-muted/50" },
    accrued: { label: "yozilgan", dot: "bg-brass" },
    stale: { label: "qayta hisoblang", dot: "bg-warn" },
    paid: { label: "toʻlangan", dot: "bg-ok" },
  }[kind];
  return (
    <span className="flex shrink-0 items-center gap-1.5 text-[12px] text-muted">
      <span className={cn("size-1.5 rounded-full", map.dot)} aria-hidden />
      {map.label}
    </span>
  );
}

const LABELS: Record<string, string> = { turnover: "Aylanma", vat: "QQS", profit: "Foyda", pit: "JShDS", inps: "INPS", social: "Ijtimoiy", property: "Mol-mulk", land: "Yer", other: "Boshqa", dividend: "Dividend", sole_social: "YaTT ijtimoiy" };

function YearTable({ data }: { data: Year }) {
  const types = [...new Set(data.months.flatMap((m) => Object.keys(m.items)))];
  const sum = (f: (m: Year["months"][number]) => number) => data.months.reduce((a, m) => a + f(m), 0);
  return (
    <Table>
      <thead>
        <tr>
          <Th>Oy</Th>
          <Th right>Tushum</Th>
          {types.map((t) => (
            <Th key={t} right>
              {LABELS[t] ?? t}
            </Th>
          ))}
          <Th right>Jami</Th>
          <Th right>Toʻlangan</Th>
        </tr>
      </thead>
      <tbody>
        {data.months.map((m) => (
          <tr key={m.period}>
            <Td className="capitalize">{monthName(m.period)}</Td>
            <Td right>{formatNumber(m.revenue)}</Td>
            {types.map((t) => (
              <Td key={t} right className="text-muted">
                {m.items[t] ? formatNumber(m.items[t]) : "—"}
              </Td>
            ))}
            <Td right className="font-medium">
              {formatNumber(m.total)}
            </Td>
            <Td right className="text-ok">
              {formatNumber(m.paid)}
            </Td>
          </tr>
        ))}
        <tr className="font-semibold">
          <Td>Jami</Td>
          <Td right>{formatNumber(sum((m) => m.revenue))}</Td>
          {types.map((t) => (
            <Td key={t} right>
              {formatNumber(sum((m) => m.items[t] ?? 0))}
            </Td>
          ))}
          <Td right>{formatNumber(sum((m) => m.total))}</Td>
          <Td right>{formatNumber(sum((m) => m.paid))}</Td>
        </tr>
      </tbody>
    </Table>
  );
}

function ManualTax({ period, onClose, onDone }: { period: string; onClose: () => void; onDone: () => void }) {
  const [type, setType] = useState("property");
  const [amount, setAmount] = useState(0);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title="Qoʻlda hisoblanadigan soliq"
      footer={
        <Button
          disabled={!amount || busy}
          onClick={async () => {
            setBusy(true);
            try {
              await api.post("/api/taxes/accrue", { period, taxType: type, amount, note });
              onDone();
            } catch (e) {
              setError((e as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          Yozish
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Segmented
          label="Turi"
          value={type}
          onChange={setType}
          options={[
            { value: "property", label: "Mol-mulk" },
            { value: "land", label: "Yer" },
            { value: "other", label: "Boshqa" },
          ]}
        />
        <Field label="Oylik summa">
          <MoneyInput autoFocus value={amount} onValue={setAmount} />
        </Field>
        <Field label="Izoh">
          <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Masalan: 120 m² × stavka" />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}

function PayTax({ item, onClose, onDone }: { item: TaxItem; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [amount, setAmount] = useState(Math.max(0, (item.accrued ?? item.amount) - item.paid));
  const [method, setMethod] = useState("bank");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      onClose={onClose}
      title={`${item.label}: toʻlov`}
      footer={
        <Button
          busy={busy}
          disabled={!amount}
          onClick={async () => {
            setBusy(true);
            try {
              await api.post("/api/cash/operations", { kind: "tax", amount, method, taxType: item.type, note: item.label });
              toast("Soliq toʻlovi yozildi");
              onDone();
            } catch (e) {
              toast((e as Error).message, "bad");
              setBusy(false);
            }
          }}
        >
          Saqlash
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Summa">
          <MoneyInput autoFocus value={amount} onValue={setAmount} />
        </Field>
        <Segmented
          label="Usul"
          value={method}
          onChange={setMethod}
          options={[
            { value: "bank", label: "Bank" },
            { value: "cash", label: "Naqd" },
            { value: "card", label: "Karta" },
          ]}
        />
      </div>
    </Modal>
  );
}
