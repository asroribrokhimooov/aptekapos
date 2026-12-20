"use client";

import { useState } from "react";
import { Plus, Search, Wallet } from "lucide-react";
import { api, type Supplier } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { formatDateTime, formatPrice, methodLabel } from "@/lib/utils";
import { DocActions } from "@/components/doc-print";
import { Badge, Button, Card, Empty, ErrorNote, Field, Input, Loading, Modal, Money, MoneyInput, PageHeader, Segmented, Stat, Table, Td, Textarea, Th, Toggle, useToast } from "@/components/ui";
import { PaymentModal } from "@/components/party";

type EntryType = "purchase" | "cancel" | "return" | "payment" | "opening";
type Detail = Supplier & {
  history: { date: string; type: EntryType; label: string; amount: number; method?: string; balance: number }[];
  totals: Record<EntryType, number>;
  difference: number;
};
const balanceLabel = (amount: number) => amount < 0 ? "Bo‘nak" : amount > 0 ? "Qarzimiz" : "Hisob yopiq";

export default function SuppliersPage() {
  const { can } = useSession();
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [filter, setFilter] = useState<"all" | "debt" | "advance" | "active">("all");
  const [edit, setEdit] = useState<Supplier | "new" | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const list = useData(() => api.get<Supplier[]>("/api/suppliers", { q: dq }), [dq]);
  const visible = list.data?.filter(s => filter === "debt" ? s.debt > 0 : filter === "advance" ? s.debt < 0 : filter === "active" ? s.isActive : true) ?? [];
  const total = visible.reduce((a, s) => a + Math.max(0, s.debt), 0);
  const prepaid = visible.reduce((a, s) => a + Math.max(0, -s.debt), 0);

  return (
    <>
      <PageHeader
        title="Yetkazib beruvchilar"
        description="Distributorlar, ular oldidagi qarz va toʻlovlar tarixi"
        actions={
          <>
            <DocActions
              disabled={!visible.length}
              build={() =>
                visible.length > 0 ? {
                  title: "Yetkazib beruvchilar",
                  filename: "yetkazib-beruvchilar",
                  subtitle: `Holat · ${new Date().toLocaleDateString("ru-RU")}`,
                  stats: [
                    { label: "Yetkazib beruvchilar", value: visible.length, kind: "int" },
                    { label: "Biz qarzmiz (jami)", value: total },
                    { label: "Berilgan bo‘naklar", value: prepaid },
                  ],
                  tables: [
                    {
                      title: "Roʻyxat",
                      columns: [{ name: "Nomi" }, { name: "Telefon" }, { name: "STIR" }, { name: "Manzil" }, { name: "Qarzimiz", kind: "money" }, { name: "Bo‘nak", kind: "money" }],
                      rows: visible.map((x) => [x.name + (x.isActive ? "" : " (nofaol)"), x.phone, x.inn, x.address, Math.max(0, x.debt), Math.max(0, -x.debt)]),
                      totals: ["Jami", null, null, null, total, prepaid],
                    },
                  ],
                } : null
              }
            />
            <Button onClick={() => setEdit("new")}>
              <Plus /> Qoʻshish
            </Button>
          </>
        }
      />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Biz qarzmiz (jami)" value={formatPrice(total)} tone={total ? "warn" : undefined} />
        <Stat label="Berilgan bo‘nak" value={formatPrice(prepaid)} tone={prepaid ? "ok" : undefined} />
        <Stat label="Yetkazib beruvchilar" value={list.data ? visible.length : "—"} />
      </div>
      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Nom, telefon yoki STIR" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nom, telefon yoki STIR" className="pl-11" />
          </div>
          <Segmented
            label="Filtr"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "Hammasi" },
              { value: "active", label: "Faol" },
              { value: "debt", label: "Biz qarzmiz" },
              { value: "advance", label: "Bo‘nak" },
            ]}
          />
        </div>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !visible.length ? (
          <Empty>Yetkazib beruvchi yoʻq</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Nomi</Th>
                <Th>Telefon</Th>
                <Th>STIR</Th>
                <Th right>Qarz yoki bo‘nak</Th>
              </tr>
            </thead>
            <tbody>
              {visible.map((s) => (
                <tr key={s.id} onClick={() => setOpenId(s.id)} className="cursor-pointer hover:bg-sunken/60">
                  <Td className="font-medium">
                    <button type="button" className="row-action">{s.name}</button> {!s.isActive && <Badge>nofaol</Badge>}
                  </Td>
                  <Td className="text-muted">{s.phone || "—"}</Td>
                  <Td className="text-muted">{s.inn || "—"}</Td>
                  <Td right className={s.debt > 0 ? "text-warn" : s.debt < 0 ? "text-ok" : "text-muted"}>
                    {balanceLabel(s.debt)} · {formatPrice(Math.abs(s.debt))}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {edit && (
        <SupplierForm
          supplier={edit === "new" ? null : edit}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            list.reload();
          }}
        />
      )}
      {openId && <SupplierDetail id={openId} canPay={can("cash")} onClose={() => setOpenId(null)} onEdit={(s) => (setOpenId(null), setEdit(s))} onChanged={list.reload} />}
    </>
  );
}

