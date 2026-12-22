"use client";
import { SlideConfirm } from "@/components/business-controls";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Ban, FileDown, Printer, RotateCcw, Search } from "lucide-react";
import { api, type Paged, type Sale, type SaleReturn } from "@/lib/api";
import { printError, printPage, savePdf } from "@/lib/print";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { formatDateTime, formatNumber, formatPrice, isoDate, saleStatusLabel } from "@/lib/utils";
import { Badge, Button, Card, DateRange, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, Money, PageHeader, Pager, Segmented, Stat, Table, Td, Th, useToast, type Range } from "@/components/ui";
import { useApproval } from "@/components/pickers";
import { AcquiringSummary, customerFee } from "@/components/acquiring";
import { PrintArea, SaleReceipt, paymentSummary } from "@/components/receipt";
import { ReturnModal } from "@/components/sale-tools";
import { EraGuide, FiscalAttach, fiscalLabel } from "@/components/fiscal";

type SalesOut = Paged<Sale> & { sum: number; returned: number };

const statusTone = { completed: "ok", returned: "bad", partial_return: "warn", void: "bad" } as const;

export default function SalesPage() {
  return (
    <Suspense>
      <SalesContent />
    </Suspense>
  );
}

function SalesContent() {
  const search = useSearchParams();
  const [tab, setTab] = useState<"sales" | "returns">(search.get("tab")==="returns"?"returns":"sales");
  // Bosh sahifadagi "fiskal urilmagan" havolasi: /sales?fiscal=pending — barcha davr bo'yicha
  const [fiscal, setFiscal] = useState(search.get("fiscal") === "pending" ? "pending" : "");
  const [range, setRange] = useState<Range>({ from: isoDate(), to: isoDate() });
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [payment, setPayment] = useState("");
  const [status, setStatus] = useState("");
  const [rx, setRx] = useState(false);
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(tab==="sales"?Number(search.get("item"))||null:null);

  const dates = fiscal ? {} : { from: range.from, to: range.to };
  const params = { ...dates, q: dq, payment, status, fiscal, rx: rx || undefined };
  const sales = useData(() => (tab === "sales" ? api.get<SalesOut>("/api/sales", { ...params, page, size: 50 }) : Promise.resolve(null)), [tab, range.from, range.to, dq, payment, status, fiscal, rx, page]);
  const returns = useData(() => (tab === "returns" ? api.get<SaleReturn[]>("/api/sales/returns", { ...dates, fiscal }) : Promise.resolve(null)), [tab, range.from, range.to, fiscal]);

  return (
    <>
      <PageHeader title="Cheklar" description="Barcha sotuvlar, qaytarishlar va bekor qilingan cheklar" actions={
          tab === "sales" && (
            <div className="flex flex-wrap gap-2">
              <ExportButton path="/api/sales" params={params} />
              <ExportButton path="/api/reports/marking" params={dates} label="Markirovka kodlari" />
            </div>
          )
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          label="Boʻlim"
          value={tab}
          onChange={(v) => {
            setTab(v);
            setPage(1);
          }}
          options={[
            { value: "sales", label: "Sotuvlar" },
            { value: "returns", label: "Qaytarishlar" },
          ]}
        />
        {!fiscal && (
          <DateRange
            value={range}
            onChange={(r) => {
              setRange(r);
              setPage(1);
            }}
          />
        )}
        <Segmented
          label="Fiskal"
          value={fiscal}
          onChange={(v) => {
            setFiscal(v);
            setPage(1);
          }}
          options={[
            { value: "", label: "Hammasi" },
            { value: "pending", label: "ERA'da urilmagan" },
          ]}
        />
        {tab === "sales" && (
          <label className="neu-press flex h-10 cursor-pointer items-center gap-2 rounded-full px-4 text-[13px]">
            <input
              type="checkbox"
              checked={rx}
              onChange={(e) => {
                setRx(e.target.checked);
                setPage(1);
              }}
              className="size-4 accent-[var(--color-brass)]"
            />
            Retseptlar jurnali
          </label>
        )}
      </div>

      {tab === "sales" ? (
        <>
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Cheklar soni" value={formatNumber(sales.data?.total)} />
            <Stat label="Savdo summasi" value={formatPrice(sales.data?.sum)} />
            <Stat label="Qaytarilgan" value={formatPrice(sales.data?.returned)} tone={sales.data?.returned ? "bad" : undefined} />
            <Stat label="Sof" value={formatPrice((sales.data?.sum ?? 0) - (sales.data?.returned ?? 0))} />
          </div>
          <Card>
            <div className="mb-4 flex flex-wrap gap-3">
              <div className="relative min-w-56 flex-1">
                <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
                <Input aria-label="Chek yoki fiskal raqami"
                  value={q}
                  onChange={(e) => {
                    setQ(e.target.value);
                    setPage(1);
                  }}
                  placeholder="Chek yoki fiskal raqami"
                  className="pl-11"
                />
              </div>
              <select value={payment} onChange={(e) => setPayment(e.target.value)} className="neu-inset h-12 rounded-2xl px-4 text-[14px]" aria-label="Toʻlov usuli">
                <option value="">Barcha toʻlovlar</option>
                <option value="cash">Naqd</option>
                <option value="card">Karta</option>
                <option value="transfer">Oʻtkazma</option>
                <option value="credit">Nasiya</option>
              </select>
              <select value={status} onChange={(e) => setStatus(e.target.value)} className="neu-inset h-12 rounded-2xl px-4 text-[14px]" aria-label="Holat">
                <option value="">Barcha holatlar</option>
                {Object.entries(saleStatusLabel).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </div>
            {sales.error && <ErrorNote message={sales.error} />}
            {sales.loading && !sales.data ? (
              <Loading />
            ) : !sales.data?.items.length ? (
              <Empty>Bu davrda chek yoʻq</Empty>
            ) : (
              <>
                {/* Telefonda — kartochkalar */}
                <ul className="-mx-1 flex flex-col gap-2 md:hidden">
                  {sales.data.items.map((s) => (
                    <li key={s.id}>
                      <button type="button" onClick={() => setOpenId(s.id)} className="neu-press flex w-full cursor-pointer flex-col gap-1 rounded-2xl px-4 py-3 text-left">
                        <span className="flex items-center justify-between gap-3">
                          <span className="text-price text-[14.5px] font-medium">№ {s.number}</span>
                          <span className="text-price text-[15px] font-medium">{formatPrice(s.total)}</span>
                        </span>
                        <span className="flex items-center justify-between gap-3 text-[12.5px] text-muted">
                          <span className="min-w-0 truncate">
                            {formatDateTime(s.createdAt)} · {s.cashier}
                            {s.customer ? ` · ${s.customer}` : ""}
                          </span>
                          <Badge tone={statusTone[s.status]}>{saleStatusLabel[s.status]}</Badge>
                        </span>
                        <span className="text-[12.5px]">
                          {paymentSummary(s)}
                          {s.returnedTotal > 0 && <span className="text-sale"> · qaytarilgan {formatNumber(s.returnedTotal)}</span>}
                          {(s.fiscal.status === "pending" || s.fiscal.status === "error") && s.status !== "void" && <span className="text-warn"> · fiskal: {fiscalLabel(s.fiscal)}</span>}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
                <Table className="hidden md:block">
                  <thead>
                    <tr>
                      <Th>Chek</Th>
                      <Th>Vaqt</Th>
                      <Th>Kassir</Th>
                      <Th>Mijoz</Th>
                      <Th>Toʻlov</Th>
                      <Th right>Summa</Th>
                      <Th>Holat</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {sales.data.items.map((s) => (
                      <tr key={s.id} onClick={() => setOpenId(s.id)} className="cursor-pointer hover:bg-sunken/60">
                        <Td className="text-price font-medium"><button type="button" className="row-action">{s.number}</button></Td>
                        <Td className="whitespace-nowrap text-muted">{formatDateTime(s.createdAt)}</Td>
                        <Td>{s.cashier}</Td>
                        <Td>{s.customer ?? <span className="text-muted">—</span>}</Td>
                        <Td className="text-[13px]">{paymentSummary(s)}</Td>
                        <Td right>
                          {formatNumber(s.total)}
                          {s.returnedTotal > 0 && <span className="block text-[12px] text-sale">−{formatNumber(s.returnedTotal)}</span>}
                        </Td>
                        <Td>
                          <Badge tone={statusTone[s.status]}>{saleStatusLabel[s.status]}</Badge>
                          {(s.fiscal.status === "pending" || s.fiscal.status === "error") && s.status !== "void" && <span className="mt-1 block text-[12px] text-warn">fiskal: {fiscalLabel(s.fiscal)}</span>}
                        </Td>
                      </tr>
                    ))}
                  </tbody>
                </Table>
                <Pager page={page} size={50} total={sales.data.total} onPage={setPage} />
              </>
            )}
          </Card>
        </>
      ) : (
        <Card>
          {returns.error && <ErrorNote message={returns.error} />}
          {returns.loading && !returns.data ? (
            <Loading />
          ) : !returns.data?.length ? (
            <Empty>Bu davrda qaytarish yoʻq</Empty>
          ) : (
            <Table>
              <thead>
                <tr>
                  <Th>Raqam</Th>
                  <Th>Vaqt</Th>
                  <Th>Chek</Th>
                  <Th>Tovarlar</Th>
                  <Th>Sabab</Th>
                  <Th>Usul</Th>
                  <Th>Fiskal</Th>
                  <Th right>Summa</Th>
                </tr>
              </thead>
              <tbody>
                {[...returns.data].sort((a,b)=>Number(b.id===Number(search.get("item")))-Number(a.id===Number(search.get("item")))).map((r) => (
                  <tr key={r.id} onClick={() => setOpenId(r.saleId)} className={r.id===Number(search.get("item"))?"cursor-pointer bg-brass/10":"cursor-pointer hover:bg-sunken/60"}>
                    <Td className="text-price">
                      <button type="button" className="row-action">{r.number}</button> {r.isVoid && <Badge tone="bad">bekor</Badge>}
                    </Td>
                    <Td className="whitespace-nowrap text-muted">{formatDateTime(r.createdAt)}</Td>
                    <Td className="text-price">{r.saleNumber}</Td>
                    <Td className="max-w-72 truncate text-[13px]">{r.lines.map((l) => `${l.name} ×${l.qty}`).join(", ")}</Td>
                    <Td className="text-muted">{r.reason || "—"}</Td>
                    <Td>{refundLabel(r)}</Td>
                    <Td className={r.fiscal.status === "pending" || r.fiscal.status === "error" ? "text-warn" : "text-muted"}>{fiscalLabel(r.fiscal)}</Td>
                    <Td right className="text-sale">
                      −{formatNumber(r.total)}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          )}
        </Card>
      )}

      {openId && (
        <SaleDetail
          id={openId}
          onClose={() => setOpenId(null)}
          onChanged={() => {
            sales.reload();
            returns.reload();
          }}
        />
      )}
    </>
  );
}

function SaleDetail({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const { settings, can } = useSession();
  const toast = useToast();
  const approval = useApproval();
  const { data: sale, error, reload } = useData(() => api.get<Sale>(`/api/sales/${id}`), [id]);
  const [returning, setReturning] = useState(false);
  const [voiding, setVoiding] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = () => {
    reload();
    onChanged();
  };

  const voidSale = async () => {
    if (!sale) return;
    setBusy(true);
    try {
      await approval.run((pin) => api.post(`/api/pos/sales/${sale.id}/void`, { reason, method: "cash", approvePin: pin }));
      toast("Chek bekor qilindi");
      setVoiding(false);
      reload();
      onChanged();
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
      wide
      title={sale ? `Chek № ${sale.number}` : "Chek"}
      footer={
        sale && (
          <>
            <Button
              variant="soft"
              onClick={async () => {
                const err = printError(await printPage());
                if (err) toast(err, "bad");
              }}
            >
              <Printer /> Chop etish
            </Button>
            <Button
              variant="soft"
              onClick={async () => {
                if (await savePdf(`chek-${sale.number}`)) toast("Chek PDF qilib saqlandi");
              }}
            >
              <FileDown /> PDF saqlash
            </Button>
            {can("pos") && sale.status !== "void" && sale.status !== "returned" && (
              <>
                <Button variant="soft" onClick={() => setReturning(true)}>
                  <RotateCcw /> Qaytarish
                </Button>
                {sale.status === "completed" && !sale.returnedTotal && (
                  <Button variant="danger" onClick={() => setVoiding(true)}>
                    <Ban /> Bekor qilish
                  </Button>
                )}
              </>
            )}
          </>
        )
      }
    >
      <ErrorNote message={error} />
      {!sale ? (
        <Loading />
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-2 text-[14px] text-muted">
            <Badge tone={statusTone[sale.status]}>{saleStatusLabel[sale.status]}</Badge>
            {formatDateTime(sale.createdAt)} · {sale.cashier}
            {sale.customer && ` · ${sale.customer}`}
            {sale.approvedBy && ` · ruxsat: ${sale.approvedBy}`}
          </div>
          <Table className="mt-4">
            <thead>
              <tr>
                <Th>Tovar</Th>
                <Th right>Miqdor</Th>
                <Th right>Narx</Th>
                <Th right>Chegirma</Th>
                <Th right>Summa</Th>
                {can("reports") && <Th right>Tannarx</Th>}
              </tr>
            </thead>
            <tbody>
              {sale.lines.map((l) => (
                <tr key={l.id}>
                  <Td>
                    {l.name}
                    {l.returnedQty > 0 && <span className="block text-[12px] text-sale">{l.returnedQty} qaytarilgan</span>}
                    {l.markingCodes.length > 0 && <span className="block text-[11.5px] text-muted">markirovka: {l.markingCodes.length} ta</span>}
                  </Td>
                  <Td right>
                    {l.qty} {l.unitName}
                  </Td>
                  <Td right>{formatNumber(l.price)}</Td>
                  <Td right>{l.discount ? formatNumber(l.discount) : "—"}</Td>
                  <Td right>
                    {formatNumber(l.total)}
                    {l.feeShare > 0 && <span className="block text-xs text-muted">shundan komissiya {formatNumber(l.feeShare)}</span>}
                  </Td>
                  {can("reports") && <Td right className="text-muted">{formatNumber(l.cost)}</Td>}
                </tr>
              ))}
            </tbody>
          </Table>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <div className="neu-inset rounded-2xl p-4 text-[14px]">
              <Row k="Tovarlar" v={formatPrice(sale.subtotal - customerFee(sale.acquiring))} />
              {customerFee(sale.acquiring) > 0 && <Row k="Mijoz komissiyasi" v={formatPrice(customerFee(sale.acquiring))} />}
              {sale.discount > 0 && <Row k="Chegirma" v={`−${formatPrice(sale.discount)}`} />}
              <Row k="Jami" v={formatPrice(sale.total)} bold />
              {sale.vatTotal > 0 && <Row k="shu jumladan QQS" v={formatPrice(sale.vatTotal)} />}
              {can("reports") && <Row k={sale.returnedTotal ? "Qaytarishdan keyingi yalpi foyda" : "Yalpi foyda"} v={formatPrice(sale.profit)} />}
              {sale.returnedTotal > 0 && <Row k="Qaytarilgan" v={`−${formatPrice(sale.returnedTotal)}`} />}
            </div>
            <div className="neu-inset rounded-2xl p-4 text-[14px]">
              {sale.paidCash > 0 && <Row k="Naqd" v={formatPrice(sale.paidCash)} />}
              {sale.change > 0 && <Row k={`Berildi ${formatNumber(sale.receivedCash)}, qaytim`} v={formatPrice(sale.change)} />}
              {sale.paidCard > 0 && <Row k="Karta" v={formatPrice(sale.paidCard)} />}
              {sale.paidTransfer > 0 && <Row k="Oʻtkazma" v={formatPrice(sale.paidTransfer)} />}
              {sale.paidCredit > 0 && <Row k="Nasiya" v={formatPrice(sale.paidCredit)} />}
              <Row k="Fiskal (ERA)" v={fiscalLabel(sale.fiscal)} />
              {sale.prescription && <Row k="Retsept" v={[sale.prescription.number && `№ ${sale.prescription.number}`, sale.prescription.vet, sale.prescription.owner && `egasi: ${sale.prescription.owner}`, sale.prescription.animal].filter(Boolean).join(" · ")} />}
              {sale.note && <p className="mt-2 text-[13px] text-muted">{sale.note}</p>}
            </div>
          </div>
          <AcquiringSummary rows={sale.acquiring} receipt />
          {sale.status !== "void" && (
            <div className="mt-4 flex flex-col gap-3">
              {settings?.fiscal.mode === "manual" && (sale.fiscal.status === "pending" || sale.fiscal.status === "error") && <EraGuide sale={sale} />}
              <FiscalAttach<Sale> kind="sale" id={sale.id} fiscal={sale.fiscal} onDone={refresh} />
            </div>
          )}
          {sale.returns && sale.returns.length > 0 && (
            <div className="mt-5">
              <p className="mb-2 text-[13px] font-medium text-muted">Qaytarishlar</p>
              <ul className="flex flex-col gap-1.5">
                {sale.returns.map((r) => (
                  <li key={r.id} className="neu-inset flex flex-col gap-2 rounded-2xl px-4 py-2.5 text-[13px]">
                    <div className="flex items-center justify-between gap-3">
                      <span className="min-w-0">
                        {r.number} · {formatDateTime(r.createdAt)} · {r.lines.map((l) => `${l.name} ×${l.qty}`).join(", ")}
                        {r.reason && <span className="text-muted"> · {r.reason}</span>}
                      </span>
                      <Money value={-r.total} className="text-sale" />
                    </div>
                    {settings?.fiscal.mode === "manual" && (r.fiscal.status === "pending" || r.fiscal.status === "error") && <EraGuide sale={sale} ret={r} />}
                    <FiscalAttach<SaleReturn> kind="return" id={r.id} fiscal={r.fiscal} onDone={refresh} />
                  </li>
                ))}
              </ul>
            </div>
          )}
          <PrintArea width={settings?.pos.receiptWidth ?? 80}>
            <SaleReceipt sale={sale} settings={settings} />
          </PrintArea>
        </>
      )}
      <ReturnModal
        open={returning}
        initial={sale}
        onClose={() => setReturning(false)}
        run={approval.run}
        onDone={() => {
          reload();
          onChanged();
        }}
      />
      <Modal
        open={voiding}
        onClose={() => setVoiding(false)}
        title="Chekni bekor qilish"
        footer={
          <>
            <Button variant="soft" onClick={() => setVoiding(false)}>
              Orqaga
            </Button>
            <SlideConfirm danger label="Bekor qilish" busy={busy} onConfirm={voidSale} />
          </>
        }
      >
        <p className="mb-3 text-[14px] text-muted">Faqat joriy smenadagi chekni bekor qilish mumkin. Tovarlar omborga qaytadi, pul kassadan chiqadi.</p>
        <Field label="Sabab">
          <Input autoFocus value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Masalan: kassir xato urdi" />
        </Field>
      </Modal>
      {approval.modal}
    </Modal>
  );
}

function Row({ k, v, bold }: { k: string; v: React.ReactNode; bold?: boolean }) {
  return (
    <div className={`flex justify-between gap-3 py-0.5 ${bold ? "font-medium" : ""}`}>
      <span className="text-muted">{k}</span>
      <span className="text-price">{v}</span>
    </div>
  );
}

const REFUND_LABELS: Record<string, string> = { cash: "Naqd", card: "Karta", transfer: "Oʻtkazma", credit: "Qarzdan" };

/** Qaytarish qanday bo'lingani: "Naqd 20 000 + Qarzdan 22 000" */
function refundLabel(r: SaleReturn) {
  const parts = (["cash", "card", "transfer", "credit"] as const)
    .map((m) => [m, m === "cash" ? r.paidCash : m === "card" ? r.paidCard : m === "transfer" ? r.paidTransfer : r.paidCredit] as const)
    .filter(([, v]) => v > 0);
  if (parts.length <= 1) return REFUND_LABELS[parts[0]?.[0] ?? r.method] ?? r.method;
  return parts.map(([m, v]) => `${REFUND_LABELS[m]} ${formatNumber(v)}`).join(" + ");
}
