"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ChevronDown, FileDown, ListOrdered, Printer, ReceiptText, ScrollText } from "lucide-react";
import { api, type Paged, type Sale, type Shift } from "@/lib/api";
import { desktop, printError, printPage, savePdf } from "@/lib/print";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, formatDateTime, formatNumber, formatPrice, formatTime } from "@/lib/utils";
import { Badge, Button, Card, Empty, ErrorNote, Loading, Modal, MoneyInput, PageHeader, Pager, Segmented, Stat, Table, Td, Th } from "@/components/ui";
import { ShiftSummary } from "@/components/sale-tools";
import { PrintArea, ReceiptsBatch, SaleReceipt, ShiftReceipt, paymentSummary, receiptStatus } from "@/components/receipt";

export default function ShiftsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Shifts />
    </Suspense>
  );
}

function Shifts() {
  const router = useRouter();
  const params = useSearchParams();
  const [page, setPage] = useState(1);
  const openId = Number(params.get("id")) || null;
  const setOpenId = (id: number | null) => router.replace(id ? `/shifts?id=${id}` : "/shifts", { scroll: false });
  const list = useData(() => api.get<Paged<Shift>>("/api/shifts", { page, size: 30 }), [page]);

  const items = list.data?.items ?? [];
  const open = items.find((s) => s.status === "open");
  const net = items.reduce((a, s) => a + (s.salesNet ?? 0), 0);
  const short = items.filter((s) => (s.difference ?? 0) < 0);
  const unposted = items.filter((s) => s.status === "closed" && s.difference && !s.differencePosted).length;

  return (
    <>
      <PageHeader title="Smenalar" description="Har bir smena alohida saqlanadi: nima sotilgani, cheklar, kassadagi pul. Hisobot va cheklarni qayta chop etish mumkin" />
      <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Hozir" value={open ? `#${open.number} ochiq` : "Ochiq smena yoʻq"} hint={open ? `${open.cashier ?? ""} · ${formatDateTime(open.openedAt)}` : undefined} tone={open ? "ok" : undefined} />
        <Stat label="Sahifadagi sof savdo" value={formatPrice(net)} hint={`${items.length} ta smena`} />
        <Stat label="Kamomadli smenalar" value={String(short.length)} hint={short.length ? `jami ${formatNumber(short.reduce((a, s) => a + Math.abs(s.difference ?? 0), 0))} soʻm` : "kamomad yoʻq"} tone={short.length ? "bad" : undefined} />
        <Stat label="Hisobga oʻtkazilmagan farq" value={String(unposted)} hint="smena ochib, tuzating yoki oʻtkazing" tone={unposted ? "warn" : undefined} />
      </div>
      <Card>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !items.length ? (
          <Empty>Hali smena ochilmagan</Empty>
        ) : (
          <>
            <ul className="flex flex-col gap-2">
              {items.map((s) => {
                const d = s.difference ?? 0;
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => setOpenId(s.id)}
                      className="neu-inset group flex w-full cursor-pointer flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl px-4 py-3 text-left transition-colors hover:bg-raised"
                    >
                      <span className={cn("grid size-11 shrink-0 place-items-center rounded-full text-[15px] font-semibold", s.status === "open" ? "bg-ok/15 text-ok" : "bg-sunken text-muted")}>
                        {(s.cashier ?? "?").trim().charAt(0).toUpperCase()}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-2 text-[15px] font-medium">
                          <span className="text-price">#{s.number}</span> {s.cashier}
                          {s.status === "open" && <Badge tone="ok">ochiq</Badge>}
                        </span>
                        <span className="block text-[12.5px] text-muted">
                          {formatDateTime(s.openedAt)} — {s.closedAt ? formatDateTime(s.closedAt) : "hozirgacha"}
                          {duration(s) && ` · ${duration(s)}`}
                        </span>
                      </span>
                      <span className="text-right">
                        <span className="text-price block text-[16px] font-semibold">{formatPrice(s.salesNet ?? 0)}</span>
                        <span className="block text-[12px] text-muted">
                          {s.countedCash !== null ? `sanaldi ${formatNumber(s.countedCash)}` : s.expectedCash !== null ? `kutilgan ${formatNumber(s.expectedCash)}` : "sof savdo"}
                        </span>
                      </span>
                      <span className="w-28 text-right">
                        {s.status === "open" ? (
                          <span className="text-[12px] text-muted">—</span>
                        ) : d ? (
                          <Badge tone={d < 0 ? "bad" : "ok"}>
                            {d > 0 ? "+" : "−"}
                            {formatNumber(Math.abs(d))}
                          </Badge>
                        ) : (
                          <Badge tone="ok">mos</Badge>
                        )}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
            <Pager page={page} size={30} total={list.data?.total ?? 0} onPage={setPage} />
          </>
        )}
      </Card>
      {openId && <ShiftDetail key={openId} id={openId} onClose={() => setOpenId(null)} />}
    </>
  );
}

function duration(s: Shift) {
  const end = s.closedAt ? new Date(s.closedAt).getTime() : null;
  if (!end) return "";
  const m = Math.round((end - new Date(s.openedAt).getTime()) / 60000);
  if (m <= 0) return "";
  const days = Math.floor(m / 1440);
  const h = Math.floor((m % 1440) / 60);
  return days ? `${days} kun ${h} soat` : h ? `${h} soat ${m % 60} daq` : `${m} daq`;
}

type PrintJob = { kind: "summary" | "full" | "products" } | { kind: "sale"; sale: Sale } | { kind: "all" } | null;

function ShiftDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { settings, can } = useSession();
  const finance = can("reports");
  const shift = useData(() => api.get<Shift>(`/api/shifts/${id}`), [id]);
  const sales = useData(async () => {
    const items: Sale[] = [];
    for (let page = 1; ; page++) {
      const batch = await api.get<Paged<Sale>>("/api/sales", { shiftId: id, page, size: 500, lines: true });
      items.push(...batch.items);
      if (items.length >= batch.total) {
        if (new Set(items.map(item => item.id)).size !== batch.total || items.length !== batch.total) {
          throw new Error("Cheklar yangilandi. Smenani qayta oching.");
        }
        return { total: batch.total, items };
      }
      if (!batch.items.length) throw new Error("Barcha cheklar yuklanmadi. Smenani qayta oching.");
    }
  }, [id]);
  const [tab, setTab] = useState<"products" | "receipts">("products");
  const [job, setJob] = useState<PrintJob>(null);
  const [open, setOpen] = useState<number | null>(null);
  const s = shift.data;
  const products = (s?.report?.products ?? []).filter((p) => p.netQty || p.returnedQty);
  const width = settings?.pos.receiptWidth ?? 80;

  const [pending, setPending] = useState<"print" | "pdf" | null>(null);
  const [notice, setNotice] = useState("");
  const [failure, setFailure] = useState("");
  const print = (next: PrintJob) => {
    setNotice("");
    setFailure("");
    setJob(next);
  };
  const title = job?.kind === "all" ? "Barcha cheklar" : job?.kind === "products" ? "Tovarlar roʻyxati" :
    job?.kind === "full" ? "Toʻliq hisobot" : job?.kind === "sale" ? "Chek " + job.sale.number :
    s?.status === "closed" ? "Z-hisobot" : "X-hisobot";
  const output = async (action: "print" | "pdf") => {
    if (pending || !s || !job) return;
    setPending(action);
    setNotice("");
    setFailure("");
    try {
      if (action === "pdf") {
        const saved = await savePdf("Smena-" + s.number + "-" + title);
        if (saved && desktop()?.savePdf) setNotice("PDF saqlandi");
        if (!saved) setNotice("Saqlash bekor qilindi");
      } else {
        const result = await printPage();
        const message = printError(result);
        if (message) setFailure(message);
        else if (result.printer) setNotice("Printerga yuborildi · " + result.printer);
      }
    } catch {
      setFailure("Faylni saqlab yoki chop etib bo‘lmadi. Printerni va jildni tekshiring.");
    } finally {
      setPending(null);
    }
  };
  const content = !s || !job ? null : job.kind === "sale" ? (
    <SaleReceipt sale={job.sale} settings={settings} copy />
  ) : job.kind === "all" ? (
    <ReceiptsBatch sales={[...(sales.data?.items ?? [])].reverse()} settings={settings} />
  ) : <ShiftReceipt shift={s} settings={settings} mode={job.kind} />;

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={s ? `Smena #${s.number} · ${s.cashier ?? ""}` : "Smena"}
      footer={
        s && (
          <>
            <span className="mr-auto self-center text-[12px] text-muted">Oldindan ko‘rish</span>
            <Button variant="soft" onClick={() => print({ kind: "summary" })}>
              <Printer /> {s.status === "closed" ? "Z-hisobot" : "X-hisobot"}
            </Button>
            <Button variant="soft" onClick={() => print({ kind: "full" })}>
              <ScrollText /> Toʻliq hisobot
            </Button>
            <Button variant="soft" onClick={() => print({ kind: "products" })} disabled={!products.length}>
              <ListOrdered /> Tovarlar roʻyxati
            </Button>
            <Button onClick={() => print({ kind: "all" })} disabled={!sales.data?.items.length}>
              <ReceiptText /> Barcha cheklar ({sales.data?.items.length ?? 0})
            </Button>
          </>
        )
      }
    >
      <ErrorNote message={shift.error || sales.error} />
      {!s ? (
        <Loading />
      ) : (
        <>
          <p className="mb-4 text-[14px] text-muted">
            {formatDateTime(s.openedAt)} — {s.closedAt ? formatDateTime(s.closedAt) : "hozirgacha (ochiq)"}
            {s.note && ` · ${s.note}`}
          </p>
          <ShiftSummary shift={s} />
          {finance && s.status === "closed" && !s.differencePosted && <Recount shift={s} onDone={shift.reload} />}
          {finance && s.status === "closed" && !!s.difference && <DifferencePost shift={s} onDone={shift.reload} />}
          <Segmented
            className="mt-5 mb-3"
            label="Boʻlim"
            value={tab}
            onChange={setTab}
            options={[
              { value: "products", label: `Sotilgan tovarlar (${products.length})` },
              { value: "receipts", label: `Cheklar (${sales.data?.total ?? 0})` },
            ]}
          />
          {tab === "products" ? (
            products.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Tovar</Th>
                    <Th right>Sotildi</Th>
                    <Th right>Qaytdi</Th>
                    <Th right>Sof miqdor</Th>
                    <Th right>Summa</Th>
                    {finance && <Th right>Foyda</Th>}
                  </tr>
                </thead>
                <tbody>
                  {products.map((p) => (
                    <tr key={`${p.productId}-${p.unit}`}>
                      <Td className="font-medium">{p.name}</Td>
                      <Td right>
                        {formatNumber(p.qty)} {p.unit}
                      </Td>
                      <Td right className={p.returnedQty ? "text-sale" : "text-muted"}>
                        {p.returnedQty ? `${formatNumber(p.returnedQty)} ${p.unit}` : "—"}
                      </Td>
                      <Td right className="font-medium">
                        {formatNumber(p.netQty)} {p.unit}
                      </Td>
                      <Td right>{formatNumber(p.net)}</Td>
                      {finance && <Td right className={(p.profit ?? 0) < 0 ? "text-sale" : "text-muted"}>{p.profit === null ? "—" : formatNumber(p.profit)}</Td>}
                    </tr>
                  ))}
                  <tr>
                    <Td className="font-semibold">Jami</Td>
                    <Td />
                    <Td />
                    <Td />
                    <Td right className="font-semibold">
                      {formatNumber(products.reduce((a, p) => a + p.net, 0))}
                    </Td>
                    {finance && <Td right className="font-semibold">{formatNumber(products.reduce((a, p) => a + (p.profit ?? 0), 0))}</Td>}
                  </tr>
                </tbody>
              </Table>
            ) : (
              <Empty>Bu smenada tovar sotilmagan</Empty>
            )
          ) : sales.loading && !sales.data ? (
            <Loading />
          ) : sales.data?.items.length ? (
            <ul className="flex flex-col gap-1.5">
              {sales.data.items.map((x) => (
                <li key={x.id} className="neu-inset rounded-2xl">
                  <div className="flex flex-wrap items-center gap-3 px-4 py-2.5">
                    <button type="button" onClick={() => setOpen(open === x.id ? null : x.id)} className="flex min-w-0 flex-1 cursor-pointer items-center gap-3 text-left" aria-expanded={open === x.id}>
                      <ChevronDown className={cn("size-4 shrink-0 text-muted transition-transform", open === x.id && "rotate-180")} />
                      <span className="text-price font-medium">№ {x.number}</span>
                      <span className="text-[13px] text-muted">{formatTime(x.createdAt)}</span>
                      <span className="min-w-0 truncate text-[13px]">
                        {x.customer ? `${x.customer} · ` : ""}
                        {paymentSummary(x)}
                      </span>
                      {x.status !== "completed" && <Badge tone="bad">{receiptStatus(x)}</Badge>}
                    </button>
                    <span className="text-price text-[15px] font-medium">
                      {formatPrice(x.total)}
                      {x.returnedTotal > 0 && <span className="ml-1 text-[12px] text-sale">−{formatNumber(x.returnedTotal)}</span>}
                    </span>
                    <Button variant="ghost" onClick={() => print({ kind: "sale", sale: x })} aria-label={`${x.number} chekni chop etish`}>
                      <Printer /> Chek
                    </Button>
                  </div>
                  {open === x.id && (
                    <div className="border-t border-line px-4 py-3 text-[13px]">
                      {x.lines.map((l) => (
                        <div key={l.id} className="flex justify-between gap-3 py-0.5">
                          <span>
                            {l.name}{" "}
                            <span className="text-muted">
                              · {l.qty} {l.unitName} × {formatNumber(l.price)}
                            </span>
                          </span>
                          <span className="text-price">{formatNumber(l.total)}</span>
                        </div>
                      ))}
                      {x.discount > 0 && <p className="mt-1 text-muted">Chegirma: −{formatNumber(x.discount)}</p>}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <Empty>Chek yoʻq</Empty>
          )}
          {job && (
            <Modal open onClose={() => setJob(null)} title={title + " · Smena #" + s.number} busy={!!pending}
              footer={<>
                {failure && <div className="w-full"><ErrorNote message={failure} /></div>}
                {notice && <p className="w-full text-sm text-ok" role="status">{notice}</p>}
                <Button variant="soft" disabled={!!pending} onClick={() => setJob(null)}>Orqaga</Button>
                <Button variant="soft" disabled={!!pending} busy={pending === "pdf"} onClick={() => output("pdf")}><FileDown /> PDF</Button>
                <Button busy={pending === "print"} disabled={!!pending} onClick={() => output("print")}><Printer /> Chop etish</Button>
              </>}>
              <div className="rounded-2xl bg-sunken p-4">
                <div className="mx-auto max-w-full bg-white p-3 font-mono text-xs leading-snug wrap-anywhere text-black" style={{width: width + "mm"}}>{content}</div>
              </div>
              <PrintArea width={width}>{content}</PrintArea>
            </Modal>
          )}
        </>
      )}
    </Modal>
  );
}

/** Yopishda sanalgan summa noto'g'ri (masalan, kiritilmay 0) yozilgan bo'lsa — farq buxgalteriyaga o'tmaguncha tuzatish. */
function Recount({ shift, onDone }: { shift: Shift; onDone: () => void }) {
  const [edit, setEdit] = useState(false);
  const [value, setValue] = useState(shift.countedCash ?? 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const expected = shift.expectedCash ?? 0;
  const suspicious = shift.countedCash === 0 && expected > 0;
  if (!edit)
    return (
      <div className={cn("mt-3 flex flex-wrap items-center gap-3 rounded-2xl px-4 py-3 text-[13px]", suspicious ? "bg-warn/10" : "bg-sunken")}>
        <span className="flex-1">{suspicious ? "Sanalgan summa 0 deb yozilgan — ehtimol yopishda kiritilmagan. Toʻgʻri summani kiriting." : "Sanalgan summa notoʻgʻri kiritilgan boʻlsa — tuzatish mumkin."}</span>
        <Button variant="soft" onClick={() => setEdit(true)}>
          Sanalganni tuzatish
        </Button>
      </div>
    );
  return (
    <div className="mt-3 flex flex-wrap items-end gap-3 rounded-2xl bg-sunken px-4 py-3 text-[13px]">
      <label className="flex min-w-56 flex-1 flex-col gap-1">
        <span className="text-muted">Kassada sanalgan naqd pul</span>
        <MoneyInput autoFocus value={value} onValue={setValue} />
      </label>
      <Button variant="ghost" onClick={() => setValue(expected)}>
        Hisobdagidek: {formatNumber(expected)}
      </Button>
      <Button
        busy={busy}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            await api.post(`/api/shifts/${shift.id}/recount`, { countedCash: value });
            setEdit(false);
            onDone();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        Saqlash
      </Button>
      <ErrorNote message={error} />
    </div>
  );
}

/** Smena kamomadi/ortiqchasini buxgalteriyaga o'tkazish: shundan keyin tizimdagi naqd pul sanalganiga teng bo'ladi. */
function DifferencePost({ shift, onDone }: { shift: Shift; onDone: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const diff = shift.difference ?? 0;
  if (shift.differencePosted)
    return <p className="mt-3 text-[13px] text-muted">Smena farqi ({formatPrice(diff)}) buxgalteriyaga oʻtkazilgan.</p>;
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 rounded-2xl bg-sunken px-4 py-3 text-[13px]">
      <span className="flex-1">
        {diff < 0 ? "Kamomad" : "Ortiqcha"} <b>{formatPrice(Math.abs(diff))}</b> hali hisobga oʻtkazilmagan — kassadagi qoldiq tizimda {diff < 0 ? "koʻproq" : "kamroq"} koʻrinadi.
      </span>
      <Button
        variant="soft"
        disabled={busy}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            await api.post(`/api/shifts/${shift.id}/post-difference`, {});
            onDone();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        {diff < 0 ? "Kamomadni xarajatga oʻtkazish" : "Ortiqchani daromadga oʻtkazish"}
      </Button>
      <ErrorNote message={error} />
    </div>
  );
}
