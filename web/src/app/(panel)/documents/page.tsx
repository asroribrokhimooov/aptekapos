"use client";

import { useEffect, useMemo, useState } from "react";
import { Download, Eye, FileArchive, FilePlus2, FileText, ImageIcon, Pencil, Search, ShieldCheck, Trash2 } from "lucide-react";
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
  const [q, setQ] = useState("");
  const query = useDebounced(q);
  const meta = useData(() => api.get<Meta>("/api/documents/meta"), []);
  const list = useData(() => api.get<{ items: Doc[]; expiring: number }>("/api/documents", { category, q: query }), [category, query]);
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
        {viewable(d.mime) && (
          <Button variant={big ? "primary" : "soft"} className="h-9 px-3" onClick={() => setView(d)} aria-label="Koʻrish">
            <Eye /> {big && "Koʻrsatish"}
          </Button>
        )}
        <Button variant="soft" className="h-9 px-3" onClick={() => download(`/api/documents/${d.id}/file`, undefined, d.fileName).catch((e) => toast((e as Error).message, "bad"))} aria-label="Yuklab olish">
          <Download />
        </Button>
        {!big && (
          <>
            <Button variant="soft" className="h-9 px-3" onClick={() => setEdit(d)} aria-label="Tahrirlash">
              <Pencil />
            </Button>
            {canDelete && (
              <Button variant="soft" className="h-9 px-3" onClick={() => setRemove(d)} aria-label="Oʻchirish">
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
        description="Korxona ustavi, taʼsischilar hujjatlari, shartnomalar, litsenziyalar — tekshiruv kelganda darhol koʻrsatish uchun. Fayllar bazada saqlanadi va zaxira nusxaga kiradi"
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
        <div className="relative min-w-60 flex-1">
          <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
          <Input aria-label="Nomi, raqami yoki tomon boʻyicha qidirish" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Nomi, raqami yoki tomon boʻyicha qidirish" className="pl-11" />
        </div>
        <Select value={category} onChange={(e) => setCategory(e.target.value)} className="h-11 w-72" aria-label="Hujjat turi">
          <option value="">Barcha turlar</option>
          {meta.data?.categories.map((c) => (
            <option key={c.value} value={c.value}>
              {c.label}
            </option>
          ))}
        </Select>
      </div>
      {!!list.data?.expiring && <p className="mb-4 text-[13px] text-brass">{list.data.expiring} ta hujjatning amal qilish muddati tugagan yoki 30 kun ichida tugaydi — yangilashni unutmang.</p>}
      <ErrorNote message={list.error} />
      {list.loading && !list.data ? (
        <Loading />
      ) : groups.length === 0 ? (
        <Empty>{q || category ? "Hech narsa topilmadi" : "Hali hujjat yuklanmagan. «Hujjat qoʻshish» tugmasi bilan ustav, guvohnoma, litsenziya va shartnomalarni yuklang (PDF yoki rasm)."}</Empty>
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
      )}

      {edit && meta.data && (
        <DocForm
          doc={edit === "new" ? null : edit}
          meta={meta.data}
          defaultCategory={category}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            list.reload();
          }}
        />
      )}
      {view && <Viewer doc={view} onClose={() => setView(null)} />}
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

function Viewer({ doc, onClose }: { doc: Doc; onClose: () => void }) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let alive = true;
    let made: string | null = null;
    fetchFile(`/api/documents/${doc.id}/file`, { inline: true }, doc.fileName).then(
      ({ blob }) => {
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
    <Modal open wide="xl" onClose={onClose} title={doc.title} className="max-w-[min(1200px,96vw)]">
      <ErrorNote message={error} />
      {!url && !error && <Loading />}
      {url && doc.mime.startsWith("image/") && (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={url} alt={doc.title} className="mx-auto max-h-[78vh] rounded-xl object-contain" />
      )}
      {url && doc.mime === "application/pdf" && <iframe src={url} title={doc.title} className="h-[78vh] w-full rounded-xl border border-line bg-white" />}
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
