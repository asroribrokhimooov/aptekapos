"use client";

import { useMemo, useRef, useState } from "react";
import { CheckCircle2, Plus, ScanLine, Search, XCircle } from "lucide-react";
import { useSession } from "@/lib/session";
import { api, type Category } from "@/lib/api";
import { useData } from "@/lib/use-data";
import { cn, formatDate, formatDateTime, formatNumber, formatPrice } from "@/lib/utils";
import { Badge, Button, Card, Confirm, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Segmented, Table, Td, Th, useToast } from "@/components/ui";

type CountLine = { id: number; productId: number; product: string; baseUnit: string; batchId: number; batchNo: string; expiry: string | null; expected: number; counted: number | null; diff: number | null; diffCost: number | null; barcodes: string[] };
type Count = { id: number; number: string; status: "open" | "closed" | "cancelled"; scope: string; note: string; shortageCost: number; surplusCost: number; createdAt: string; closedAt: string | null; linesCount: number; countedCount: number; lines?: CountLine[] };

const statusLabel = { open: "Ochiq", closed: "Yopilgan", cancelled: "Bekor" } as const;

export default function CountsPage() {
  const { can } = useSession();
  const toast = useToast();
  const list = useData(() => api.get<Count[]>("/api/counts"), []);
  const cats = useData(() => api.get<Category[]>("/api/categories"), []);
  const [creating, setCreating] = useState(false);
  const [categoryId, setCategoryId] = useState("");
  const [note, setNote] = useState("");
  const [openId, setOpenId] = useState<number | null>(null);
  const hasOpen = list.data?.some((c) => c.status === "open");

  return (
    <>
      <PageHeader
        title="Inventarizatsiya"
        description="Ombordagi haqiqiy qoldiqni sanash, kamomad va ortiqchani aniqlash"
        actions={
          can("stock-write") && (
            <Button disabled={hasOpen} onClick={() => setCreating(true)}>
              <Plus /> Yangi inventarizatsiya
            </Button>
          )
        }
      />
      <Card>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.length ? (
          <Empty>Hali inventarizatsiya oʻtkazilmagan</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Raqam</Th>
                <Th>Sana</Th>
                <Th>Qamrov</Th>
                <Th right>Sanaldi</Th>
                <Th right>Kamomad</Th>
                <Th right>Ortiqcha</Th>
                <Th>Holat</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((c) => (
                <tr key={c.id} onClick={() => c.status !== "cancelled" && setOpenId(c.id)} className="cursor-pointer hover:bg-sunken/60">
                  <Td className="text-price font-medium">{c.number}</Td>
                  <Td className="whitespace-nowrap text-muted">{formatDateTime(c.createdAt)}</Td>
                  <Td>{c.scope}</Td>
                  <Td right>
                    {c.countedCount} / {c.linesCount}
                  </Td>
                  <Td right className={c.shortageCost ? "text-sale" : ""}>
                    {formatNumber(c.shortageCost)}
                  </Td>
                  <Td right className={c.surplusCost ? "text-ok" : ""}>
                    {formatNumber(c.surplusCost)}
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
          <Button
            onClick={async () => {
              try {
                const c = await api.post<Count>("/api/counts", { categoryId: Number(categoryId) || null, note });
                setCreating(false);
                list.reload();
                setOpenId(c.id);
              } catch (e) {
                toast((e as Error).message, "bad");
              }
            }}
          >
            Boshlash
          </Button>
        }
      >
        <p className="mb-4 text-[14px] text-muted">Tizimdagi qoldiq (partiyalar boʻyicha) roʻyxatga olinadi. Sanash davomida sotuvni toʻxtatish tavsiya etiladi.</p>
        <div className="flex flex-col gap-3">
          <Field label="Qamrov">
            <select value={categoryId} onChange={(e) => setCategoryId(e.target.value)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
              <option value="">Butun ombor</option>
              {cats.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Izoh">
            <Input value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        </div>
      </Modal>
      {openId && (
        <CountSheet
          id={openId}
          onClose={() => setOpenId(null)}
          onChanged={list.reload}
        />
      )}
    </>
  );
}

function CountSheet({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const toast = useToast();
  const { data, error, setData } = useData(() => api.get<Count>(`/api/counts/${id}`), [id]);
  const [values, setValues] = useState<Record<number, string>>({});
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "todo" | "diff">("all");
  const [scan, setScan] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<"close" | "cancel" | null>(null);
  const refs = useRef<Record<number, HTMLInputElement | null>>({});

  const open = data?.status === "open";
  const value = (l: CountLine) => (values[l.id] !== undefined ? values[l.id] : l.counted === null ? "" : String(l.counted));

  const lines = useMemo(() => {
    const term = q.trim().toLowerCase();
    return (data?.lines ?? []).filter((l) => {
      if (term && !l.product.toLowerCase().includes(term) && !l.batchNo.toLowerCase().includes(term)) return false;
      const v = values[l.id] !== undefined ? values[l.id] : l.counted;
      if (filter === "todo") return v === null || v === "";
      if (filter === "diff") return v !== null && v !== "" && Number(v) !== l.expected;
      return true;
    });
  }, [data, q, filter, values]);

  const save = async () => {
    const changed = Object.entries(values).map(([k, v]) => ({ id: Number(k), counted: v === "" ? null : Number(v) }));
    if (!changed.length) return data;
    setBusy(true);
    try {
      const r = await api.patch<Count>(`/api/counts/${id}`, { lines: changed });
      setData(r);
      setValues({});
      onChanged();
      return r;
    } catch (e) {
      toast((e as Error).message, "bad");
      return null;
    } finally {
      setBusy(false);
    }
  };

  const onScan = (code: string) => {
    const line = data?.lines?.find((l) => l.barcodes.includes(code));
    if (!line) return toast(`«${code}» topilmadi`, "bad");
    const el = refs.current[line.id];
    el?.focus();
    el?.select();
  };

  const totals = (data?.lines ?? []).reduce(
    (a, l) => {
      const v = value(l);
      if (v === "") return a;
      const d = Number(v) - l.expected;
      return { counted: a.counted + 1, diffs: a.diffs + (d !== 0 ? 1 : 0) };
    },
    { counted: 0, diffs: 0 },
  );

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={data ? `Inventarizatsiya ${data.number} · ${data.scope}` : "Inventarizatsiya"}
      footer={
        open && (
          <>
            <Button variant="danger" className="mr-auto" onClick={() => setConfirm("cancel")}>
              <XCircle /> Bekor qilish
            </Button>
            <Button variant="soft" busy={busy} disabled={!Object.keys(values).length} onClick={save}>
              Saqlash
            </Button>
            <Button
              onClick={async () => {
                if (await save()) setConfirm("close");
              }}
            >
              <CheckCircle2 /> Yakunlash
            </Button>
          </>
        )
      }
    >
      <ErrorNote message={error} />
      {!data ? (
        <Loading />
      ) : (
        <>
          {data.status === "closed" && (
            <div className="mb-4 grid grid-cols-2 gap-3">
              <div className="neu-inset rounded-2xl p-4">
                <p className="text-[12px] text-muted">Kamomad (tannarx)</p>
                <p className="text-price text-title mt-1 text-[22px] text-sale">{formatPrice(data.shortageCost)}</p>
              </div>
              <div className="neu-inset rounded-2xl p-4">
                <p className="text-[12px] text-muted">Ortiqcha (tannarx)</p>
                <p className="text-price text-title mt-1 text-[22px] text-ok">{formatPrice(data.surplusCost)}</p>
              </div>
            </div>
          )}
          <div className="mb-3 flex flex-wrap items-center gap-3">
            {open && (
              <form
                className="relative min-w-56"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (scan.trim()) onScan(scan.trim());
                  setScan("");
                }}
              >
                <ScanLine className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
                <Input aria-label="Shtrix-kodni skanerlang" autoFocus value={scan} onChange={(e) => setScan(e.target.value)} placeholder="Shtrix-kodni skanerlang" className="h-11 pl-11" />
              </form>
            )}
            <div className="relative min-w-48 flex-1">
              <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
              <Input aria-label="Tovar yoki partiya" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tovar yoki partiya" className="h-11 pl-11" />
            </div>
            <Segmented
              label="Filtr"
              value={filter}
              onChange={setFilter}
              options={[
                { value: "all", label: `Hammasi ${data.lines?.length ?? 0}` },
                { value: "todo", label: `Sanalmagan ${(data.lines?.length ?? 0) - totals.counted}` },
                { value: "diff", label: `Farqli ${totals.diffs}` },
              ]}
            />
          </div>
          <Table>
            <thead>
              <tr>
                <Th>Tovar</Th>
                <Th>Partiya</Th>
                <Th>Muddati</Th>
                <Th right>Tizimda</Th>
                <Th right>Sanaldi</Th>
                <Th right>Farq</Th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => {
                const v = value(l);
                const diff = v === "" ? null : Number(v) - l.expected;
                return (
                  <tr key={l.id}>
                    <Td className="font-medium">{l.product}</Td>
                    <Td className="text-muted">{l.batchNo || "—"}</Td>
                    <Td className="whitespace-nowrap">{formatDate(l.expiry)}</Td>
                    <Td right>
                      {formatNumber(l.expected)} <span className="text-[12px] text-muted">{l.baseUnit}</span>
                    </Td>
                    <Td right>
                      {open ? (
                        <Input
                          aria-label="Haqiqiy qoldiq"
                          ref={(el) => {
                            refs.current[l.id] = el;
                          }}
                          inputMode="numeric"
                          value={v}
                          onChange={(e) => setValues({ ...values, [l.id]: e.target.value.replace(/\D/g, "") })}
                          onKeyDown={(e) => {
                            if (e.key === "Enter") {
                              const idx = lines.findIndex((x) => x.id === l.id);
                              refs.current[lines[idx + 1]?.id]?.focus();
                            }
                          }}
                          placeholder="—"
                          className="text-price ml-auto h-10 w-24 text-right"
                        />
                      ) : (
                        (l.counted ?? "—")
                      )}
                    </Td>
                    <Td right className={cn(diff !== null && diff < 0 && "text-sale", diff !== null && diff > 0 && "text-ok")}>
                      {diff === null ? "—" : `${diff > 0 ? "+" : ""}${diff}`}
                      {!open && l.diffCost ? <span className="block text-[12px]">{formatNumber(l.diffCost)} soʻm</span> : null}
                    </Td>
                  </tr>
                );
              })}
            </tbody>
          </Table>
          {open && <p className="mt-3 text-[12px] text-muted">Sanalmagan qatorlar oʻzgarishsiz qoladi (tizimdagi qoldiq toʻgʻri deb hisoblanadi). Yakunlanganda kamomad zararga, ortiqcha daromadga yoziladi.</p>}
        </>
      )}
      <Confirm
        open={confirm === "close"}
        title="Inventarizatsiyani yakunlaysizmi?"
        text={`${totals.counted} qator sanaldi, ${totals.diffs} tasida farq bor. Qoldiqlar sanalgan miqdorga tuzatiladi va buxgalteriyada provodka yoziladi.`}
        onCancel={() => setConfirm(null)}
        confirmLabel="Yakunlash"
        onConfirm={async () => {
          try {
            setData(await api.post<Count>(`/api/counts/${id}/close`));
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
        text="Kiritilgan sanoqlar saqlanmaydi, qoldiqlar oʻzgarmaydi."
        onCancel={() => setConfirm(null)}
        confirmLabel="Bekor qilish"
        onConfirm={async () => {
          try {
            await api.post(`/api/counts/${id}/cancel`);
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
