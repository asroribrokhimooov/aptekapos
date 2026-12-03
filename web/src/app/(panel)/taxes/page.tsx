"use client";

import { useState } from "react";
import { Calculator, Plus, Wallet } from "lucide-react";
import Link from "next/link";
import { api, REGIME_LABELS, type TaxRegime } from "@/lib/api";
import { PharmaVatWarning } from "@/components/tax-notes";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, currentPeriod, formatNumber, formatPrice } from "@/lib/utils";
import { Badge, Button, Card, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, MoneyInput, monthLabel, MonthInput, PageHeader, Segmented, Stat, Table, Td, Th, useToast } from "@/components/ui";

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

/** Aylanma solig'i chegarasi: yil boshidan daromad. 80% dan oshsa ogohlantiradi, 100% — QQSga o'tish vaqti. */
function ThresholdCard({ t }: { t: Threshold }) {
  if (t.regime !== "turnover") return null;
  const pct = Math.min(100, t.pct);
  return (
    <div className={cn("neu mb-4 rounded-[22px] p-5", t.level === "over" && "ring-2 ring-sale/40", t.level === "near" && "ring-2 ring-warn/40")}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-[14px] font-medium">Aylanma soligʻi chegarasi (yil boshidan)</p>
        <p className="text-price text-[13px] text-muted">
          {formatNumber(t.income)} / {formatNumber(t.limit)} soʻm · <b className={cn(t.level === "over" ? "text-sale" : t.level === "near" ? "text-warn" : "text-ink")}>{t.pct}%</b>
        </p>
      </div>
      <div className="neu-inset mt-3 h-2.5 overflow-hidden rounded-full" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Chegaraga nisbatan">
        <div className={cn("h-full rounded-full", t.level === "over" ? "bg-sale" : t.level === "near" ? "bg-warn" : "bg-ok")} style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-2 text-[12px] text-muted">
        {t.level === "over"
          ? "Chegara oshdi: keyingi oydan QQS toʻlovchiga oʻtish kerak — buxgalter bilan rejimni Sozlamalar → Soliq rejimida almashtiring."
          : t.level === "near"
            ? "Chegaraga yaqinlashdingiz: QQSga oʻtishga tayyorlaning (kirim hisob-fakturalaridagi QQSni yigʻing)."
            : `Chegara: ${formatNumber(t.bhm)} BHM × ${formatNumber(t.bhmValue)} soʻm. Qiymatlar Sozlamalar → Soliq rejimida.`}
      </p>
    </div>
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
      <div className="mb-4 flex flex-wrap items-center gap-3">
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
          <>
            <MonthInput value={period} onChange={setPeriod} />
            <div className="flex flex-wrap items-center gap-2 sm:ml-auto">
              <span className="text-[12.5px] text-muted">Hisobot (soliq.uz tuzilmasida):</span>
              {settings?.tax.regime === "turnover" ? (
                <ExportButton path="/api/accounting/statutory/aylanma" params={{ period }} label="Aylanma soligʻi" />
              ) : (
                <ExportButton path="/api/accounting/statutory/qqs" params={{ period }} label="QQS + ilovalar" />
              )}
              <ExportButton path="/api/accounting/statutory/jshds" params={{ period }} label="JShDS va ijtimoiy" />
            </div>
          </>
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
            <>
              <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-5">
                <Stat label="Oy tushumi" value={formatPrice(s.revenue)} hint="qaytarishlarsiz" />
                <Stat label="Hisoblangan soliqlar" value={formatPrice(s.total)} />
                <Stat label="Toʻlangan (shu oyda)" value={formatPrice(s.paidTotal)} tone="ok" />
                <Stat label="Byudjetga qarz (641x)" value={formatPrice(s.budgetDebt)} tone={s.budgetDebt > 0 ? "warn" : undefined} hint="oy oxiriga" />
                <Stat label="Fondlarga qarz (6520, 6521)" value={formatPrice(s.socialDebt)} tone={s.socialDebt > 0 ? "warn" : undefined} />
              </div>
              {s.regime === "turnover" && s.entity === "llc" && (
                <div className="-mt-1 mb-4">
                  <PharmaVatWarning />
                </div>
              )}
              {s.esf && s.esf.count > 0 && (
                <p className="mb-4 rounded-xl bg-warn/10 px-4 py-3 text-[13px]">
                  <b className="text-warn">ESF tasdiqlanmagan:</b> shu oyda {s.esf.count} ta kirim, QQS {formatPrice(s.esf.vat)}. Kirim QQSni faqat tasdiqlangan elektron hisob-faktura boʻyicha hisobga olish mumkin —{" "}
                  <Link href="/purchases" className="underline">
                    Kirimlar
                  </Link>{" "}
                  boʻlimida ESF raqami va holatini kiriting.
                </p>
              )}
              {s.debts.length > 0 && (
                <div className="mb-4 flex flex-wrap gap-2">
                  {s.debts.map((d) => (
                    <span key={d.account} className="rounded-full bg-raised px-3 py-1.5 text-[12.5px] shadow-soft-sm">
                      <span className="text-muted">{d.account} · {d.name.replace(/^Byudjetga qarz: /, "")}:</span> <b className={cn("text-price", d.amount > 0 ? "text-warn" : "text-ok")}>{formatNumber(d.amount)}</b>
                    </span>
                  ))}
                </div>
              )}
              <ThresholdCard t={s.threshold} />
              <Card
                title={monthName(s.period)}
                actions={
                  <Button variant="soft" onClick={() => setManual(true)}>
                    <Plus /> Mol-mulk / yer soligʻi
                  </Button>
                }
              >
                <Table>
                  <thead>
                    <tr>
                      <Th>Soliq</Th>
                      <Th right>Hisob asosi</Th>
                      <Th right>Stavka</Th>
                      <Th right>Hisob boʻyicha</Th>
                      <Th right>Yozilgan</Th>
                      <Th right>Toʻlangan</Th>
                      <Th />
                    </tr>
                  </thead>
                  <tbody>
                    {s.items.map((i) => {
                      const stale = i.accrued !== null && !i.auto && i.accrued !== i.amount;
                      return (
                        <tr key={i.type}>
                          <Td>
                            <span className="font-medium">{i.label}</span>
                            <span className="block text-[12px] text-muted">{i.note}</span>
                          </Td>
                          <Td right>
                            {formatNumber(i.base)}
                            {i.baseLabel && <span className="block text-[12px] text-muted">{i.baseLabel}</span>}
                          </Td>
                          <Td right className="text-muted">
                            {i.rate ? `${i.rate}%` : "—"}
                          </Td>
                          <Td right className="font-medium">
                            {formatNumber(i.amount)}
                          </Td>
                          <Td right>
                            {i.accrued === null ? <Badge tone="warn">yozilmagan</Badge> : <span className={cn(stale && "text-warn")}>{formatNumber(i.accrued)}</span>}
                            {stale && <span className="block text-[11.5px] text-brass">qayta hisoblang</span>}
                          </Td>
                          <Td right className={i.paid ? "text-ok" : "text-muted"}>
                            {i.paid ? formatNumber(i.paid) : "—"}
                          </Td>
                          <Td right>
                            <div className="flex justify-end gap-1.5">
                              {!i.auto && (
                                <Button variant="soft" className="h-9 px-3" busy={busy === i.type} onClick={() => accrue(i)}>
                                  <Calculator /> {i.accrued === null ? "Hisoblash" : "Qayta"}
                                </Button>
                              )}
                              <Button variant="soft" className="h-9 px-3" onClick={() => setPay(i)}>
                                <Wallet /> Toʻlash
                              </Button>
                            </div>
                          </Td>
                        </tr>
                      );
                    })}
                  </tbody>
                </Table>
                <div className="neu-inset mt-5 rounded-2xl p-4 text-[13px] text-muted">
                  <p className="mb-1 font-medium text-ink">Qanday ishlaydi</p>
                  <ul className="list-disc space-y-1 pl-5">
                    <li>«Hisoblash» tugmasi oy soligʻini buxgalteriyaga yozadi: aylanma soligʻi Dt 9820 — Kt 6411, foyda soligʻi Dt 9810 — Kt 6413, mol-mulk va yer soligʻi Dt 9430 — Kt 6415. Har soliq boʻyicha qarz oʻz subhisobida koʻrinadi. Oy davomida sotuv boʻlsa, oy oxirida qayta bosing.</li>
                    <li>Sotuvdagi QQS darhol 6412 ga yoziladi; QQS rejimida kirim QQS (4410) «Hisoblash»da zachyot qilinadi.</li>
                    <li>Dividend soligʻi (MChJ) «Pul → Egasi oldi» bilan avtomatik ushlanadi: Dt 8710 — Kt 6610, keyin Dt 6610 — Kt 6416 va kassa/bank.</li>
                    <li>Foyda soligʻi yil boshidan oʻsib boruvchi jamida hisoblanadi: oldingi oylarda yozilgani ayiriladi.</li>
                    <li>JShDS va ijtimoiy soliq «Ish haqi» vedomosti tasdiqlanganda avtomatik yoziladi.</li>
                    <li>«Toʻlash» — bankdan soliq toʻlovi (Dt 641x — Kt 5110), «Pul» boʻlimida ham koʻrinadi.</li>
                    <li>Hisob-kitob yordamchi vosita: hisobotni soliq.uz orqali topshirishdan oldin buxgalter bilan tekshiring.</li>
                  </ul>
                </div>
              </Card>
            </>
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

const LABELS: Record<string, string> = { turnover: "Aylanma", vat: "QQS", profit: "Foyda", pit: "JShDS", social: "Ijtimoiy", property: "Mol-mulk", land: "Yer", other: "Boshqa", dividend: "Dividend", sole_social: "YaTT ijtimoiy" };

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
