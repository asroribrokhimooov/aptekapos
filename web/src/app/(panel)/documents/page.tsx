"use client";

import { useEffect, useMemo, useState } from "react";
import { ChevronRight, Download, Eye, FileArchive, FilePlus2, FileText, ImageIcon, Pencil, Search, ShieldCheck, Trash2 } from "lucide-react";
import { api, download, fetchFile } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { cn, formatDate } from "@/lib/utils";
import { Badge, Button, Confirm, DateInput, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Select, Textarea, useToast } from "@/components/ui";

type Doc = {
  id: number;
  category: string;
  categoryLabel: string;
  title: string;
  number: string;
  docDate: string | null;
  validUntil: string | null;
  expiresIn: number | null;
  party: string;
  note: string;
  fileName: string;
  mime: string;
  size: number;
  updatedAt: string;
};
type Meta = { categories: { value: string; label: string }[]; maxSize: number };

const kb = (n: number) => (n >= 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const viewable = (mime: string) => mime === "application/pdf" || mime.startsWith("image/");

function Validity({ d }: { d: Doc }) {
  if (d.expiresIn === null) return null;
  if (d.expiresIn < 0) return <Badge tone="bad">Muddati oʻtgan ({formatDate(d.validUntil)})</Badge>;
  if (d.expiresIn <= 30) return <Badge tone="warn">{d.expiresIn} kun qoldi</Badge>;
  return <Badge tone="ok">{formatDate(d.validUntil)} gacha</Badge>;
}

export default function DocumentsPage() {
  const { me } = useSession();
  const toast = useToast();
  const [category, setCategory] = useState("");
  const [folder, setFolder] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const query = useDebounced(q);
  const meta = useData(() => api.get<Meta>("/api/documents/meta"), []);
  const list = useData(() => api.get<{ items: Doc[]; expiring: number }>("/api/documents", { category, q: query }), [category, query]);
  // Papkalar: har bir hujjat turi — bitta papka (bo'shlari ham ko'rinadi, hujjat qo'shish uchun)
  const folders = useMemo(
    () =>
      (meta.data?.categories ?? []).map((c) => {
        const items = (list.data?.items ?? []).filter((d) => d.category === c.value);
        return { ...c, items, expired: items.filter((d) => d.expiresIn !== null && d.expiresIn <= 30).length };
      }),
    [meta.data, list.data],
  );
  const current = folder ? folders.find((f) => f.value === folder) : null;
  const [edit, setEdit] = useState<Doc | "new" | null>(null);
  const [view, setView] = useState<Doc | null>(null);
  const [remove, setRemove] = useState<Doc | null>(null);
  const [inspection, setInspection] = useState(false);
  const [busy, setBusy] = useState(false);
  const canDelete = me?.role === "owner" || me?.role === "manager";

  const groups = useMemo(() => {
    const out: { label: string; items: Doc[] }[] = [];
    for (const d of list.data?.items ?? []) {
      const g = out.find((x) => x.label === d.categoryLabel);
      if (g) g.items.push(d);
      else out.push({ label: d.categoryLabel, items: [d] });
    }
    return out;
  }, [list.data]);

  const pack = async () => {
    setBusy(true);
    try {
      await download("/api/documents-pack.zip", undefined, "hujjatlar.zip");
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const card = (d: Doc, big = false) => (
    <li key={d.id} className={cn("neu-inset flex flex-wrap items-center gap-3 rounded-2xl px-4 py-3", big && "py-4")}>
      <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-raised shadow-soft-sm">{d.mime.startsWith("image/") ? <ImageIcon className="size-5" /> : <FileText className="size-5" />}</span>
      <div className="min-w-0 flex-1">
        <p className={cn("truncate font-medium", big ? "text-[16px]" : "text-[14px]")}>{d.title}</p>
        <p className="truncate text-[12px] text-muted">
          {[d.number && `№ ${d.number}`, d.docDate && formatDate(d.docDate), d.party, `${d.fileName} · ${kb(d.size)}`].filter(Boolean).join(" · ")}
        </p>
      </div>
      <Validity d={d} />
      <div className="flex gap-1.5">
        <>
          <Button variant={big ? "primary" : "soft"} className="h-9 px-3" onClick={() => setView(d)} aria-label={"Koʻrsatish · " + d.fileName}>
            <Eye /> {big && "Koʻrsatish"}
          </Button>
        </>
        <Button variant="soft" className="h-9 px-3" onClick={() => download(`/api/documents/${d.id}/file`, undefined, d.fileName).catch((e) => toast((e as Error).message, "bad"))} aria-label={"Yuklab olish · " + d.fileName}>
          <Download />
        </Button>
        {!big && (
          <>
            <Button variant="soft" className="h-9 px-3" onClick={() => setEdit(d)} aria-label={"Tahrirlash · " + d.fileName}>
              <Pencil />
            </Button>
            {canDelete && (
              <Button variant="soft" className="h-9 px-3" onClick={() => setRemove(d)} aria-label={"Oʻchirish · " + d.fileName}>
                <Trash2 />
              </Button>
            )}
          </>
        )}
      </div>
    </li>
  );

  return (
    <>
      <PageHeader
        title="Hujjatlar"
        description="Korxona ustavi, taʼsischilar hujjatlari, shartnomalar, litsenziyalar — tekshiruv kelganda darhol koʻrsatish uchun. Fayllar serverda saqlanadi va zaxira nusxaga kiradi"
        actions={
          <>
            <Button variant="soft" onClick={() => setInspection(true)} disabled={!list.data?.items.length}>
              <ShieldCheck /> Tekshiruv uchun
            </Button>
            <Button variant="soft" busy={busy} onClick={pack} disabled={!list.data?.items.length}>
              <FileArchive /> Hammasi (ZIP)
            </Button>
            <Button onClick={() => setEdit("new")}>
              <FilePlus2 /> Hujjat qoʻshish
            </Button>
          </>
        }
      />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        {current && (
          <nav className="flex items-center gap-1.5 text-[15px]" aria-label="Papka yoʻli">
            <button type="button" onClick={() => setFolder(null)} className="cursor-pointer rounded-xl px-2 py-1 text-muted hover:bg-sunken hover:text-ink">
              Hujjatlar
            </button>
            <ChevronRight className="size-4 text-muted" />
            <span className="px-1 font-medium">{current.label}</span>
          </nav>
        )}
        <div className="relative min-w-60 flex-1">
          <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
          <Input aria-label="Nomi, raqami yoki tomon boʻyicha qidirish" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nomi, raqami yoki tomon boʻyicha qidirish" className="pl-11" />
        </div>
        {!folder && q && (
          <Select value={category} onChange={(e) => setCategory(e.target.value)} className="h-11 w-72" aria-label="Hujjat turi">
            <option value="">Barcha turlar</option>
            {meta.data?.categories.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </Select>
        )}
      </div>
      {!!list.data?.expiring && <p className="mb-4 text-[13px] text-brass">{list.data.expiring} ta hujjatning amal qilish muddati tugagan yoki 30 kun ichida tugaydi — yangilashni unutmang.</p>}
      <ErrorNote message={list.error} />
      {(list.loading && !list.data) || !meta.data ? (
        <Loading />
      ) : current ? (
        current.items.filter((d) => !query || matches(d, query)).length ? (
          <ul className="flex flex-col gap-2">{current.items.filter((d) => !query || matches(d, query)).map((d) => card(d))}</ul>
        ) : (
          <Empty>
            {query ? "Bu papkada hech narsa topilmadi" : "Papka boʻsh."}{" "}
            <button type="button" className="cursor-pointer text-brass underline" onClick={() => setEdit("new")}>
              Hujjat qoʻshish
            </button>
          </Empty>
        )
      ) : q ? (
        groups.length === 0 ? (
          <Empty>Hech narsa topilmadi</Empty>
        ) : (
          <div className="flex flex-col gap-6">
            {groups.map((g) => (
              <section key={g.label}>
                <h2 className="mb-2 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">
                  {g.label} · {g.items.length}
                </h2>
                <ul className="flex flex-col gap-2">{g.items.map((d) => card(d))}</ul>
              </section>
            ))}
          </div>
        )
      ) : (
        <ul className="grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
          {folders.map((f) => (
            <li key={f.value}>
              <button
                type="button"
                onClick={() => setFolder(f.value)}
                className="group flex w-full cursor-pointer flex-col items-center gap-2 rounded-3xl p-3 text-center transition-colors hover:bg-sunken focus-visible:outline-2 focus-visible:outline-ink"
              >
                <FolderIcon count={f.items.length} />
                <span className="line-clamp-2 text-[14px] leading-snug font-medium">{f.label}</span>
                <span className="flex items-center gap-1.5 text-[12px] text-muted">
                  {f.items.length ? `${f.items.length} ta hujjat` : "boʻsh"}
                  {f.expired > 0 && <Badge tone="warn">{f.expired} muddat</Badge>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {edit && meta.data && (
        <DocForm
          doc={edit === "new" ? null : edit}
          meta={meta.data}
          defaultCategory={folder ?? category}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            list.reload();
          }}
        />
      )}
      {inspection && (
        <Modal open wide="xl" onClose={() => setInspection(false)} title="Tekshiruv uchun hujjatlar">
          <p className="mb-4 text-[13px] text-muted">Kerakli hujjatni «Koʻrsatish» tugmasi bilan toʻliq ekranda oching. Hammasini bitta faylda berish uchun — «Hammasi (ZIP)».</p>
          <div className="flex flex-col gap-5">
            {groups.map((g) => (
              <section key={g.label}>
                <h3 className="mb-2 text-[13px] font-medium">{g.label}</h3>
                <ul className="flex flex-col gap-2">{g.items.map((d) => card(d, true))}</ul>
              </section>
            ))}
          </div>
        </Modal>
      )}
      {view && <Viewer key={view.id} doc={view} onClose={() => setView(null)} />}
      <Confirm
        open={!!remove}
        danger
        title="Hujjat oʻchirilsinmi?"
        text={remove ? `«${remove.title}» va uning fayli butunlay oʻchiriladi.` : ""}
        confirmLabel="Oʻchirish"
        onCancel={() => setRemove(null)}
        onConfirm={async () => {
          if (!remove) return;
          try {
            await api.del(`/api/documents/${remove.id}`);
            toast("Oʻchirildi");
            list.reload();
          } catch (e) {
            toast((e as Error).message, "bad");
          }
          setRemove(null);
        }}
      />
    </>
  );
}

function matches(d: Doc, q: string) {
  const t = q.toLowerCase();
  return [d.title, d.number, d.party, d.note, d.fileName].some((x) => x?.toLowerCase().includes(t));
}

/** Papka belgisi: to'q orqa qism, ichida oq varaqlar, oldida xira (shisha) qopqoq. */
function FolderIcon({ count }: { count: number }) {
  const papers = Math.min(count, 3);
  return (
    <span className="ub-folder relative block h-[104px] w-[132px] transition-transform duration-300 ease-[var(--ease-out-soft)] group-hover:-translate-y-0.5" aria-hidden>
      {/* orqa qism + quloqcha */}
      <span className="absolute top-1 left-3 h-5 w-14 rounded-t-[10px] bg-blue-600" />
      <span className="absolute inset-x-2 top-4 bottom-2 rounded-[16px] bg-gradient-to-b from-blue-500 to-blue-700 shadow-[0_8px_18px_-8px_rgba(0,0,0,0.45)] dark:from-[#48484a] dark:to-[#2c2c2e]" />
      {/* varaqlar */}
      {Array.from({ length: papers }, (_, i) => (
        <span
          key={i}
          className="ub-paper absolute top-[18px] h-[62px] w-[58px] rounded-[6px] bg-white shadow-[0_1px_3px_rgba(0,0,0,0.18)] transition-transform duration-300 group-hover:-translate-y-1.5"
          style={{ left: 30 + i * 18, transform: `rotate(${(i - (papers - 1) / 2) * 7}deg)`, transitionDelay: `${i * 40}ms` }}
        >
          <span className="mx-2 mt-2.5 block h-[3px] rounded bg-neutral-300" />
          <span className="mx-2 mt-1.5 block h-[3px] w-3/4 rounded bg-neutral-300" />
          <span className="mx-2 mt-1.5 block h-[3px] rounded bg-neutral-300" />
          <span className="mx-2 mt-1.5 block h-[3px] w-1/2 rounded bg-neutral-300" />
        </span>
      ))}
      {/* oldingi shisha qopqoq */}
      <span
        className="ub-cover absolute inset-x-0 bottom-0 h-[64px] rounded-[16px] border border-white/45 bg-gradient-to-b from-white/55 to-white/30 dark:border-white/20 dark:from-white/30 dark:to-white/15"
        style={{ clipPath: "polygon(0 14%, 58% 14%, 66% 0, 100% 0, 100% 100%, 0 100%)" }}
      />
      {count > 0 && (
        <span className="absolute right-2 bottom-2 grid min-w-6 place-items-center rounded-full bg-ink/80 px-1.5 text-[11px] leading-5 font-semibold text-inverse">{count}</span>
      )}
    </span>
  );
}

type Preview = { formulas?: boolean; text?: string; rows?: string[][]; sheets?: {name: string; rows: string[][]}[]; limited?: boolean };

function Viewer({ doc, onClose }: { doc: Doc; onClose: () => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [sheet, setSheet] = useState(0);
  const rows = preview?.sheets?.[sheet]?.rows ?? preview?.rows;
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    if (!viewable(doc.mime)) {
      api.get<Preview>("/api/documents/" + doc.id + "/preview").then(
        data => { if (alive) setPreview(data); },
        (e: Error) => { if (alive) setError(e.message); },
      );
      return () => { alive = false; };
    }
    let made: string | null = null;
    fetchFile(`/api/documents/${doc.id}/file`, { inline: true }, doc.fileName).then(
      ({ blob }) => {
        if (!alive) return;
        made = URL.createObjectURL(new Blob([blob], { type: doc.mime }));
        if (alive) setUrl(made);
      },
      (e: Error) => alive && setError(e.message),
    );
    return () => {
      alive = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [doc]);
  return (
    <Modal open wide="xl" onClose={onClose} title={doc.title} className="max-w-[min(1200px,96vw)]"
      footer={<>
        <Button variant="soft" onClick={onClose}>Yopish</Button>
        <Button onClick={() => download("/api/documents/" + doc.id + "/file", undefined, doc.fileName).catch((e: Error) => setError(e.message))}><Download /> Asl fayl</Button>
      </>}>
      <p className="mb-3 text-sm text-muted wrap-anywhere">{doc.fileName} · {kb(doc.size)}</p>
      <ErrorNote message={error} />
      {!url && !preview && !error && <Loading />}
      {preview?.formulas && <p className="mb-3 text-sm text-muted">Formulalar matn sifatida ko‘rsatiladi. Hisoblangan natijalarni asl faylda tekshiring.</p>}
      {preview?.limited && <p className="mb-3 text-sm text-warn">Hujjatning bir qismi ko‘rsatilmoqda. To‘liq tarkib asl faylda.</p>}
      {preview?.text !== undefined && <div className="mx-auto max-w-3xl rounded-2xl border border-line p-6 leading-relaxed whitespace-pre-wrap wrap-anywhere">{preview.text || "Hujjatda o‘qiladigan matn topilmadi."}</div>}
      {preview?.sheets && <Select className="mb-4" aria-label="Jadval varag‘i" value={sheet} onChange={e => setSheet(Number(e.target.value))}>
        {preview.sheets.map((s,i) => <option value={i} key={i}>{s.name}</option>)}
      </Select>}
      {rows && (rows.length ? <div className="overflow-auto rounded-xl border border-line" tabIndex={0}>
        <table className="w-full text-left text-sm"><tbody>
          {rows.map((row,i) => <tr key={i} className="odd:bg-sunken">{row.map((cell,j) =>
            <td key={j} className="min-w-24 border-r border-line px-3 py-2 wrap-anywhere">{cell}</td>)}</tr>)}
        </tbody></table>
      </div> : <Empty>Ko‘rsatiladigan yozuv topilmadi.</Empty>)}
      {url && doc.mime.startsWith("image/") && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={url} alt={doc.title} className="mx-auto max-h-[65vh] rounded-xl object-contain" />
      )}
      {url && doc.mime === "application/pdf" && <iframe src={url} title={doc.title} className="h-[65vh] w-full rounded-xl border border-line bg-white" />}
    </Modal>
  );
}

function DocForm({ doc, meta, defaultCategory, onClose, onSaved }: { doc: Doc | null; meta: Meta; defaultCategory: string; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [f, setF] = useState({
    category: doc?.category ?? (defaultCategory || meta.categories[0]?.value || "other"),
    title: doc?.title ?? "",
    number: doc?.number ?? "",
    docDate: doc?.docDate ?? "",
    validUntil: doc?.validUntil ?? "",
    party: doc?.party ?? "",
    note: doc?.note ?? "",
  });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f, v: string) => setF((s) => ({ ...s, [k]: v }));
  const tooBig = file && file.size > meta.maxSize;

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = new FormData();
      for (const [k, v] of Object.entries(f)) if (v) body.append(k, v);
      if (!f.title && doc) body.append("title", doc.title);
      if (file) body.append("file", file);
      await api.post(doc ? `/api/documents/${doc.id}` : "/api/documents", body);
      toast(doc ? "Saqlandi" : "Hujjat yuklandi");
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title={doc ? "Hujjatni tahrirlash" : "Yangi hujjat"}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} disabled={(!doc && !file) || !!tooBig || (!!doc && !f.title.trim())} onClick={save}>
            Saqlash
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Hujjat turi">
          <Select value={f.category} onChange={(e) => set("category", e.target.value)}>
            {meta.categories.map((c) => (
              <option key={c.value} value={c.value}>
                {c.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Nomi" hint={doc ? undefined : "Boʻsh qolsa — fayl nomi"}>
          <Input value={f.title} onChange={(e) => set("title", e.target.value)} placeholder="Masalan: Korxona ustavi (2024-yil tahriri)" />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Raqami">
            <Input value={f.number} onChange={(e) => set("number", e.target.value)} />
          </Field>
          <Field label="Sanasi">
            <DateInput value={f.docDate} onChange={(v) => set("docDate", v)} />
          </Field>
          <Field label="Amal qilish muddati" hint="Litsenziya, shartnoma uchun — tugashidan 30 kun oldin ogohlantiradi">
            <DateInput value={f.validUntil} onChange={(v) => set("validUntil", v)} />
          </Field>
          <Field label="Tomon / bergan idora">
            <Input value={f.party} onChange={(e) => set("party", e.target.value)} placeholder="Kontragent, taʼsischi yoki idora" />
          </Field>
        </div>
        <Field label="Izoh">
          <Textarea value={f.note} onChange={(e) => set("note", e.target.value)} rows={2} />
        </Field>
        <Field label={doc ? "Faylni almashtirish (ixtiyoriy)" : "Fayl"} hint={`PDF, rasm (JPG, PNG), Word, Excel yoki ZIP — ${kb(meta.maxSize)} gacha`} error={tooBig ? "Fayl juda katta" : null}>
          <Input type="file" accept=".pdf,.jpg,.jpeg,.png,.webp,.gif,.doc,.docx,.xls,.xlsx,.odt,.txt,.zip" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        </Field>
        {doc && !file && <p className="text-[12px] text-muted">Hozirgi fayl: {doc.fileName}</p>}
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
