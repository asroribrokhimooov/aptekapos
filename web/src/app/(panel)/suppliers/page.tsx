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

type Detail = Supplier & { history: { date: string; type: "purchase" | "payment"; label: string; amount: number; method?: string }[] };

export default function SuppliersPage() {
  const { can } = useSession();
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [debt, setDebt] = useState(false);
  const [edit, setEdit] = useState<Supplier | "new" | null>(null);
  const [openId, setOpenId] = useState<number | null>(null);
  const list = useData(() => api.get<Supplier[]>("/api/suppliers", { q: dq, debt }), [dq, debt]);
  const total = list.data?.reduce((a, s) => a + Math.max(0, s.debt), 0) ?? 0;

  return (
    <>
      <PageHeader
        title="Yetkazib beruvchilar"
        description="Distributorlar, ular oldidagi qarz va toʻlovlar tarixi"
        actions={
          <>
            <DocActions
              disabled={!list.data?.length}
              build={() =>
                list.data && {
                  title: "Yetkazib beruvchilar",
                  filename: "yetkazib-beruvchilar",
                  subtitle: `${debt ? "Qarzi borlar · " : ""}Holat: ${new Date().toLocaleDateString("ru-RU")}`,
                  stats: [
                    { label: "Yetkazib beruvchilar", value: list.data.length, kind: "int" },
                    { label: "Biz qarzmiz (jami)", value: total },
                  ],
                  tables: [
                    {
                      title: "Roʻyxat",
                      columns: [{ name: "Nomi" }, { name: "Telefon" }, { name: "STIR" }, { name: "Manzil" }, { name: "Qarzimiz", kind: "money" }],
                      rows: list.data.map((x) => [x.name + (x.isActive ? "" : " (nofaol)"), x.phone, x.inn, x.address, x.debt]),
                      totals: ["Jami", null, null, null, list.data.reduce((a, x) => a + x.debt, 0)],
                    },
                  ],
                }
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
        <Stat label="Yetkazib beruvchilar" value={list.data?.length ?? "—"} />
      </div>
      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Nom, telefon yoki STIR" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nom, telefon yoki STIR" className="pl-11" />
          </div>
          <Segmented
            label="Filtr"
            value={debt ? "debt" : "all"}
            onChange={(v) => setDebt(v === "debt")}
            options={[
              { value: "all", label: "Hammasi" },
              { value: "debt", label: "Qarzi borlar" },
            ]}
          />
        </div>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.length ? (
          <Empty>Yetkazib beruvchi yoʻq</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Nomi</Th>
                <Th>Telefon</Th>
                <Th>STIR</Th>
                <Th right>Qarzimiz</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((s) => (
                <tr key={s.id} onClick={() => setOpenId(s.id)} className="cursor-pointer hover:bg-sunken/60">
                  <Td className="font-medium">
                    <button type="button" className="row-action">{s.name}</button> {!s.isActive && <Badge>nofaol</Badge>}
                  </Td>
                  <Td className="text-muted">{s.phone || "—"}</Td>
                  <Td className="text-muted">{s.inn || "—"}</Td>
                  <Td right className={s.debt > 0 ? "text-warn" : s.debt < 0 ? "text-ok" : "text-muted"}>
                    {formatPrice(s.debt)}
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
                    { label: "Qarzimiz", value: data.debt },
                    { label: "Telefon", value: data.phone || "—", kind: "text" },
                    { label: "STIR", value: data.inn || "—", kind: "text" },
                    { label: "Manzil", value: data.address || "—", kind: "text" },
                  ],
                  tables: [
                    {
                      title: "Kirim va toʻlovlar tarixi",
                      columns: [{ name: "Sana", kind: "date" }, { name: "Amal" }, { name: "Usul" }, { name: "Summa", kind: "money" }],
                      rows: data.history.map((h) => [h.date, h.label, h.method ? (methodLabel[h.method] ?? h.method) : "", h.amount]),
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
            <Stat label="Qarzimiz" value={formatPrice(data.debt)} tone={data.debt > 0 ? "warn" : undefined} />
            <Stat label="Telefon" value={<span className="text-[16px]">{data.phone || "—"}</span>} />
            <Stat label="STIR" value={<span className="text-[16px]">{data.inn || "—"}</span>} />
          </div>
          {data.address && <p className="mt-3 text-[13px] text-muted">{data.address}</p>}
          <p className="mt-5 mb-2 text-[13px] font-medium text-muted">Tarix</p>
          {data.history.length === 0 ? (
            <Empty>Hali kirim yoki toʻlov yoʻq</Empty>
          ) : (
            <ul className="flex flex-col gap-1">
              {data.history.map((h, i) => (
                <li key={i} className="flex items-center justify-between gap-3 rounded-xl px-3 py-2 text-[14px] hover:bg-sunken/60">
                  <span className="min-w-0">
                    <span className="block truncate">{h.label}</span>
                    <span className="text-[12px] text-muted">
                      {formatDateTime(h.date)}
                      {h.method && ` · ${methodLabel[h.method] ?? h.method}`}
                    </span>
                  </span>
                  {h.type === "purchase" ? <Money value={h.amount} className="text-warn" /> : <Money value={h.amount} />}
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
  return (
    <Modal
      open
      onClose={onClose}
      title={supplier ? "Tahrirlash" : "Yangi yetkazib beruvchi"}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button
            disabled={!f.name.trim()}
            onClick={async () => {
              try {
                if (supplier) await api.patch(`/api/suppliers/${supplier.id}`, f);
                else await api.post("/api/suppliers", f);
                toast("Saqlandi");
                onSaved();
              } catch (e) {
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
