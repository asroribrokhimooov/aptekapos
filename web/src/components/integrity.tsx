"use client";

import { CircleCheck, RefreshCw, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatNumber } from "@/lib/utils";
import { Button, Card, ErrorNote, Loading } from "@/components/ui";

type Item = { key: string; label: string; system: number; ledger: number; diff: number; ok: boolean; hint: string; count?: boolean };

/** Hisob-kitob tekshiruvi: kassa, bank, ombor va qarzlar buxgalteriya jurnali bilan tiyinigacha mos kelishi. */
export function IntegrityCard({ compact }: { compact?: boolean }) {
  const { data, error, loading, reload } = useData(() => api.get<{ ok: boolean; items: Item[] }>("/api/accounting/integrity"), []);
  if (error) return <ErrorNote message={error} />;
  if (loading && !data) return compact ? null : <Loading />;
  if (!data) return null;
  const bad = data.items.filter((i) => !i.ok);

  if (compact) {
    return (
      <div className={cn("flex items-center gap-3 rounded-[20px] px-4 py-3 text-[14px]", data.ok ? "neu" : "bg-sale/10 text-sale")}>
        {data.ok ? <CircleCheck className="size-5 shrink-0 text-ok" /> : <TriangleAlert className="size-5 shrink-0" />}
        <span className="min-w-0 flex-1">
          {data.ok ? (
            <>
              <b>Tekshiruvdan oʻtdi.</b> <span className="text-muted">Cheklar, pul, ombor va qarzlar boʻyicha tafovut topilmadi.</span>
            </>
          ) : (
            <>
              <b>Hisobda farq bor:</b> {bad.map((i) => i.label).join(", ")}. Buxgalteriya boʻlimida koʻring.
            </>
          )}
        </span>
      </div>
    );
  }

  return (
    <Card
      title={
        <span className="flex items-center gap-2">
          {data.ok ? <CircleCheck className="size-5 text-ok" /> : <TriangleAlert className="size-5 text-sale" />}
          Hisob-kitob tekshiruvi
        </span>
      }
      actions={
        <Button variant="ghost" onClick={reload} busy={loading}>
          <RefreshCw /> Qayta tekshirish
        </Button>
      }
    >
      <p className="mb-3 text-[13px] text-muted">Cheklar va qaytarishlar qatorlar hamda toʻlovlar bilan tekshiriladi. Qoldiqlar buxgalteriya jurnaliga solishtiriladi.</p>
      <ul className="divide-y divide-line">
        {data.items.map((i) => (
          <li key={i.key} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
            <span className="flex min-w-0 items-center gap-2">
              {i.ok ? <CircleCheck className="size-4 shrink-0 text-ok" /> : <TriangleAlert className="size-4 shrink-0 text-sale" />}
              <span>
                <span className="block text-[14px] font-medium">{i.label}</span>
                <span className="block text-[12px] text-muted">{i.hint}</span>
              </span>
            </span>
            <span className={cn("text-price text-right text-[14px]", !i.ok && "text-sale")}>
              {i.count ? `${formatNumber(i.system)} / ${formatNumber(i.ledger)}` : `${formatNumber(i.system)} soʻm`}
              {!i.ok && !i.count && <span className="block text-[12px]">jurnalda {formatNumber(i.ledger)}, farq {formatNumber(i.diff)}</span>}
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
