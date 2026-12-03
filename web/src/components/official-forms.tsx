"use client";

import { useState } from "react";
import { AlertTriangle } from "lucide-react";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDate, formatNumber } from "@/lib/utils";
import { Card, ErrorNote, ExportButton, Loading, Segmented, Select, Table, Td, Th } from "@/components/ui";

type FormRow = { code: string; name: string; kind: "row" | "sub" | "total" | "head"; values: (number | null)[] | null };
type FormData = { form: number; title: string; year: number; from: string; to: string; columns: string[]; rows: FormRow[]; ok: boolean; notes: string[] };
type FormNo = "1" | "2" | "4" | "5";

/** Rasmiy moliyaviy hisobot shakllari (MV 140-son buyrug'i): satr kodlari va ikki davr ustuni bilan. */
export function OfficialForms() {
  const thisYear = new Date().getFullYear();
  const [form, setForm] = useState<FormNo>("1");
  const [year, setYear] = useState(thisYear);
  const { data, error, loading } = useData(() => api.get<FormData>(`/api/accounting/forms/${form}`, { year }), [form, year]);
  const codes = !!data?.rows.some((r) => r.code);
  return (
    <Card
      title={data?.title ?? "Rasmiy shakllar"}
      actions={
        <div className="flex items-center gap-2">
          <Select aria-label="Yil" value={year} onChange={(e) => setYear(Number(e.target.value))} className="h-10 w-28">
            {[0, 1, 2, 3].map((i) => (
              <option key={i} value={thisYear - i}>
                {thisYear - i}-yil
              </option>
            ))}
          </Select>
          <ExportButton path={`/api/accounting/forms/${form}`} params={{ year }} />
        </div>
      }
    >
      <Segmented
        label="Shakl"
        value={form}
        onChange={setForm}
        className="mb-4"
        options={[
          { value: "1", label: "1 · Balans" },
          { value: "2", label: "2 · Moliyaviy natijalar" },
          { value: "4", label: "4 · Pul oqimlari" },
          { value: "5", label: "5 · Xususiy kapital" },
        ]}
      />
      <ErrorNote message={error} />
      {loading && !data ? (
        <Loading />
      ) : data ? (
        <>
          <p className="mb-3 text-[13px] text-muted">
            {formatDate(data.from)} — {formatDate(data.to)}
          </p>
          {!data.ok && (
            <p className="mb-3 flex items-center gap-2 text-[13px] text-sale">
              <AlertTriangle className="size-4" /> Nazorat tenglamasi bajarilmadi — «Tekshiruv» boʻlimini oching.
            </p>
          )}
          <Table>
            <thead>
              <tr>
                {codes && <Th>Satr</Th>}
                <Th>Koʻrsatkich</Th>
                {data.columns.map((c) => (
                  <Th key={c} right>
                    {c}
                  </Th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.rows.map((r, i) => (
                <tr key={i} className={cn(r.kind === "head" && "bg-sunken/60", r.kind === "total" && "font-medium")}>
                  {codes && <Td className="text-price text-muted">{r.code}</Td>}
                  <Td className={cn(r.kind === "sub" && "pl-8 text-muted", r.kind === "head" && "font-semibold")} colSpan={r.values ? 1 : data.columns.length + 1}>
                    {r.name}
                  </Td>
                  {r.values?.map((v, j) => (
                    <Td key={j} right className={cn("whitespace-nowrap", v !== null && v < 0 && "text-sale", !v && "text-muted")}>
                      {v === null ? "" : formatNumber(v)}
                    </Td>
                  ))}
                </tr>
              ))}
            </tbody>
          </Table>
          <ul className="mt-4 flex list-disc flex-col gap-1 pl-5 text-[12px] text-muted">
            {data.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      ) : null}
    </Card>
  );
}
