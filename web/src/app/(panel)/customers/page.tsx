"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Plus, Search, Wallet } from "lucide-react";
import { api, type Customer, type Paged } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { formatDate, formatDateTime, formatNumber, formatPrice, methodLabel, saleStatusLabel } from "@/lib/utils";
import { DocActions } from "@/components/doc-print";
import { Badge, Button, Card, Empty, ErrorNote, ExportButton, Field, Input, Loading, Modal, Money, MoneyInput, PageHeader, Pager, Segmented, Stat, Table, Td, Textarea, Th, Toggle, useToast } from "@/components/ui";
import { PaymentModal } from "@/components/party";

const ANIMALS = ["qoramol", "qoʻy-echki", "parranda", "it", "mushuk", "ot", "quyon"];

type Detail = Customer & {
  purchasesTotal: number;
  purchasesCount: number;
  sales: { id: number; number: string; createdAt: string; netTotal: number; returnedTotal: number; netCredit: number; status: keyof typeof saleStatusLabel }[];
  debtHistory: { date: string; type: "credit" | "return" | "payment" | "opening" | "writeoff"; label: string; amount: number; method?: string }[];
  favorites: { productId: number; name: string; qty: number; unit: string; last: string; total: number }[];
};

export default function CustomersPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Customers />
    </Suspense>
  );
}

function Customers() {
  const params = useSearchParams();
  const { can } = useSession();
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [filter, setFilter] = useState(params.get("overdue") ? "overdue" : params.get("debt") ? "debt" : "all");
  const [page, setPage] = useState(1);
  const [edit, setEdit] = useState<Customer | "new" | null>(null);
  const [openId, setOpenId] = useState<number | null>(Number(params.get("customer")) || null);
  const list = useData(
    () => api.get<Paged<Customer> & { debtTotal: number }>("/api/customers", { q: dq, debt: filter === "debt", overdue: filter === "overdue", page }),
    [dq, filter, page],
  );

  return (
    <>
      <PageHeader
        title="Mijozlar va nasiya"
        description="Fermerlar, veterinarlar va doimiy xaridorlar: qarz daftari, chegirma, xaridlar tarixi"
        actions={
          <>
            {can("reports") && <ExportButton path="/api/reports/debts" label="Qarzlar Excel" />}
            <DocActions
              disabled={!list.data?.total}
              build={async () => {
                // Hamma sahifalar: filtr va qidiruv bo'yicha to'liq ro'yxat
                const all: Customer[] = [];
                for (let p = 1; p <= 40; p++) {
                  const r = await api.get<Paged<Customer>>("/api/customers", { q: dq, debt: filter === "debt", overdue: filter === "overdue", page: p, size: 500 });
                  all.push(...r.items);
                  if (all.length >= r.total || !r.items.length) break;
                }
                return {
                  title: filter === "all" ? "Mijozlar" : filter === "debt" ? "Qarzdor mijozlar" : "Muddati oʻtgan qarzdorlar",
                  filename: "mijozlar",
                  stats: [
                    { label: "Mijozlar", value: all.length, kind: "int" },
                    { label: "Qarz (jami)", value: all.reduce((a, c) => a + Math.max(0, c.debt), 0) },
                  ],
                  tables: [
                    {
                      title: "Roʻyxat",
                      columns: [{ name: "Ism" }, { name: "Telefon" }, { name: "Manzil" }, { name: "Chegirma", kind: "pct" }, { name: "Qarz kunlari", kind: "int" }, { name: "Qarz", kind: "money" }],
                      rows: all.map((c) => [c.name, c.phone, c.address, c.discountPct || null, c.debt > 0 ? c.debtDays : null, c.debt]),
                      totals: ["Jami", null, null, null, null, all.reduce((a, c) => a + c.debt, 0)],
                    },
                  ],
                };
              }}
            />
            <Button onClick={() => setEdit("new")}>
              <Plus /> Yangi mijoz
            </Button>
          </>
        }
      />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Mijozlar qarzi (jami)" value={formatPrice(list.data?.debtTotal)} tone={list.data?.debtTotal ? "warn" : undefined} />
        <Stat label="Topildi" value={formatNumber(list.data?.total)} />
      </div>
      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Ism, telefon yoki manzil" value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} placeholder="Ism, telefon yoki manzil" className="pl-11" />
          </div>
          <Segmented
            label="Filtr"
            value={filter}
            onChange={(v) => (setFilter(v), setPage(1))}
            options={[
              { value: "all", label: "Hammasi" },
              { value: "debt", label: "Qarzdorlar" },
              { value: "overdue", label: "Muddati oʻtgan" },
            ]}
          />
        </div>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.items.length ? (
          <Empty>Mijoz topilmadi</Empty>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Mijoz</Th>
                  <Th>Telefon</Th>
                  <Th>Manzil</Th>
                  <Th right>Chegirma</Th>
                  <Th right>Qarz</Th>
                  <Th>Qachondan</Th>
                </tr>
              </thead>
              <tbody>
                {list.data.items.map((c) => (
                  <tr key={c.id} onClick={() => setOpenId(c.id)} className="cursor-pointer hover:bg-sunken/60">
                    <Td className="font-medium">
                      <button type="button" className="row-action">{c.name}</button> {!c.isActive && <Badge>nofaol</Badge>}
                    </Td>
                    <Td className="text-muted">{c.phone || "—"}</Td>
                    <Td className="max-w-56 truncate text-muted">{c.address || "—"}</Td>
                    <Td right className="text-muted">
                      {c.discountPct ? `${c.discountPct}%` : "—"}
                    </Td>
                    <Td right className={c.overdue ? "text-sale" : c.debt ? "text-warn" : "text-muted"}>
                      {c.debt ? formatNumber(c.debt) : "—"}
                    </Td>
                    <Td className="whitespace-nowrap text-muted">
                      {c.debt > 0 ? (
                        <>
                          {formatDate(c.debtSince)} {c.overdue && <Badge tone="bad">{c.debtDays} kun</Badge>}
                        </>
                      ) : (
                        "—"
                      )}
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager page={page} size={50} total={list.data.total} onPage={setPage} />
          </>
        )}
      </Card>
      {edit && (
        <CustomerForm
          customer={edit === "new" ? null : edit}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            list.reload();
          }}
        />
      )}
      {openId && <CustomerDetail key={openId} id={openId} onClose={() => setOpenId(null)} onEdit={(c) => (setOpenId(null), setEdit(c))} onChanged={list.reload} />}
    </>
  );
}

