"use client";

import { useState } from "react";
import { Printer } from "lucide-react";
import { api, type Paged, type Sale, type Shift } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, formatDateTime, formatNumber, formatPrice, formatTime } from "@/lib/utils";
import { Badge, Button, Card, Empty, ErrorNote, Loading, Modal, PageHeader, Pager, Table, Td, Th } from "@/components/ui";
import { ShiftSummary } from "@/components/sale-tools";
import { PrintArea, ShiftReceipt, paymentSummary } from "@/components/receipt";

export default function ShiftsPage() {
  const [page, setPage] = useState(1);
  const [openId, setOpenId] = useState<number | null>(null);
  const list = useData(() => api.get<Paged<Shift>>("/api/shifts", { page, size: 30 }), [page]);

  return (
    <>
      <PageHeader title="Smenalar" description="Kassir smenalari, X va Z hisobotlar, kassadagi kamomad va ortiqcha" />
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
      {openId && <ShiftDetail id={openId} onClose={() => setOpenId(null)} />}
    </>
  );
}

function ShiftDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const { settings } = useSession();
  const shift = useData(() => api.get<Shift>(`/api/shifts/${id}`), [id]);
  const sales = useData(() => api.get<Paged<Sale>>("/api/sales", { shiftId: id, size: 500 }), [id]);
  const s = shift.data;
  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={s ? `Smena #${s.number} · ${s.cashier}` : "Smena"}
      footer={
        s && (
          <Button variant="soft" onClick={() => window.print()}>
            <Printer /> {s.status === "closed" ? "Z-hisobot" : "X-hisobot"}
          </Button>
        )
      }
    >
      <ErrorNote message={shift.error} />
      {!s ? (
        <Loading />
      ) : (
        <>
          <p className="mb-4 text-[14px] text-muted">
            {formatDateTime(s.openedAt)} — {s.closedAt ? formatDateTime(s.closedAt) : "hozirgacha"}
            {s.note && ` · ${s.note}`}
          </p>
          <ShiftSummary shift={s} />
          <p className="mt-5 mb-2 text-[13px] font-medium text-muted">Cheklar ({sales.data?.total ?? 0})</p>
          {sales.data?.items.length ? (
            <Table>
              <thead>
                <tr>
                  <Th>Chek</Th>
                  <Th>Vaqt</Th>
                  <Th>Mijoz</Th>
                  <Th>Toʻlov</Th>
                  <Th right>Summa</Th>
                </tr>
              </thead>
              <tbody>
                {sales.data.items.map((x) => (
                  <tr key={x.id}>
                    <Td className="text-price">{x.number}</Td>
                    <Td className="text-muted">{formatTime(x.createdAt)}</Td>
                    <Td>{x.customer ?? "—"}</Td>
                    <Td className="text-[13px]">{paymentSummary(x)}</Td>
                    <Td right>
                      {formatPrice(x.total)}
                      {x.returnedTotal > 0 && <span className="block text-[12px] text-sale">−{formatNumber(x.returnedTotal)}</span>}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
          ) : (
            <Empty>Chek yoʻq</Empty>
          )}
          <PrintArea width={settings?.pos.receiptWidth ?? 80}>
            <ShiftReceipt shift={s} settings={settings} />
          </PrintArea>
        </>
      )}
    </Modal>
  );
}
