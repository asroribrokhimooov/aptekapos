"use client";

import { useState } from "react";
import { CalendarClock, CheckCircle2, Download, FileArchive, Undo2 } from "lucide-react";
import { api, download } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDate } from "@/lib/utils";
import { Badge, Button, Card, Empty, ErrorNote, Loading, Select, Stat, useToast } from "@/components/ui";

type Item = {
  key: string;
  title: string;
  freq: "month" | "quarter" | "year";
  period: string;
  periodLabel: string;
  due: string;
  daysLeft: number;
  status: "open" | "ready" | "soon" | "overdue" | "done";
  doneAt: string | null;
  law: string;
  where: string;
  note: string;
  conditional: boolean;
};
type Calendar = { year: number; regime: string; items: Item[]; next: Item | null; overdue: number };

const STATUS: Record<Item["status"], { label: string; tone: "neutral" | "ok" | "warn" | "bad" | "ink" }> = {
  open: { label: "Davr davom etmoqda", tone: "neutral" },
  ready: { label: "Tayyor", tone: "ok" },
  soon: { label: "Muddati yaqin", tone: "warn" },
  overdue: { label: "Muddati oʻtgan", tone: "bad" },
  done: { label: "Topshirildi", tone: "ink" },
};
const FREQ = { month: "Oylik", quarter: "Choraklik", year: "Yillik" };

export function StatutoryCalendar() {
  const toast = useToast();
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [filter, setFilter] = useState<"todo" | "all">("todo");
  const [busy, setBusy] = useState<string | null>(null);
  const { data, error, loading, reload } = useData(() => api.get<Calendar>("/api/accounting/statutory", { year }), [year]);

  const get = async (it: Item, format: "pdf" | "xlsx") => {
    setBusy(`${it.key}:${it.period}:${format}`);
    try {
      await download(`/api/accounting/statutory/${it.key}`, { period: it.period, format }, `${it.key}-${it.period}.${format}`);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };
  const mark = async (it: Item, done: boolean) => {
    try {
      await api.post("/api/accounting/statutory/done", { key: it.key, period: it.period, done });
      toast(done ? "Topshirildi deb belgilandi" : "Belgi olib tashlandi");
      reload();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  const pack = async (format: "pdf" | "xlsx") => {
    setBusy(`pack:${format}`);
    try {
      await download("/api/accounting/statutory/pack", { year, format }, `hisobotlar-${year}.zip`);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };

  if (error) return <ErrorNote message={error} />;
  if (loading && !data) return <Loading />;
  if (!data) return null;
  const items = data.items.filter((i) => filter === "all" || i.status !== "done");
  const ready = data.items.filter((i) => i.status === "ready" || i.status === "soon").length;

  return (
    <>
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Keyingi muddat" value={data.next ? formatDate(data.next.due) : "—"} hint={data.next ? `${data.next.title} · ${data.next.periodLabel}` : undefined} />
        <Stat label="Topshirishga tayyor" value={ready} />
        <Stat label="Muddati oʻtgan" value={data.overdue} tone={data.overdue ? "bad" : "ok"} />
        <Stat label="Soliq rejimi" value={data.regime === "turnover" ? "Aylanma soliq" : "QQS + foyda soligʻi"} hint="Sozlamalar → Soliq rejimi" />
      </div>
      <Card
        title={
          <span className="flex items-center gap-2">
            <CalendarClock className="size-5" /> Hisobot kalendari
          </span>
        }
        actions={
          <div className="flex flex-wrap gap-2">
            <Select value={String(year)} onChange={(e) => setYear(Number(e.target.value))} className="h-10 w-28" aria-label="Yil">
              {[thisYear + 1, thisYear, thisYear - 1, thisYear - 2].map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </Select>
            <Select value={filter} onChange={(e) => setFilter(e.target.value as "todo" | "all")} className="h-10 w-44" aria-label="Koʻrinish">
              <option value="todo">Topshirilmaganlar</option>
              <option value="all">Hammasi</option>
            </Select>
            <Button variant="soft" busy={busy === "pack:pdf"} onClick={() => pack("pdf")}>
              <FileArchive /> Yil — PDF
            </Button>
            <Button variant="soft" busy={busy === "pack:xlsx"} onClick={() => pack("xlsx")}>
              <FileArchive /> Yil — Excel
            </Button>
          </div>
        }
      >
        <p className="mb-4 text-[13px] text-muted">
          Kichik korxona (MChJ) — veterinariya aptekasi uchun Oʻzbekiston qonunchiligida talab qilinadigan davriy hisobotlar. Har biri davr tugashi bilan tizimdagi maʼlumotlardan avtomatik tayyorlanadi — PDF yoki Excel qilib saqlab, my.soliq.uz orqali topshiring. Muddat dam olish kuniga toʻgʻri kelsa — keyingi ish kuni.
        </p>
        {items.length === 0 ? (
          <Empty>Hammasi topshirilgan</Empty>
        ) : (
          <ul className="flex flex-col gap-2">
            {items.map((it) => {
              const st = STATUS[it.status];
              const id = `${it.key}:${it.period}`;
              return (
                <li key={id} className={cn("neu-inset flex flex-wrap items-center gap-3 rounded-2xl px-4 py-3", it.status === "done" && "opacity-70")}>
                  <div className="w-24 shrink-0 text-center">
                    <p className="text-price text-[15px] font-medium">{formatDate(it.due)}</p>
                    <p className={cn("text-[11.5px]", it.status === "overdue" ? "text-sale" : "text-muted")}>
                      {it.status === "done" ? "topshirildi" : it.daysLeft >= 0 ? `${it.daysLeft} kun qoldi` : `${-it.daysLeft} kun oʻtdi`}
                    </p>
                  </div>
                  <div className="min-w-60 flex-1">
                    <p className="text-[14px] font-medium">
                      {it.title} <span className="font-normal text-muted">— {it.periodLabel}</span>
                    </p>
                    <p className="text-[12px] text-muted">
                      {FREQ[it.freq]} · {it.where} · {it.law}
                      {it.conditional ? " · faqat shunday soliq obʼekti boʻlsa" : ""}
                    </p>
                    {it.note && <p className="text-[12px] text-muted">{it.note}</p>}
                  </div>
                  <Badge tone={st.tone}>{st.label}</Badge>
                  <div className="flex gap-1.5">
                    <Button variant="soft" className="h-9 px-3" busy={busy === `${id}:pdf`} onClick={() => get(it, "pdf")}>
                      <Download /> PDF
                    </Button>
                    <Button variant="soft" className="h-9 px-3" busy={busy === `${id}:xlsx`} onClick={() => get(it, "xlsx")}>
                      Excel
                    </Button>
                    {it.status === "done" ? (
                      <Button variant="ghost" className="h-9 px-3" onClick={() => mark(it, false)} aria-label="Belgini olib tashlash">
                        <Undo2 />
                      </Button>
                    ) : (
                      it.status !== "open" && (
                        <Button variant="ghost" className="h-9 px-3" onClick={() => mark(it, true)}>
                          <CheckCircle2 /> Topshirildi
                        </Button>
                      )
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        <p className="mt-4 text-[12px] text-muted">
          Asos: Soliq kodeksi (389, 407, 417, 431, 470-moddalar; QQS rejimida 273, 339-moddalar), Moliya vazirligining moliyaviy hisobot Nizomi (AV 3567-son, 2025-yildan). Choraklik moliyaviy hisobot 2023-yildan bekor qilingan. Qonunchilik oʻzgarishi mumkin — topshirishdan oldin buxgalteringiz bilan tekshiring.
        </p>
      </Card>
    </>
  );
}
