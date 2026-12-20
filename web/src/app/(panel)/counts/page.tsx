"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, CheckCircle2, ClipboardCheck, Equal, Plus, ScanLine, Search, XCircle } from "lucide-react";
import { useSession } from "@/lib/session";
import { api, type Category } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { batchDifference } from "@/lib/inventory-value";
import { cn, formatDate, formatDateTime, formatNumber, formatPrice, isoDate } from "@/lib/utils";
import { Badge, Button, Card, Confirm, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Segmented, Table, Td, Th, useToast } from "@/components/ui";
import { DocActions, type PrintDoc } from "@/components/doc-print";
import { ProductSearch } from "@/components/pickers";

type CountLine = {
  id: number;
  productId: number;
  product: string;
  code: string;
  baseUnit: string;
  batchId: number;
  batchNo: string;
  expiry: string | null;
  expected: number;
  counted: number | null;
  diff: number | null;
  diffCost: number | null;
  unitCost: number;
  current: number;
  scanFactors: Record<string, number>;
  barcodes: string[];
};
type Count = { revision: number; id: number; number: string; status: "open" | "closed" | "cancelled"; scope: string; note: string; shortageCost: number; surplusCost: number; createdAt: string; closedAt: string | null; linesCount: number; countedCount: number; lines?: CountLine[] };
type Filter = "all" | "todo" | "done" | "diff";

const statusLabel = { open: "Ochiq", closed: "Yopilgan", cancelled: "Bekor qilingan" } as const;
const AUTOSAVE_MS = 1200;
type PendingCount = { text: string; current: number };
const validCount = (text: string) => /^\d{0,10}$/.test(text) && Number(text) <= 1_000_000_000;
const countHint = "Sanoq 0 dan 1 000 000 000 gacha butun son bo‘lsin. Faqat raqamlarni kiriting.";