function CustomerDetail({ id, onClose, onEdit, onChanged }: { id: number; onClose: () => void; onEdit: (c: Customer) => void; onChanged: () => void }) {
  const { can } = useSession();
  const { data, error, reload } = useData(() => api.get<Detail>(`/api/customers/${id}`), [id]);
  const [tab, setTab] = useState<"debt" | "sales" | "favorites">("debt");
  const [page, setPage] = useState(1);
  const size = 30;
  const start = (page - 1) * size;
  const [pay, setPay] = useState(false);
  return (
    <Modal
      open
      onClose={onClose}
      wide
      title={data?.name ?? "Mijoz"}
      footer={
        data && (
          <>
            <span className="mr-auto flex gap-2">
              <DocActions
                build={() => ({
                  title: `Mijoz: ${data.name}`,
                  filename: `mijoz-${data.id}`,
                  statsTitle: "Maʼlumot",
                  stats: [
                    { label: "Qarz", value: data.debt },
                    { label: "Sof xaridlar", value: data.purchasesTotal, hint: `${data.purchasesCount} chek` },
                    { label: "Chegirma", value: data.discountPct || null, kind: "pct" },
                    { label: "Telefon", value: data.phone || "—", kind: "text" },
                    { label: "Manzil", value: data.address || "—", kind: "text" },
                  ],
                  tables: [
                    {
                      title: "Qarz tarixi",
                      columns: [{ name: "Sana", kind: "date" }, { name: "Amal" }, { name: "Usul" }, { name: "Summa", kind: "money" }],
                      rows: data.debtHistory.map((h) => [h.date, h.label, h.method ?? "", h.amount]),
                    },
                    {
                      title: "Xaridlar",
                      columns: [{ name: "Sana", kind: "date" }, { name: "Chek" }, { name: "Qaytarildi", kind: "money" }, { name: "Sof nasiya", kind: "money" }, { name: "Sof summa", kind: "money" }],
                      rows: data.sales.map((x) => [x.createdAt, `№ ${x.number}`, x.returnedTotal || null, x.netCredit || null, x.netTotal]),
                    },
                  ],
                })}
              />
            </span>
            <Button variant="soft" onClick={() => onEdit(data)}>
              Tahrirlash
            </Button>
            {can("cash") && data.debt > 0 && (
              <Button onClick={() => setPay(true)}>
                <Wallet /> Qarz toʻlovini qabul qilish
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
            <Stat label="Qarz" value={formatPrice(data.debt)} tone={data.overdue ? "bad" : data.debt ? "warn" : undefined} hint={data.debt > 0 ? `${formatDate(data.debtSince)} dan, ${data.debtDays} kun` : data.creditLimit ? `Limit ${formatPrice(data.creditLimit)}` : undefined} />
            <Stat label="Sof xaridlar" value={formatPrice(data.purchasesTotal)} hint={`${data.purchasesCount} chek · qaytarishlar ayirilgan`} />
            <Stat label="Chegirma" value={data.discountPct ? `${data.discountPct}%` : "—"} hint={data.phone || undefined} />
          </div>
          {(data.address || data.animals.length > 0 || data.note) && (
            <p className="mt-3 text-[13px] text-muted">{[data.address, data.animals.join(", "), data.note].filter(Boolean).join(" · ")}</p>
          )}
          <Segmented
            className="mt-5 mb-3"
            label="Boʻlim"
            value={tab}
            onChange={(value) => { setTab(value); setPage(1); }}
            options={[
              { value: "debt", label: "Qarz daftari" },
              { value: "sales", label: "Cheklar" },
              { value: "favorites", label: "Koʻp oladigani" },
            ]}
          />
          {tab !== "favorites" && <Pager page={page} size={size} total={tab === "debt" ? data.debtHistory.length : data.sales.length} onPage={setPage} />}
          {tab === "debt" &&
            (data.debtHistory.length ? (
              <ul className="flex flex-col gap-1">
                {data.debtHistory.slice(start, start + size).map((h, i) => (
                  <li key={i} className="flex items-center justify-between gap-3 rounded-xl px-3 py-2 text-[14px] hover:bg-sunken/60">
                    <span>
                      {h.label}
                      <span className="block text-[12px] text-muted">
                        {formatDateTime(h.date)}
                        {h.method && ` · ${methodLabel[h.method] ?? h.method}`}
                      </span>
                    </span>
                    <Money value={h.amount} className={h.amount > 0 ? "text-warn" : "text-ok"} />
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>Nasiya olinmagan</Empty>
            ))}
          {tab === "sales" &&
            (data.sales.length ? (
              <Table>
                <thead>
                  <tr>
                    <Th>Chek</Th>
                    <Th>Sana</Th>
                    <Th right>Qaytarildi</Th>
                    <Th right>Sof summa</Th>
                    <Th right>Sof nasiya</Th>
                    <Th>Holat</Th>
                  </tr>
                </thead>
                <tbody>
                  {data.sales.slice(start, start + size).map((s) => (
                    <tr key={s.id}>
                      <Td className="text-price">{s.number}</Td>
                      <Td className="text-muted">{formatDateTime(s.createdAt)}</Td>
                      <Td right>{s.returnedTotal ? formatNumber(s.returnedTotal) : "—"}</Td>
                      <Td right>{formatNumber(s.netTotal)}</Td>
                      <Td right>{s.netCredit ? formatNumber(s.netCredit) : "—"}</Td>
                      <Td>{saleStatusLabel[s.status]}</Td>
                    </tr>
                  ))}
                </tbody>
              </Table>
            ) : (
              <Empty>Xarid yoʻq</Empty>
            ))}
          {tab === "favorites" &&
            (data.favorites.length ? (
              <ul className="flex flex-col gap-1">
                {data.favorites.map((f) => (
                  <li key={`${f.productId}:${f.unit}`} className="flex items-center justify-between gap-3 rounded-xl px-3 py-2 text-[14px]">
                    <span>
                      {f.name}
                      <span className="block text-[12px] text-muted">
                        {f.qty} {f.unit} · oxirgi {formatDate(f.last)}
                      </span>
                    </span>
                    <Money value={f.total} />
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>Maʼlumot yoʻq</Empty>
            ))}
        </>
      )}
      {pay && data && (
        <PaymentModal
          kind="customer_payment"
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

function CustomerForm({ customer, onClose, onSaved }: { customer: Customer | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const { settings, me } = useSession();
  // Chegirma, qarz limiti va eski qarz pulga ta'sir qiladi — ularni ega, menejer yoki buxgalter belgilaydi
  const money = !!me && ["owner", "manager", "accountant"].includes(me.role);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState({
    name: customer?.name ?? "",
    phone: customer?.phone ?? "",
    address: customer?.address ?? "",
    animals: customer?.animals ?? [],
    note: customer?.note ?? "",
    discountPct: customer?.discountPct ?? 0,
    // 0 — sozlamalardagi umumiy limit qo'llanadi
    creditLimit: customer?.creditLimit ?? 0,
    isActive: customer?.isActive ?? true,
    openingDebt: 0,
  });
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title={customer ? "Mijozni tahrirlash" : "Yangi mijoz"}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button
            disabled={!f.name.trim() || busy}
            onClick={async () => {
              setBusy(true);
              try {
                if (customer) await api.patch(`/api/customers/${customer.id}`, f);
                else await api.post("/api/customers", f);
                toast("Saqlandi");
                onSaved();
              } catch (e) {
                setError((e as Error).message);
              } finally {
                setBusy(false);
              }
            }}
          >
            Saqlash
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Ism / ferma nomi">
          <Input autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Telefon">
            <Input inputMode="tel" placeholder="+998" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          </Field>
          <Field label="Manzil">
            <Input value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />
          </Field>
        </div>
        <Field label="Hayvonlari">
          <div className="flex flex-wrap gap-1.5">
            {ANIMALS.map((a) => (
              <button
                key={a}
                type="button"
                onClick={() => setF({ ...f, animals: f.animals.includes(a) ? f.animals.filter((x) => x !== a) : [...f.animals, a] })}
                className={`neu-press h-9 cursor-pointer rounded-full px-3 text-[13px] ${f.animals.includes(a) ? "bg-ink! text-inverse" : ""}`}
              >
                {a}
              </button>
            ))}
          </div>
        </Field>
        {money && <div className="grid grid-cols-2 gap-3">
          <Field label="Doimiy chegirma, %">
            <Input inputMode="numeric" value={f.discountPct || ""} onChange={(e) => setF({ ...f, discountPct: Math.min(50, Number(e.target.value.replace(/\D/g, "")) || 0) })} />
          </Field>
          <Field label="Nasiya limiti" hint={`0 — umumiy limit (${formatPrice(settings?.customers.defaultCreditLimit ?? 0)})`}>
            <MoneyInput value={f.creditLimit} onValue={(v) => setF({ ...f, creditLimit: v })} />
          </Field>
        </div>}
        {!customer && money && (
          <Field label="Eski daftardagi qarzi (ixtiyoriy)">
            <MoneyInput value={f.openingDebt} onValue={(v) => setF({ ...f, openingDebt: v })} />
          </Field>
        )}
        <Field label="Izoh">
          <Textarea rows={2} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
        </Field>
        {customer && <Toggle checked={f.isActive} onChange={(v) => setF({ ...f, isActive: v })} label="Faol" />}
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