function SupplierDetail({ id, canPay, onClose, onEdit, onChanged }: { id: number; canPay: boolean; onClose: () => void; onEdit: (s: Supplier) => void; onChanged: () => void }) {
  const { data, error, reload } = useData(() => api.get<Detail>(`/api/suppliers/${id}`), [id]);
  const [pay, setPay] = useState(false);
  const [term, setTerm] = useState("");
  const events = data?.history.filter(row => row.label.toLowerCase().includes(term.trim().toLowerCase())) ?? [];
  return (
    <Modal
      open
      onClose={onClose}
      wide
      title={data?.name ?? "Yetkazib beruvchi"}
      footer={
        data && (
          <>
            <span className="mr-auto flex gap-2">
              <DocActions
                build={() => ({
                  title: `Yetkazib beruvchi: ${data.name}`,
                  filename: `yetkazib-beruvchi-${data.id}`,
                  statsTitle: "Maʼlumot",
                  stats: [
                    { label: balanceLabel(data.debt), value: Math.abs(data.debt) },
                    { label: "Boshlang‘ich qarz", value: data.totals.opening },
                    { label: "Sof kirim", value: data.totals.purchase + data.totals.cancel },
                    { label: "To‘langan", value: -data.totals.payment },
                    { label: "Qaytarilgan", value: -data.totals.return },
                    { label: "Tafovut", value: data.difference },
                    { label: "Telefon", value: data.phone || "—", kind: "text" },
                    { label: "STIR", value: data.inn || "—", kind: "text" },
                    { label: "Manzil", value: data.address || "—", kind: "text" },
                  ],
                  tables: [
                    {
                      title: "Kirim va toʻlovlar tarixi",
                      columns: [{ name: "Sana", kind: "date" }, { name: "Amal" }, { name: "Usul" }, { name: "Summa", kind: "money" }, { name: "Qoldiq", kind: "money" }],
                      rows: data.history.map((h) => [h.date, h.label, h.method ? (methodLabel[h.method] ?? h.method) : "", h.amount, h.balance]),
                    },
                  ],
                })}
              />
            </span>
            <Button variant="soft" onClick={() => onEdit(data)}>
              Tahrirlash
            </Button>
            {canPay && (
              <Button onClick={() => setPay(true)}>
                <Wallet /> Toʻlov qilish
              </Button>
            )}
          </>
        )
      }
    >
      <ErrorNote message={error} />
      {!data ? (
        <Loading />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <Stat label={balanceLabel(data.debt)} value={formatPrice(Math.abs(data.debt))} tone={data.debt > 0 ? "warn" : undefined} />
            <Stat label="Telefon" value={<span className="text-[16px]">{data.phone || "—"}</span>} />
            <Stat label="STIR" value={<span className="text-[16px]">{data.inn || "—"}</span>} />
          </div>
          {data.address && <p className="mt-3 text-[13px] text-muted">{data.address}</p>}
          {data.note && <p className="mt-2 text-sm wrap-anywhere">{data.note}</p>}
          <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Boshlang‘ich qarz" value={formatPrice(data.totals.opening)} />
            <Stat label="Sof kirim" value={formatPrice(data.totals.purchase + data.totals.cancel)} hint="Bekor qilinganlar ayrilgan" />
            <Stat label="To‘langan" value={formatPrice(-data.totals.payment)} />
            <Stat label="Qaytarilgan" value={formatPrice(-data.totals.return)} />
          </div>
          <p className={data.difference ? "mt-4 text-sm text-sale" : "mt-4 text-sm text-ok"} role="status">
            {data.difference ? `Tarix va hisob tafovuti ${formatPrice(data.difference)}. Hujjatlarni tekshiring.` : "Qoldiq va amallar tarixi mos."}
          </p>
          <div className="mt-5 mb-3 flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-base font-semibold">Hisob tarixi · {events.length}</h3>
            <Input className="sm:max-w-72" value={term} onChange={e => setTerm(e.target.value)} aria-label="Tarixdan izlash" placeholder="Hujjat yoki izoh…" />
          </div>
          {events.length === 0 ? (
            <Empty>Hali kirim yoki toʻlov yoʻq</Empty>
          ) : (
            <ul className="flex flex-col gap-1">
              {events.map((h, i) => (
                <li key={i} className="flex items-center justify-between gap-3 rounded-xl px-3 py-2 text-[14px] hover:bg-sunken/60">
                  <span className="min-w-0">
                    <span className="block wrap-anywhere">{h.label}</span>
                    <span className="text-[12px] text-muted">
                      {formatDateTime(h.date)}
                      {h.method && ` · ${methodLabel[h.method] ?? h.method}`}
                    </span>
                  </span>
                  <span className="text-right">
                    <Money value={h.amount} className={h.amount > 0 ? "text-warn" : "text-ok"} />
                    <span className="mt-1 block text-xs text-muted">{balanceLabel(h.balance)} · {formatPrice(Math.abs(h.balance))}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {pay && data && (
        <PaymentModal
          kind="supplier_payment"
          party={data}
          onClose={() => setPay(false)}
          onDone={() => {
            setPay(false);
            reload();
            onChanged();
          }}
        />
      )}
    </Modal>
  );
}

function SupplierForm({ supplier, onClose, onSaved }: { supplier: Supplier | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({ name: supplier?.name ?? "", phone: supplier?.phone ?? "", inn: supplier?.inn ?? "", address: supplier?.address ?? "", note: supplier?.note ?? "", isActive: supplier?.isActive ?? true, openingDebt: 0 });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title={supplier ? "Tahrirlash" : "Yangi yetkazib beruvchi"}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button
            busy={busy}
            disabled={!f.name.trim()}
            onClick={async () => {
              try {
                setBusy(true);
                if (supplier) await api.patch(`/api/suppliers/${supplier.id}`, f);
                else await api.post("/api/suppliers", f);
                toast("Saqlandi");
                onSaved();
              } catch (e) {
                setBusy(false);
                setError((e as Error).message);
              }
            }}
          >
            Saqlash
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Nomi">
          <Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Telefon">
            <Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          </Field>
          <Field label="STIR (INN)">
            <Input value={f.inn} onChange={(e) => setF({ ...f, inn: e.target.value })} />
          </Field>
        </div>
        <Field label="Manzil">
          <Input value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />
        </Field>
        <Field label="Izoh">
          <Textarea rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
        </Field>
        {!supplier && (
          <Field label="Boshlangʻich qarzimiz (ixtiyoriy)" hint="Tizimga oʻtishdan oldingi qarz">
            <MoneyInput value={f.openingDebt} onValue={(v) => setF({ ...f, openingDebt: v })} />
          </Field>
        )}
        {supplier && <Toggle checked={f.isActive} onChange={(v) => setF({ ...f, isActive: v })} label="Faol" />}
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
