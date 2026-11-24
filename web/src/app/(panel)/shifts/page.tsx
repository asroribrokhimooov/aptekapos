"use client";

import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { ChevronDown, ListOrdered, Printer, ReceiptText, ScrollText } from "lucide-react";
import { api, type Paged, type Sale, type Shift } from "@/lib/api";
import { printPage } from "@/lib/print";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, formatDateTime, formatNumber, formatPrice, formatTime } from "@/lib/utils";
import { Badge, Button, Card, Empty, ErrorNote, Loading, Modal, PageHeader, Pager, Segmented, Table, Td, Th } from "@/components/ui";
import { ShiftSummary } from "@/components/sale-tools";
import { PrintArea, ReceiptsBatch, SaleReceipt, ShiftReceipt, paymentSummary } from "@/components/receipt";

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

  return (
    <>
      <PageHeader title="Smenalar" description="Har bir smena alohida saqlanadi: unda nima sotilgani, cheklar, kassadagi pul. Hisobot va cheklarni qayta chop etish mumkin" />
      <Card>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.items.length ? (
          <Empty>Hali smena ochilmagan</Empty>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>№</Th>
                  <Th>Kassir</Th>
                  <Th>Ochildi</Th>
                  <Th>Yopildi</Th>
                  <Th right>Sof savdo</Th>
                  <Th right>Kutilgan naqd</Th>
                  <Th right>Sanaldi</Th>
                  <Th right>Farq</Th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((s) => (
                  <tr key={s.id} onClick={() => setOpenId(s.id)} className="cursor-pointer hover:bg-sunken/60">
                    <Td className="text-price font-medium">#{s.number}</Td>
                    <Td>{s.cashier}</Td>
                    <Td className="whitespace-nowrap text-muted">{formatDateTime(s.openedAt)}</Td>
                    <Td className="whitespace-nowrap text-muted">{s.status === "open" ? <Badge tone="ok">ochiq</Badge> : formatDateTime(s.closedAt)}</Td>
                    <Td right>{formatNumber(s.salesNet)}</Td>
                    <Td right>{s.expectedCash !== null ? formatNumber(s.expectedCash) : "—"}</Td>
                    <Td right>{s.countedCash !== null ? formatNumber(s.countedCash) : "—"}</Td>
                    <Td right className={cn(s.difference && s.difference < 0 && "text-sale", s.difference && s.difference > 0 && "text-ok")}>
                      {s.difference ? `${s.difference > 0 ? "+" : ""}${formatNumber(s.difference)}` : "—"}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager page={page} size={30} total={list.data.total} onPage={setPage} />
          </>
        )}
      </Card>
      {openId && <ShiftDetail key={openId} id={openId} onClose={() => setOpenId(null)} />}
    </>
  );
}

type PrintJob = { kind: "summary" | "full" | "products" } | { kind: "sale"; sale: Sale } | { kind: "all" } | null;

function ShiftDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { settings, can } = useSession();
  const finance = can("reports");
  const shift = useData(() => api.get<Shift>(`/api/shifts/${id}`), [id]);
  const sales = useData(() => api.get<Paged<Sale>>("/api/sales", { shiftId: id, size: 500, lines: true }), [id]);
  const [tab, setTab] = useState<"products" | "receipts">("products");
  const [job, setJob] = useState<PrintJob>(null);
  const [open, setOpen] = useState<number | null>(null);
  const s = shift.data;
  const products = (s?.report?.products ?? []).filter((p) => p.netQty || p.returnedQty);
  const width = settings?.pos.receiptWidth ?? 80;

  const print = (next: PrintJob) => {
    setJob(next);
    window.setTimeout(printPage, 200);
  };

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={s ? `Smena #${s.number} · ${s.cashier ?? ""}` : "Smena"}
      footer={
        s && (
          <>
            <span className="mr-auto self-center text-[12px] text-muted">Chop etish (fiskal emas):</span>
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
      <ErrorNote message={shift.error} />
      {!s ? (
        <Loading />
      ) : (
        <>
          <p className="mb-4 text-[14px] text-muted">
            {formatDateTime(s.openedAt)} — {s.closedAt ? formatDateTime(s.closedAt) : "hozirgacha (ochiq)"}
            {s.note && ` · ${s.note}`}
          </p>
          <ShiftSummary shift={s} />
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
                      {x.status !== "completed" && <Badge tone="bad">{x.status === "void" ? "bekor" : "qaytarilgan"}</Badge>}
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
          <PrintArea width={width}>
            {!job || job.kind === "summary" || job.kind === "full" || job.kind === "products" ? (
              <ShiftReceipt shift={s} settings={settings} mode={job && job.kind !== "summary" ? job.kind : "summary"} />
            ) : job.kind === "sale" ? (
              <SaleReceipt sale={job.sale} settings={settings} copy />
            ) : (
              <ReceiptsBatch sales={[...(sales.data?.items ?? [])].reverse()} settings={settings} />
            )}
          </PrintArea>
        </>
      )}
    </Modal>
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