export default function CountsPage() {
  const { can } = useSession();
  const toast = useToast();
  const write = can("stock-write");
  const list = useData(() => api.get<Count[]>("/api/counts"), []);
  const cats = useData(() => api.get<Category[]>("/api/categories"), []);
  const [creating, setCreating] = useState(false);
  const [categoryId, setCategoryId] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const current = list.data?.find((c) => c.status === "open");

  const start = async () => {
    setBusy(true);
    try {
      const c = await api.post<Count>("/api/counts", { categoryId: Number(categoryId) || null, note: note.trim() });
      setCreating(false);
      setCategoryId("");
      setNote("");
      list.reload();
      if (!c.linesCount) toast("Tanlangan qamrovda qoldigʻi bor tovar yoʻq — kerakli tovarlarni «Tovar qoʻshish» orqali qoʻshing");
      setOpenId(c.id);
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader
        title="Inventarizatsiya"
        description="Ombordagi haqiqiy qoldiqni sanash, kamomad va ortiqchani aniqlash"
        actions={
          write && (
            <Button disabled={!!current} title={current ? "Avval ochiq inventarizatsiyani yakunlang yoki bekor qiling" : undefined} onClick={() => setCreating(true)}>
              <Plus /> Yangi inventarizatsiya
            </Button>
          )
        }
      />

      {current ? (
        <Card className="mb-4">
          <div className="flex flex-wrap items-center gap-4">
            <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-warn/15 text-warn">
              <ClipboardCheck className="size-6" />
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-[16px] font-semibold">
                {current.number} · {current.scope} <Badge tone="warn">davom etmoqda</Badge>
              </p>
              <p className="text-[13px] text-muted">
                {formatDateTime(current.createdAt)} da boshlangan · {current.countedCount} / {current.linesCount} qator sanaldi
              </p>
              <Progress value={current.countedCount} total={current.linesCount} className="mt-2 max-w-md" />
            </div>
            <Button onClick={() => setOpenId(current.id)}>Davom ettirish</Button>
          </div>
        </Card>
      ) : (
        <Steps />
      )}

      <Card title="Tarix">
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.length ? (
          <Empty>Hali inventarizatsiya oʻtkazilmagan. «Yangi inventarizatsiya» tugmasini bosing</Empty>
        ) : (
          <Table className="[&_td]:whitespace-nowrap">
            <thead>
              <tr>
                <Th>Raqam</Th>
                <Th>Boshlandi</Th>
                <Th>Qamrov</Th>
                <Th right>Sanaldi</Th>
                <Th right>Kamomad</Th>
                <Th right>Ortiqcha</Th>
                <Th>Holat</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((c) => (
                <tr key={c.id} onClick={() => c.status !== "cancelled" && setOpenId(c.id)} className={cn(c.status !== "cancelled" ? "cursor-pointer hover:bg-sunken/60" : "opacity-60")}>
                  <Td className="text-price font-medium"><button type="button" className="row-action" disabled={c.status === "cancelled"}>{c.number}</button></Td>
                  <Td className="text-muted">{formatDateTime(c.createdAt)}</Td>
                  <Td>{c.scope}</Td>
                  <Td right>
                    {c.countedCount} / {c.linesCount}
                  </Td>
                  <Td right className={c.shortageCost ? "text-sale" : "text-muted"}>
                    {c.status === "closed" ? formatNumber(c.shortageCost) : "—"}
                  </Td>
                  <Td right className={c.surplusCost ? "text-ok" : "text-muted"}>
                    {c.status === "closed" ? formatNumber(c.surplusCost) : "—"}
                  </Td>
                  <Td>
                    <Badge tone={c.status === "open" ? "warn" : c.status === "closed" ? "ok" : "neutral"}>{statusLabel[c.status]}</Badge>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>

      <Modal
        open={creating}
        onClose={() => setCreating(false)}
        title="Yangi inventarizatsiya"
        footer={
          <Button busy={busy} onClick={start}>
            Boshlash
          </Button>
        }
      >
        <p className="mb-4 text-[14px] text-muted">Tizimdagi qoldiq (har bir partiya alohida) sanash varaqasiga olinadi. Sanash vaqtida sotuv davom etsa ham boʻladi — farq sanalgan paytdagi qoldiqqa nisbatan hisoblanadi.</p>
        <div className="flex flex-col gap-3">
          <Field label="Nimani sanaysiz">
            <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
              <option value="">Butun ombor</option>
              {cats.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  Faqat «{c.name}»
                </option>
              ))}
            </select>
          </Field>
          <Field label="Izoh" hint="Masalan: yil yakuni, mas'ul shaxs almashuvi">
            <Input value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
      </Modal>
      {openId && <CountSheet id={openId} canWrite={write} onClose={() => setOpenId(null)} onChanged={list.reload} />}
    </>
  );
}

function Steps() {
  const steps = [
    { n: 1, t: "Boshlang", d: "Butun ombor yoki bitta kategoriya" },
    { n: 2, t: "Sanang", d: "Shtrix-kodni skanerlang (+1) yoki sonini yozing" },
    { n: 3, t: "Yakunlang", d: "Farq qoldiqqa va buxgalteriyaga yoziladi" },
  ];
  return (
    <ol className="mb-4 grid gap-3 sm:grid-cols-3">
      {steps.map((s) => (
        <li key={s.n} className="neu flex items-center gap-3 rounded-[20px] px-4 py-3">
          <span className="neu-inset grid size-9 shrink-0 place-items-center rounded-full text-[14px] font-semibold text-brass">{s.n}</span>
          <span className="min-w-0">
            <span className="block text-[14px] font-medium">{s.t}</span>
            <span className="block text-[12.5px] text-muted">{s.d}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

function Progress({ value, total, className }: { value: number; total: number; className?: string }) {
  const pct = total ? Math.round((value / total) * 100) : 0;
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <span className="neu-inset block h-2 flex-1 overflow-hidden rounded-full" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Sanash jarayoni">
        <span className="block h-full rounded-full bg-brass transition-[width] duration-300" style={{ width: `${pct}%` }} />
      </span>
      <span className="text-price w-10 shrink-0 text-right text-[12px] text-muted">{pct}%</span>
    </div>
  );
}

function CountSheet({ id, canWrite, onClose, onChanged }: { id: number; canWrite: boolean; onClose: () => void; onChanged: () => void }) {
  const toast = useToast();
  const { data, error, setData } = useData(() => api.get<Count>(`/api/counts/${id}`), [id]);
  // Har bir qatorga birinchi tahrir paytida ko‘ringan qoldiq ham biriktiriladi.
  const [values, setValues] = useState<Record<number, PendingCount>>({});
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  // Filtr ichida tahrirlangan qatorlar ko'rinishda qoladi (yozayotganda qator «qochib» ketmasin)
  const [sticky, setSticky] = useState<Set<number>>(new Set());
  const [scan, setScan] = useState("");
  const [saving, setSaving] = useState(false);
  const writing = useRef(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [choice, setChoice] = useState<{ lines: CountLine[]; code: string } | null>(null);
  const [adding, setAdding] = useState(false);
  const [flash, setFlash] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<"close" | "cancel" | "reload" | null>(null);
  const refs = useRef<Record<number, HTMLInputElement | null>>({});
  const rows = useRef<Record<number, HTMLTableRowElement | null>>({});
  const scanRef = useRef<HTMLInputElement>(null);
  const pending = useRef(values);
  useEffect(() => {
    pending.current = values;
  });

  const open = data?.status === "open" && canWrite;
  const all = useMemo(() => data?.lines ?? [], [data]);
  const raw = (l: CountLine) => values[l.id]?.text ?? (l.counted === null ? "" : String(l.counted));
  const baseline = (l: CountLine) => values[l.id]?.current ?? l.expected;
  const dirty = Object.keys(values).length > 0;
  const invalid = Object.values(values).some(v => !validCount(v.text));

  const save = useCallback(async (): Promise<Count | null> => {
    if (writing.current) return null;
    const snapshot = pending.current;
    if (Object.values(snapshot).some(v => !validCount(v.text))) {
      setSaveError(countHint);
      return null;
    }
    const changed = Object.entries(snapshot).map(([k, v]) => ({
      id: Number(k), current: v.current, counted: v.text === "" ? null : Number(v.text),
    }));
    if (!changed.length) return data;
    writing.current = true;
    setSaving(true);
    setSaveError(null);
    try {
      const r = await api.patch<Count>(`/api/counts/${id}`, { lines: changed, revision: data?.revision });
      setData(r);
      // Saqlash davomida yozilgan yangi qiymatlar yo'qolmasin: faqat yuborilganlari tozalanadi
      setValues((cur) => {
        const next = { ...cur };
        for (const [k, v] of Object.entries(snapshot)) if (next[Number(k)] === v) delete next[Number(k)];
        return next;
      });
      onChanged();
      return r;
    } catch (e) {
      setSaveError((e as Error).message);
      return null;
    } finally {
      writing.current = false;
      setSaving(false);
    }
  }, [data, id, onChanged, setData]);

  // Avtomatik saqlash: yozish to'xtagach ~1 soniyada (oyna yopilsa yoki chiroq o'chsa ham sanoq yo'qolmaydi)
  useEffect(() => {
    if (!dirty || invalid || !open || saving || saveError || confirm) return;
    const t = window.setTimeout(save, AUTOSAVE_MS);
    return () => window.clearTimeout(t);
  }, [values, dirty, invalid, open, save, saving, saveError, confirm]);

  const edit = (l: CountLine, v: string) => {
    setSaveError(null);
    setValues((cur) => ({ ...cur, [l.id]: { text: v, current: cur[l.id]?.current ?? l.current } }));
    setSticky((s) => (s.has(l.id) ? s : new Set(s).add(l.id)));
  };

  const changeFilter = (f: Filter) => {
    setFilter(f);
    setSticky(new Set());
  };

  const lines = useMemo(() => {
    const term = q.trim().toLowerCase();
    return all.filter((l) => {
      if (term && !l.product.toLowerCase().includes(term) && !l.batchNo.toLowerCase().includes(term) && !l.code.toLowerCase().includes(term) && !l.barcodes.includes(q.trim())) return false;
      if (sticky.has(l.id)) return true;
      const v = values[l.id]?.text ?? (l.counted === null ? "" : String(l.counted));
      if (filter === "todo") return v === "";
      if (filter === "done") return v !== "";
      if (filter === "diff") return v !== "" && Number(v) !== (values[l.id]?.current ?? l.expected);
      return true;
    });
  }, [all, q, filter, values, sticky]);

  const totals = all.reduce(
    (a, l) => {
      const v = raw(l);
      if (v === "" || !validCount(v)) return a;
      const d = Number(v) - baseline(l);
      const cost = !values[l.id] && l.diffCost !== null ? l.diffCost : batchDifference(baseline(l), d, l.unitCost);
      return { counted: a.counted + 1, diffs: a.diffs + (d !== 0 ? 1 : 0), shortage: a.shortage + (cost < 0 ? -cost : 0), surplus: a.surplus + (cost > 0 ? cost : 0) };
    },
    { counted: 0, diffs: 0, shortage: 0, surplus: 0 },
  );

  const addScan = (line: CountLine, code: string) => {
    const factor = line.scanFactors[code] ?? 1;
    const next = String(Number(raw(line)) + factor);
    if (!validCount(raw(line)) || !validCount(next)) {
      toast(countHint, "bad");
      return;
    }
    edit(line, next);
    setFlash(line.id);
    setChoice(null);
    setQ("");
    window.setTimeout(() => {
      scanRef.current?.focus();
      rows.current[line.id]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }, 40);
    window.setTimeout(() => setFlash((f) => (f === line.id ? null : f)), 900);
  };

  const onScan = (code: string) => {
    const matches = all.filter((l) => l.barcodes.includes(code) || (l.code && l.code === code));
    if (!matches.length) {
      toast(`«${code}» roʻyxatda yoʻq. «Tovar qoʻshish» orqali kiriting.`, "bad");
      return;
    }
    if (matches.length > 1) setChoice({ lines: matches, code });
    else addScan(matches[0], code);
  };

  const addProduct = async (productId: number) => {
    try {
      const saved = await save();
      if (!saved) return;
      const r = await api.post<Count>(`/api/counts/${id}/lines`, { productId, revision: saved.revision });
      setData(r);
      setAdding(false);
      onChanged();
      const added = r.lines?.[r.lines.length - 1];
      if (added) {
        setSticky((s) => new Set(s).add(added.id));
        window.setTimeout(() => refs.current[added.id]?.focus(), 50);
      }
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  const close = async () => {
    if (writing.current || (dirty && open && !(await save()))) return;
    onClose();
  };

  const printDoc = (): PrintDoc | null => {
    if (!data) return null;
    const blank = data.status === "open";
    return {
      title: `Inventarizatsiya ${data.number}`,
      subtitle: `${data.scope} · ${formatDateTime(data.createdAt)}${blank ? " · sanash varaqasi" : ""}`,
      filename: `inventarizatsiya-${data.number}`,
      stats: blank
        ? [
            { label: "Qatorlar", value: all.length, kind: "int" },
            { label: "Sanaldi", value: totals.counted, kind: "int" },
          ]
        : [
            { label: "Kamomad (tannarx)", value: data.shortageCost },
            { label: "Ortiqcha (tannarx)", value: data.surplusCost },
            { label: "Sanalgan qatorlar", value: totals.counted, kind: "int" },
          ],
      tables: [
        {
          title: "Qatorlar",
          columns: [{ name: "Tovar" }, { name: "Partiya" }, { name: "Muddati", kind: "date" }, { name: "Tizimda", kind: "int" }, { name: "Sanaldi", kind: "int" }, { name: "Farq", kind: "int" }],
          rows: all.map((l) => {
            const v = raw(l);
            return [l.product, l.batchNo || "", l.expiry, l.expected, v === "" ? null : Number(v), v === "" ? null : Number(v) - l.expected];
          }),
        },
      ],
      notes: blank ? ["Sanalmagan qatorlar yakunlashda oʻzgarishsiz qoladi."] : [],
    };
  };

  return (
    <Modal
      open
      onClose={close}
      busy={saving}
      wide="xl"
      title={data ? `Inventarizatsiya ${data.number} · ${data.scope}` : "Inventarizatsiya"}
      footer={
        data && (
          <>
            {open && (
              <Button variant="danger" disabled={saving} className="mr-auto" onClick={() => setConfirm("cancel")}>
                <XCircle /> Bekor qilish
              </Button>
            )}
            <DocActions build={printDoc} disabled={saving || dirty} compact />
            {open && dirty && <Button busy={saving} disabled={invalid} variant="soft" onClick={() => void save()}>Saqlash</Button>}
            {open && (
              <Button
                disabled={totals.counted === 0 || saving || invalid}
                title={totals.counted === 0 ? "Hali birorta qator sanalmagan" : undefined}
                onClick={async () => {
                  if (await save()) setConfirm("close");
                }}
              >
                <CheckCircle2 /> Yakunlash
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
          <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
            <SheetStat label="Sanaldi" value={`${totals.counted} / ${all.length}`}>
              <Progress value={totals.counted} total={all.length} className="mt-2" />
            </SheetStat>
            <SheetStat label="Farqli qatorlar" value={formatNumber(totals.diffs)} tone={totals.diffs ? "warn" : undefined} />
            <SheetStat label={data.status === "closed" ? "Kamomad (tannarx)" : "Kamomad (taxminan)"} value={formatPrice(data.status === "closed" ? data.shortageCost : totals.shortage)} tone="bad" />
            <SheetStat label={data.status === "closed" ? "Ortiqcha (tannarx)" : "Ortiqcha (taxminan)"} value={formatPrice(data.status === "closed" ? data.surplusCost : totals.surplus)} tone="ok" />
          </div>

          <ErrorNote message={invalid ? countHint : saveError} />
          {saveError && (
            <Button variant="soft" className="mb-3" onClick={() => setConfirm("reload")}>Saqlangan holatni qayta yuklash</Button>
          )}
          <div className="mb-3 flex flex-wrap items-center gap-2.5">
            {open && (
              <form
                className="relative min-w-56 flex-1 sm:flex-none"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (scan.trim()) onScan(scan.trim());
                  setScan("");
                }}
              >
                <ScanLine className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-brass" />
                <Input ref={scanRef} aria-label="Shtrix-kodni skanerlang" autoFocus value={scan} onChange={(e) => setScan(e.target.value)} placeholder="Kod yoki qadoqni skanerlang" className="h-11 pl-11" />
              </form>
            )}
            <div className="relative min-w-48 flex-1">
              <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
              <Input aria-label="Tovar, kod yoki partiya" value={q} onChange={(e) => (setQ(e.target.value), setSticky(new Set()))} placeholder="Tovar, kod yoki partiya" className="h-11 pl-11" />
            </div>
            {open && (
              <Button variant="soft" className="h-11" disabled={saving} onClick={() => setAdding(true)}>
                <Plus /> Tovar qoʻshish
              </Button>
            )}
          </div>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <Segmented
              label="Filtr"
              value={filter}
              onChange={changeFilter}
              options={[
                { value: "all", label: `Hammasi ${all.length}` },
                { value: "todo", label: `Sanalmagan ${all.length - totals.counted}` },
                { value: "done", label: `Sanalgan ${totals.counted}` },
                { value: "diff", label: `Farqli ${totals.diffs}` },
              ]}
            />
            {open && (
              <span className={cn("flex items-center gap-1.5 text-[12.5px]", dirty ? "text-warn" : "text-muted")} aria-live="polite">
                {saving ? "Saqlanmoqda…" : dirty ? "Saqlanmagan oʻzgarishlar bor" : (
                  <>
                    <Check className="size-3.5 text-ok" /> Hammasi saqlangan
                  </>
                )}
              </span>
            )}
          </div>

          {!lines.length ? (
            <Empty>{all.length ? "Bu filtr boʻyicha qator yoʻq" : "Roʻyxat boʻsh. «Tovar qoʻshish» orqali sanaladigan tovarni qoʻshing"}</Empty>
          ) : (
            <Table className="[&_table]:text-[13.5px] [&_td]:py-2">
              <thead>
                <tr>
                  <Th>Tovar</Th>
                  <Th>Partiya · muddat</Th>
                  <Th right>Tizimda</Th>
                  <Th right>Sanaldi</Th>
                  <Th right>Farq</Th>
                </tr>
              </thead>
              <tbody>
                {lines.map((l) => {
                  const v = raw(l);
                  const expected = baseline(l);
                  const diff = v === "" || !validCount(v) ? null : Number(v) - expected;
                  const cost = diff === null ? null : !values[l.id] && l.diffCost !== null ? l.diffCost : batchDifference(expected, diff, l.unitCost);
                  const expired = l.expiry !== null && l.expiry < isoDate();
                  return (
                    <tr
                      key={l.id}
                      ref={(el) => {
                        rows.current[l.id] = el;
                      }}
                      className={cn("transition-colors duration-500", flash === l.id && "bg-brass/15", v !== "" && flash !== l.id && "bg-sunken/40")}
                    >
                      <Td className="max-w-0 w-full">
                        <span className="block truncate font-medium" title={l.product}>
                          {l.product}
                        </span>
                        {l.code && <span className="block truncate text-[12px] text-muted">{l.code}</span>}
                      </Td>
                      <Td className="whitespace-nowrap text-muted">
                        {l.batchNo || "—"}
                        {l.expiry && <span className={cn("ml-1.5", expired && "text-sale")}>· {formatDate(l.expiry)}</span>}
                      </Td>
                      <Td right>
                        {formatNumber(expected)} <span className="text-[12px] text-muted">{l.baseUnit}</span>
                        {open && l.current !== expected && <span className="block text-xs text-warn">Hozir {formatNumber(l.current)}</span>}
                      </Td>
                      <Td right>
                        {open ? (
                          <span className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              title="Tizimdagidek (farq yoʻq)"
                              aria-label={`${l.product}: tizimdagidek`}
                              onClick={() => edit(l, String(l.current))}
                              className={cn("grid size-8 cursor-pointer place-items-center rounded-full text-muted transition-colors hover:bg-sunken hover:text-ok", v === String(expected) && "text-ok")}
                            >
                              <Equal className="size-4" />
                            </button>
                            <Input
                              aria-label={`${l.product}: haqiqiy qoldiq`}
                              ref={(el) => {
                                refs.current[l.id] = el;
                              }}
                              inputMode="numeric"
                              value={v}
                              aria-invalid={!validCount(v)}
                              onChange={(e) => edit(l, e.target.value)}
                              onFocus={(e) => e.target.select()}
                              onKeyDown={(e) => {
                                if (e.key === "Enter" || e.key === "ArrowDown") {
                                  e.preventDefault();
                                  const idx = lines.findIndex((x) => x.id === l.id);
                                  const nextLine = lines[idx + 1];
                                  if (nextLine) refs.current[nextLine.id]?.focus();
                                  else scanRef.current?.focus();
                                } else if (e.key === "ArrowUp") {
                                  e.preventDefault();
                                  const idx = lines.findIndex((x) => x.id === l.id);
                                  const prev = lines[idx - 1];
                                  if (prev) refs.current[prev.id]?.focus();
                                }
                              }}
                              placeholder="—"
                              className="text-price h-9 w-28 text-right aria-invalid:ring-2 aria-invalid:ring-sale"
                            />
                          </span>
                        ) : l.counted === null ? (
                          <span className="text-muted">sanalmagan</span>
                        ) : (
                          formatNumber(l.counted)
                        )}
                      </Td>
                      <Td right className={cn(diff !== null && diff < 0 && "text-sale", diff !== null && diff > 0 && "text-ok", diff === 0 && "text-muted")}>
                        {diff === null ? <span className="text-muted">—</span> : diff === 0 ? "✓" : `${diff > 0 ? "+" : ""}${formatNumber(diff)}`}
                        {cost ? <span className="block text-[11.5px]">{cost > 0 ? "+" : ""}{formatNumber(cost)} soʻm</span> : null}
                      </Td>
                    </tr>
                  );
                })}
              </tbody>
            </Table>
          )}
          {open && (
            <p className="mt-3 text-[12px] text-muted">
              Sanoq avtomatik saqlanadi. Skaner qadoqdagi sonni hisobga oladi. Bir nechta partiya bo‘lsa, keraklisini tanlang. Sanalmagan qatorlar yakunlashda oʻzgarishsiz qoladi (tizimdagi qoldiq toʻgʻri deb olinadi). Yakunlanganda kamomad zararga (5910), ortiqcha daromadga (9390) yoziladi.
            </p>
          )}
          {data.note && <p className="mt-2 text-[12px] text-muted">Izoh: {data.note}</p>}
        </>
      )}
      <Modal open={Boolean(choice)} title="Sanayotgan partiyani tanlang" onClose={() => setChoice(null)}>
        <div className="space-y-2">
          {choice?.lines.map(line => (
            <button key={line.id} type="button" onClick={() => addScan(line, choice.code)} className="neu-press block w-full cursor-pointer rounded-2xl p-4 text-left">
              <span className="block font-semibold">{line.product} · {line.batchNo || `№ ${line.batchId}`}</span>
              <span className="mt-2 block text-sm text-muted">{formatDate(line.expiry)} · {raw(line) || "0"} / {line.expected} {line.baseUnit} · +{line.scanFactors[choice.code] ?? 1}</span>
            </button>
          ))}
        </div>
      </Modal>
      <Confirm
        open={confirm === "reload"}
        title="Saqlangan holatga qaytasizmi?"
        text="Shu oynadagi saqlanmagan miqdorlar o‘rniga serverdagi oxirgi sanoq olinadi."
        onCancel={() => setConfirm(null)}
        confirmLabel="Yangilash"
        onConfirm={async () => {
          try {
            const latest = await api.get<Count>(`/api/counts/${id}`);
            setData(latest);
            setValues({});
            setSaveError(null);
            setConfirm(null);
            onChanged();
          } catch (e) { toast((e as Error).message, "bad"); }
        }}
      />
      <Modal open={adding} onClose={() => setAdding(false)} title="Roʻyxatga tovar qoʻshish">
        <p className="mb-3 text-[13px] text-muted">Tizimda qoldigʻi yoʻq, lekin javonda topilgan tovar (yoki yangi partiyasi). Tovarning soʻnggi kirim tannarxi olinadi.</p>
        <ProductSearch autoFocus onPick={(p) => addProduct(p.id)} />
      </Modal>
      <Confirm
        open={confirm === "close"}
        title="Inventarizatsiyani yakunlaysizmi?"
        text={`${totals.counted} / ${all.length} qator sanaldi, ${totals.diffs} tasida farq bor (kamomad ≈ ${formatPrice(totals.shortage)}, ortiqcha ≈ ${formatPrice(totals.surplus)}). Qoldiqlar sanalgan miqdorga tuzatiladi va buxgalteriyada provodka yoziladi. Buni qaytarib boʻlmaydi.`}
        onCancel={() => setConfirm(null)}
        confirmLabel="Yakunlash"
        onConfirm={async () => {
          try {
            setData(await api.post<Count>(`/api/counts/${id}/close?revision=${data?.revision}`));
            setConfirm(null);
            onChanged();
            toast("Inventarizatsiya yakunlandi");
          } catch (e) {
            toast((e as Error).message, "bad");
          }
        }}
      />
      <Confirm
        open={confirm === "cancel"}
        danger
        title="Bekor qilasizmi?"
        text="Kiritilgan sanoqlar hisobga olinmaydi, qoldiqlar oʻzgarmaydi."
        onCancel={() => setConfirm(null)}
        confirmLabel="Bekor qilish"
        onConfirm={async () => {
          try {
            await api.post(`/api/counts/${id}/cancel?revision=${data?.revision}`);
            onChanged();
            onClose();
          } catch (e) {
            toast((e as Error).message, "bad");
          }
        }}
      />
    </Modal>
  );
}

function SheetStat({ label, value, tone, children }: { label: string; value: string; tone?: "ok" | "bad" | "warn"; children?: React.ReactNode }) {
  return (
    <div className="neu-inset min-w-0 rounded-2xl px-4 py-3">
      <p className="text-[12px] text-muted">{label}</p>
      <p className={cn("text-price mt-2 wrap-anywhere text-[19px] font-semibold", tone === "ok" && "text-ok", tone === "bad" && "text-sale", tone === "warn" && "text-warn")}>{value}</p>
      {children}
    </div>
  );
}
