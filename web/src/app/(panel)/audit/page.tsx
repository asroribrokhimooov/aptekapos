"use client";

import { useState } from "react";
import { Search } from "lucide-react";
import { api } from "@/lib/api";
import { useData, useDebounced } from "@/lib/use-data";
import { daysAgo, formatDateTime, isoDate } from "@/lib/utils";
import { Card, DateRange, Empty, ErrorNote, Input, Loading, PageHeader, Pager, Segmented, Table, Td, Th, type Range } from "@/components/ui";
import { AuditDetails } from "@/components/product-tools";

type Row = { id: number; createdAt: string; actor: string; action: string; label: string; target: string; details: Record<string, unknown> | null; ip: string };

const GROUPS = [
  { value: "", label: "Barcha amallar" },
  { value: "auth", label: "Kirish" },
  { value: "sale", label: "Sotuv, qaytarish, bekor qilish" },
  { value: "shift", label: "Smena" },
  { value: "purchase", label: "Kirim" },
  { value: "writeoff", label: "Hisobdan chiqarish" },
  { value: "count", label: "Inventarizatsiya" },
  { value: "stock,product", label: "Qoldiq va narx" },
  { value: "product", label: "Tovarlar (narx, nom…)" },
  { value: "stock", label: "Qoldiq oʻzgarishi va tez kirim" },
  { value: "cash", label: "Pul operatsiyalari" },
  { value: "payroll", label: "Ish haqi" },
  { value: "tax", label: "Soliq" },
  { value: "staff", label: "Xodimlar" },
  { value: "settings", label: "Sozlamalar" },
];

const QUICK = [
  { value: "", label: "Hammasi" },
  { value: "stock,product", label: "Tovar: qoldiq va narx" },
  { value: "sale", label: "Sotuv va qaytarish" },
  { value: "cash", label: "Pul" },
  { value: "auth", label: "Kirishlar" },
];

export default function AuditPage() {
  const [range, setRange] = useState<Range>({ from: daysAgo(6), to: isoDate() });
  const [action, setAction] = useState("");
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [page, setPage] = useState(1);
  const { data, error, loading } = useData(() => api.get<{ total: number; items: Row[] }>("/api/audit", { ...range, action, q: dq, page, size: 50 }), [range.from, range.to, action, dq, page]);

  return (
    <>
      <PageHeader title="Amallar jurnali" description="Xodimlar bajargan amallarni sana, chek raqami yoki tovar boʻyicha toping." />
      <Card>
        <div className="mb-4 flex flex-col gap-3">
          <DateRange value={range} onChange={(r) => (setRange(r), setPage(1))} />
          <Segmented label="Tez filtr" value={QUICK.some((x) => x.value === action) ? action : "__"} onChange={(v) => (setAction(v), setPage(1))} options={QUICK} />
          <div className="flex flex-wrap gap-3">
            <div className="relative min-w-56 flex-1">
              <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
              <Input aria-label="Jurnaldan qidirish: xodim yoki obyekt" value={q} onChange={(e) => (setQ(e.target.value), setPage(1))} placeholder="Xodim yoki obyekt (chek raqami, tovar…)" className="pl-11" />
            </div>
            <select value={action} onChange={(e) => (setAction(e.target.value), setPage(1))} className="neu-inset h-12 rounded-2xl px-4 text-[14px]" aria-label="Amal">
              {GROUPS.map((g) => (
                <option key={g.value} value={g.value}>
                  {g.label}
                </option>
              ))}
            </select>
          </div>
        </div>
        <ErrorNote message={error} />
        {loading && !data ? (
          <Loading />
        ) : !data?.items.length ? (
          <Empty>Tanlangan davr va filtrlar boʻyicha yozuv topilmadi</Empty>
        ) : (
          <>
            <Table>
              <thead>
                <tr>
                  <Th>Vaqt</Th>
                  <Th>Xodim</Th>
                  <Th>Amal</Th>
                  <Th>Obyekt</Th>
                  <Th>Tafsilot</Th>
                </tr>
              </thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id}>
                    <Td className="whitespace-nowrap text-muted">{formatDateTime(r.createdAt)}</Td>
                    <Td>{r.actor}</Td>
                    <Td className={/void|return|cancel|diff|adjust/.test(r.action) ? "text-sale font-medium" : "font-medium"}>{r.label}</Td>
                    <Td className="text-price">{r.target}</Td>
                    <Td className="max-w-[28rem]">
                      <AuditDetails action={r.action} details={r.details} />
                    </Td>
                  </tr>
                ))}
              </tbody>
            </Table>
            <Pager page={page} size={50} total={data.total} onPage={setPage} />
          </>
        )}
      </Card>
    </>
  );
}
