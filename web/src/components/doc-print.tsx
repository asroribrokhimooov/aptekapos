"use client";

import { useEffect, useState } from "react";
import { FileDown, Printer } from "lucide-react";
import { downloadPost } from "@/lib/api";
import { printError, printPage } from "@/lib/print";
import { useSession } from "@/lib/session";
import { formatDateTime, formatNumber } from "@/lib/utils";
import { Button, useToast } from "@/components/ui";
import { PrintArea } from "@/components/receipt";

export type DocKind = "money" | "int" | "num" | "pct" | "text" | "date";
export type DocCell = string | number | null;
export type PrintDoc = {
  title: string;
  /** Sarlavha ostidagi yozuv: davr yoki holat sanasi */
  subtitle?: string;
  filename: string;
  stats?: { label: string; value: DocCell; kind?: DocKind; hint?: string }[];
  statsTitle?: string;
  tables?: { title: string; columns: { name: string; kind?: DocKind }[]; rows: DocCell[][]; totals?: DocCell[] }[];
  notes?: string[];
};

const fmt = (v: DocCell, kind: DocKind = "text") => {
  if (v === null || v === "") return "—";
  if (typeof v === "number" && (kind === "money" || kind === "int" || kind === "num")) return formatNumber(v);
  if (typeof v === "number" && kind === "pct") return `${v.toFixed(1)}%`;
  if (kind === "date" && typeof v === "string" && /^\d{4}-\d{2}-\d{2}/.test(v)) return v.length > 10 ? formatDateTime(v) : v.slice(0, 10).split("-").reverse().join(".");
  return String(v);
};

/**
 * «PDF» va «Chek» tugmalari: bitta ma'lumot tuzilmasidan — A4 PDF (server chizadi) va chek printeriga tor chek.
 * build() bosilganda chaqiriladi — har doim ekrandagi eng so'nggi ma'lumot chiqadi.
 */
export function DocActions({ build, disabled, compact }: { build: () => PrintDoc | null | undefined | Promise<PrintDoc | null | undefined>; disabled?: boolean; compact?: boolean }) {
  const toast = useToast();
  const { settings } = useSession();
  const [busy, setBusy] = useState(false);
  const [doc, setDoc] = useState<(PrintDoc & { at: string }) | null>(null);

  useEffect(() => {
    if (!doc) return;
    const t = window.setTimeout(async () => {
      const r = await printPage();
      const error = printError(r);
      if (error) toast(error, "bad");
      else if (r.printer) toast("Printerga yuborildi · " + r.printer);
      setDoc(null);
    }, 150);
    return () => window.clearTimeout(t);
  }, [doc, toast]);

  const pdf = async () => {
    setBusy(true);
    try {
      const d = await build();
      if (!d) return;
      await downloadPost("/api/print/pdf", d, `${d.filename}.pdf`);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Button variant="soft" busy={busy} disabled={disabled} onClick={pdf} className={compact ? "h-9 px-3" : undefined}>
        <FileDown /> PDF
      </Button>
      <Button variant="soft" disabled={disabled} busy={busy && !doc}
        onClick={async () => {
          try {
            const d = await build();
            if (d) setDoc({ ...d, at: new Date().toISOString() });
          } catch (e) {
            toast((e as Error).message, "bad");
          }
        }} className={compact ? "h-9 px-3" : undefined}>
        <Printer /> Chek
      </Button>
      {doc && (
        <PrintArea width={settings?.pos.receiptWidth ?? 80}>
          <DocReceipt doc={doc} at={doc.at} shop={settings?.pharmacy.name ?? ""} />
        </PrintArea>
      )}
    </>
  );
}

const Row = ({ l, r, bold }: { l: string; r: string; bold?: boolean }) => (
  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontWeight: bold ? 700 : 400 }}>
    <span>{l}</span>
    <span style={{ whiteSpace: "nowrap" }}>{r}</span>
  </div>
);
const Dots = () => <div style={{ borderTop: "1px dotted #000", margin: "6px 0" }} />;

/** Chek printeri uchun tor ko'rinish: ko'rsatkichlar — chap/o'ng qator; jadval qatori — nom va oxirgi summa. */
export function DocReceipt({ doc, shop, at }: { doc: PrintDoc; shop: string; at: string }) {
  return (
    <div>
      {shop && <div style={{ textAlign: "center", fontWeight: 700, fontSize: "1.2em", textTransform: "uppercase", letterSpacing: "0.05em" }}>{shop}</div>}
      <div style={{ textAlign: "center", fontWeight: 700, marginTop: 2 }}>{doc.title}</div>
      <div style={{ textAlign: "center", fontSize: "0.9em" }}>{doc.subtitle || formatDateTime(at)}</div>
      {!!doc.stats?.length && (
        <>
          <Dots />
          {doc.stats.map((s) => (
            <Row key={s.label} l={s.label} r={fmt(s.value, s.kind ?? "money")} />
          ))}
        </>
      )}
      {doc.tables?.map((t) => {
        // Qatorda: matnli birinchi ustun — chapda, oxirgi sonli ustun — o'ngda, qolganlari — kichik yozuv
        const nameCol = Math.max(0, t.columns.findIndex((c) => (c.kind ?? "text") === "text"));
        const numCols = t.columns.map((c, i) => [c, i] as const).filter(([c]) => c.kind && c.kind !== "text" && c.kind !== "date");
        const right = numCols.length ? numCols[numCols.length - 1][1] : -1;
        return (
          <div key={t.title}>
            <Dots />
            <div style={{ fontWeight: 700 }}>
              {t.title} ({t.rows.length})
            </div>
            {t.rows.map((row, i) => (
              <div key={i} style={{ marginTop: 3 }}>
                <Row l={fmt(row[nameCol], "text")} r={right >= 0 ? fmt(row[right], t.columns[right].kind) : ""} />
                {t.columns.some((_, c) => c !== nameCol && c !== right && row[c] !== null && row[c] !== "") && (
                  <div style={{ fontSize: "0.85em", paddingLeft: 6 }}>
                    {t.columns
                      .map((col, c) => (c === nameCol || c === right || row[c] === null || row[c] === "" ? null : `${col.name}: ${fmt(row[c], col.kind)}`))
                      .filter(Boolean)
                      .join(" · ")}
                  </div>
                )}
              </div>
            ))}
            {t.totals && right >= 0 && (
              <>
                <Dots />
                <Row l="Jami" r={fmt(t.totals[right], t.columns[right].kind)} bold />
              </>
            )}
          </div>
        );
      })}
      {!!doc.notes?.length && (
        <>
          <Dots />
          {doc.notes.map((n) => (
            <div key={n} style={{ fontSize: "0.85em" }}>
              {n}
            </div>
          ))}
        </>
      )}
      <div style={{ textAlign: "center", fontSize: "0.8em", marginTop: 8 }}>{formatDateTime(at)}</div>
      <div style={{ height: 14 }} />
    </div>
  );
}
