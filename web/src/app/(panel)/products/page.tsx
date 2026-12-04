"use client";

import { useRef, useState } from "react";
import { Download, FileUp, Plus, Search, Tags, Trash2 } from "lucide-react";
import { api, ApiError, download, type Category, type Paged, type Product } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { cn, formatDate, formatNumber, formatPrice, qtyWithPacks } from "@/lib/utils";
import { Badge, Button, Card, Confirm, Empty, ErrorNote, Field, Input, Loading, Modal, MoneyInput, PageHeader, Pager, Segmented, Textarea, Toggle, useToast } from "@/components/ui";
import { ProductCard, QuickProduct, UNIT_CHOICES } from "@/components/product-tools";
import { ImagePicker, ProductThumb, saveProductImage, type ProductImageData } from "@/components/product-image";

/** Ixtiyoriy butun son: bo'sh — null; harorat uchun minus ham mumkin. */
const optInt = (raw: string): number | null => {
  const t = raw.replace(/\D/g, "").slice(0, 4);
  return t === "" ? null : Number(t);
};
/** Harorat matni: «-18», «+2», «8» → son yoki null (yozish jarayonida «-» qoldiriladi). */
const tempText = (raw: string) => raw.replace(/[^\d+-]/g, "").replace(/(?!^)[+-]/g, "").slice(0, 4);
const tempValue = (t: string): number | null => (/^[+-]?\d+$/.test(t) ? Number(t) : null);

const ANIMALS = ["qoramol", "qoʻy-echki", "parranda", "it", "mushuk", "ot", "quyon", "baliq", "asalari"];

export default function ProductsPage() {
  const { can } = useSession();
  const toast = useToast();
  const write = can("products-write");
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 300);
  const [categoryId, setCategoryId] = useState("");
  const [filter, setFilter] = useState("");
  const [status, setStatus] = useState("active");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const [quick, setQuick] = useState(false);
  const [viewing, setViewing] = useState<Product | null>(null);
  const [cats, setCats] = useState(false);
  const [importing, setImporting] = useState(false);

  const categories = useData(() => api.get<Category[]>("/api/categories"), []);
  const list = useData(() => api.get<Paged<Product>>("/api/products", { q: dq, categoryId, filter, status, page, size: 50 }), [dq, categoryId, filter, status, page]);

  const open = async (p: Product) => {
    try {
      setViewing(await api.get<Product>(`/api/products/${p.id}`));
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  return (
    <>
      <PageHeader
        title="Tovarlar"
        description="Dori va veterinariya mahsulotlari katalogi: birliklar, narxlar, shtrix-kodlar"
        actions={
          <>
            <Button variant="soft" onClick={() => download("/api/products-export.xlsx", { q: dq, categoryId }, "tovarlar.xlsx").catch((e) => toast(e.message, "bad"))}>
              <Download /> Excel
            </Button>
            {write && (
              <>
                <Button variant="soft" onClick={() => setCats(true)}>
                  <Tags /> Kategoriyalar
                </Button>
                <Button variant="soft" onClick={() => setImporting(true)}>
                  <FileUp /> Import
                </Button>
                <Button onClick={() => setQuick(true)}>
                  <Plus /> Yangi tovar
                </Button>
              </>
            )}
          </>
        }
      />
      <Card>
        <div className="mb-4 flex flex-wrap gap-3">
          <div className="relative min-w-60 flex-1">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Nom, kod, modda, ishlab chiqaruvchi yoki shtrix-kod"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setPage(1);
              }}
              placeholder="Nom, kod, modda, ishlab chiqaruvchi yoki shtrix-kod"
              className="pl-11"
            />
          </div>
          <select value={categoryId} onChange={(e) => (setCategoryId(e.target.value), setPage(1))} className="neu-inset h-12 rounded-2xl px-4 text-[14px]" aria-label="Kategoriya">
            <option value="">Barcha kategoriyalar</option>
            {categories.data?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
          <select value={status} onChange={(e) => (setStatus(e.target.value), setPage(1))} className="neu-inset h-12 rounded-2xl px-4 text-[14px]" aria-label="Holat">
            <option value="active">Faol</option>
            <option value="inactive">Arxiv</option>
            <option value="all">Hammasi</option>
          </select>
        </div>
        <Segmented
          className="mb-4"
          label="Filtr"
          value={filter}
          onChange={(v) => (setFilter(v), setPage(1))}
          options={[
            { value: "", label: "Hammasi" },
            { value: "instock", label: "Omborda bor" },
            { value: "low", label: "Kam qolgan" },
            { value: "out", label: "Tugagan" },
            { value: "expired", label: "Muddati oʻtgan bor" },
          ]}
        />
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.items.length ? (
          <Empty>{q ? "Hech narsa topilmadi" : "Tovar yoʻq. «Yangi tovar» tugmasi yoki Excel import orqali qoʻshing"}</Empty>
        ) : (
          <>
            {/* Har bir qator: rasm, nom, qoldiq, sotish narxi. Bosilsa — to'liq tafsilot */}
            <div className="hidden grid-cols-[48px_minmax(0,1fr)_minmax(160px,auto)_150px] gap-4 px-4 pb-2 text-[12px] font-medium tracking-[0.04em] text-muted uppercase md:grid">
              <span />
              <span>Tovar</span>
              <span className="text-right">Qoldiq</span>
              <span className="text-right">Sotish narxi</span>
            </div>
            <ul className="flex flex-col gap-1.5">
              {list.data.items.map((p) => {
                const def = p.units.find((u) => u.isDefault) ?? p.units[0];
                const out = p.stock.sellable === 0;
                return (
                  <li key={p.id}>
                    <button
                      type="button"
                      onClick={() => open(p)}
                      className="neu-inset grid w-full cursor-pointer grid-cols-[48px_1fr_auto] items-center gap-x-4 gap-y-1 rounded-2xl px-4 py-2.5 text-left transition-colors hover:bg-raised md:grid-cols-[48px_minmax(0,1fr)_minmax(160px,auto)_150px]"
                    >
                      <ProductThumb src={p.thumb} name={p.name} className={cn(!p.isActive && "opacity-50")} />
                      <span className="min-w-0">
                        <span className="flex flex-wrap items-center gap-1.5 text-[14.5px] font-medium">
                          <span className="truncate">{p.name}</span>
                          {p.prescription && <Badge tone="warn">Retsept</Badge>}
                          {p.marked && <Badge>Markirovka</Badge>}
                          {!p.isActive && <Badge>arxiv</Badge>}
                        </span>
                        <span className="block truncate text-[12px] text-muted">{[p.category, p.activeSubstance, p.manufacturer, p.code].filter(Boolean).join(" · ") || "—"}</span>
                      </span>
                      <span className="row-start-2 col-start-2 text-[13px] md:row-start-auto md:col-start-auto md:text-right">
                        <span className={cn("font-medium", out ? "text-sale" : p.lowStock ? "text-warn" : "")}>{out ? "Tugagan" : qtyWithPacks(p.stock.sellable, p.baseUnit, p.units)}</span>
                        {p.stock.expired > 0 ? (
                          <span className="ml-2 text-[12px] text-sale md:ml-0 md:block">{p.stock.expired} muddati oʻtgan</span>
                        ) : (
                          p.stock.nearestExpiry && <span className="ml-2 text-[12px] text-muted md:ml-0 md:block">muddat {formatDate(p.stock.nearestExpiry)}</span>
                        )}
                      </span>
                      <span className="row-span-2 text-right md:row-span-1">
                        <span className="text-price block text-[15.5px] font-semibold">{formatNumber(def?.price)}</span>
                        <span className="block text-[12px] text-muted">
                          soʻm / {def?.name}
                          {can("reports") && p.lastCost && def?.price ? ` · +${Math.round(((def.price - p.lastCost * def.factor) / (p.lastCost * def.factor)) * 100)}%` : ""}
                        </span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
            <Pager page={page} size={50} total={list.data.total} onPage={setPage} />
          </>
        )}
      </Card>

      {quick && (
        <QuickProduct
          categories={categories.data ?? []}
          onClose={() => setQuick(false)}
          onSaved={() => list.reload()}
          onAdvanced={() => {
            setQuick(false);
            setEditing("new");
          }}
        />
      )}
      {viewing && !editing && (
        <ProductCard
          product={viewing}
          canWrite={write}
          showCost={can("reports") || write}
          onClose={() => setViewing(null)}
          onChanged={(p) => {
            setViewing(p);
            list.reload();
          }}
          onEdit={() => setEditing(viewing)}
        />
      )}
      {editing && (
        <ProductEditor
          product={editing === "new" ? null : editing}
          categories={categories.data ?? []}
          readOnly={!write}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            setViewing(null);
            list.reload();
            categories.reload();
          }}
        />
      )}
      <CategoriesModal open={cats} onClose={() => setCats(false)} onChanged={categories.reload} items={categories.data ?? []} />
      <ImportModal open={importing} onClose={() => setImporting(false)} onDone={() => list.reload()} />
    </>
  );
}

type UnitForm = { id?: number; name: string; factor: number; price: number; isDefault: boolean };
type Form = Omit<FormBase, "storageMin" | "storageMax"> & { storageMin: string; storageMax: string };
type FormBase = {
  name: string;
  code: string;
  categoryId: number | null;
  manufacturer: string;
  activeSubstance: string;
  animals: string[];
  baseUnit: string;
  ikpuCode: string;
  packageCode: string;
  vatRate: number;
  marked: boolean;
  prescription: boolean;
  storage: string;
  registrationNo: string;
  country: string;
  dosageForm: string;
  storageMin: number | null;
  storageMax: number | null;
  /** Oziq-ovqat uchun hayvon: so'yishgacha / sutgacha kutish (karantin), kun */
  withdrawalMeat: number | null;
  withdrawalMilk: number | null;
  nonReturnable: boolean;
  minStock: number;
  note: string;
  isActive: boolean;
  units: UnitForm[];
  barcodes: { code: string; unit: string | null }[];
};

const empty: Form = {
  name: "",
  code: "",
  categoryId: null,
  manufacturer: "",
  activeSubstance: "",
  animals: [],
  baseUnit: "dona",
  ikpuCode: "",
  packageCode: "",
  vatRate: 0,
  marked: false,
  prescription: false,
  storage: "",
  registrationNo: "",
  country: "",
  dosageForm: "",
  storageMin: "",
  storageMax: "",
  withdrawalMeat: null,
  withdrawalMilk: null,
  nonReturnable: false,
  minStock: 0,
  note: "",
  isActive: true,
  units: [{ name: "dona", factor: 1, price: 0, isDefault: true }],
  barcodes: [],
};

function ProductEditor({ product, categories, readOnly, onClose, onSaved }: { product: Product | null; categories: Category[]; readOnly: boolean; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const { settings } = useSession();
  const [f, setF] = useState<Form>(() =>
    product
      ? {
          name: product.name,
          code: product.code ?? "",
          categoryId: product.categoryId,
          manufacturer: product.manufacturer,
          activeSubstance: product.activeSubstance,
          animals: product.animals,
          baseUnit: product.baseUnit,
          ikpuCode: product.ikpuCode,
          packageCode: product.packageCode,
          vatRate: product.vatRate,
          marked: product.marked,
          prescription: product.prescription,
          storage: product.storage,
          registrationNo: product.registrationNo ?? "",
          country: product.country ?? "",
          dosageForm: product.dosageForm ?? "",
          storageMin: product.storageMin == null ? "" : String(product.storageMin),
          storageMax: product.storageMax == null ? "" : String(product.storageMax),
          withdrawalMeat: product.withdrawalMeat ?? null,
          withdrawalMilk: product.withdrawalMilk ?? null,
          nonReturnable: Boolean(product.nonReturnable),
          minStock: product.minStock,
          note: product.note,
          isActive: product.isActive,
          units: product.units.map((u) => ({ ...u })),
          barcodes: product.barcodes.map((b) => ({ code: b.code, unit: b.unit })),
        }
      : { ...empty, vatRate: settings?.tax.regime === "vat" ? settings.tax.vatRate : 0 },
  );
  const [barcode, setBarcode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [del, setDel] = useState(false);
  const [duplicate, setDuplicate] = useState<string | null>(null);
  // undefined — rasm o'zgarmagan; null — olib tashlandi
  const [image, setImage] = useState<ProductImageData | null | undefined>(undefined);
  const shownImage = image === undefined ? (product?.image ?? product?.thumb ?? null) : (image?.full ?? null);
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF((s) => ({ ...s, [k]: v }));
  const locked = Boolean(product?.hasMoves);
  const ikpuBad = f.ikpuCode !== "" && f.ikpuCode.length !== 17;

  const save = async (allowDuplicate = false) => {
    if (ikpuBad) return setError("IKPU (MXIK) kodi 17 ta raqam boʻlsin");
    if (!f.baseUnit.trim()) return setError("Asosiy birlik nomini yozing");
    setBusy(true);
    setError(null);
    const units = f.units.map((u) => (u.factor === 1 ? { ...u, name: f.baseUnit.trim() } : { ...u, name: u.name.trim() }));
    try {
      const body = { ...f, baseUnit: f.baseUnit.trim(), units, code: f.code || null, allowDuplicate, storageMin: tempValue(f.storageMin), storageMax: tempValue(f.storageMax) };
      const saved = product ? await api.put<Product>(`/api/products/${product.id}`, body) : await api.post<Product>("/api/products", body);
      if (image !== undefined && (image || product)) await saveProductImage(saved.id, image).catch((e) => toast(`Rasm saqlanmadi: ${(e as Error).message}`, "bad"));
      toast("Saqlandi");
      onSaved();
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.status === 409 && /nomli tovar/.test(e.message)) setDuplicate(e.message);
      else setError((e as Error).message);
    }
  };

  const remove = async () => {
    if (!product) return;
    try {
      const r = await api.del<{ deleted: boolean; archived: boolean }>(`/api/products/${product.id}`);
      toast(r.deleted ? "Oʻchirildi" : "Tovarda tarix bor — arxivga oʻtkazildi");
      onSaved();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  const baseUnit = f.units.find((u) => u.factor === 1);

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={product ? `Tovar: ${product.name}` : "Yangi tovar — batafsil"}
      footer={
        !readOnly && (
          <>
            {product && (
              <Button variant="danger" className="mr-auto" onClick={() => setDel(true)}>
                <Trash2 /> Oʻchirish
              </Button>
            )}
            <Button variant="soft" onClick={onClose}>
              Bekor
            </Button>
            <Button busy={busy} disabled={!f.name.trim()} title={!f.name.trim() ? "Avval tovar nomini yozing" : undefined} onClick={() => save()}>
              Saqlash
            </Button>
          </>
        )
      }
    >
      <fieldset disabled={readOnly} className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-[112px_1fr] items-start gap-3">
            <ImagePicker value={shownImage} onChange={setImage} disabled={readOnly} />
            <Field label="Nomi *">
              <Input autoFocus value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="Dori nomi, dozasi va hajmi" />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Ichki kod (artikul)">
              <Input value={f.code} onChange={(e) => set("code", e.target.value)} />
            </Field>
            <Field label="Kategoriya">
              <select value={f.categoryId ?? ""} onChange={(e) => set("categoryId", Number(e.target.value) || null)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
                <option value="">—</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Taʼsir qiluvchi modda" hint="Analog qidirish uchun">
              <Input value={f.activeSubstance} onChange={(e) => set("activeSubstance", e.target.value)} />
            </Field>
            <Field label="Ishlab chiqaruvchi">
              <Input value={f.manufacturer} onChange={(e) => set("manufacturer", e.target.value)} />
            </Field>
          </div>
          <Field label="Qaysi hayvonlar uchun">
            <div className="flex flex-wrap gap-1.5">
              {ANIMALS.map((a) => (
                <button
                  key={a}
                  type="button"
                  onClick={() => set("animals", f.animals.includes(a) ? f.animals.filter((x) => x !== a) : [...f.animals, a])}
                  className={cn("neu-press h-9 cursor-pointer rounded-full px-3 text-[13px]", f.animals.includes(a) && "bg-ink! text-inverse")}
                >
                  {a}
                </button>
              ))}
            </div>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="IKPU (MXIK) kodi" hint="17 raqam, tasnif.soliq.uz katalogidan — fiskal chek uchun" error={ikpuBad ? `17 ta raqam boʻlsin (hozir ${f.ikpuCode.length})` : undefined}>
              <Input inputMode="numeric" value={f.ikpuCode} onChange={(e) => set("ikpuCode", e.target.value.replace(/\D/g, "").slice(0, 17))} />
            </Field>
            <Field label="Qadoq kodi" hint="tasnif.soliq.uz: IKPU ichidagi qadoq turi kodi">
              <Input inputMode="numeric" value={f.packageCode} onChange={(e) => set("packageCode", e.target.value.replace(/\D/g, "").slice(0, 20))} />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="QQS stavkasi, %" hint={settings?.tax.regime === "turnover" ? "Aylanma soliq rejimida odatda 0" : undefined}>
              <select value={f.vatRate} onChange={(e) => set("vatRate", Number(e.target.value))} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
                {/* Joriy qiymat ro'yxatda bo'lmasa ham ko'rinsin (aks holda "QQSsiz" ko'rinib, boshqa stavka saqlanib ketardi) */}
                {[...new Set([0, 12, settings?.tax.vatRate ?? 12, f.vatRate])].sort((x, y) => x - y).map((v) => (
                  <option key={v} value={v}>
                    {v ? `${v}%` : "QQSsiz"}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Minimal qoldiq" hint={`${f.baseUnit}da; kam qolsa ogohlantiradi`}>
              <Input inputMode="numeric" value={f.minStock || ""} onChange={(e) => set("minStock", Number(e.target.value.replace(/\D/g, "")) || 0)} />
            </Field>
          </div>
          <Field label="Saqlash sharoiti">
            <Input value={f.storage} onChange={(e) => set("storage", e.target.value)} placeholder="Masalan: qorongʻi, quruq joyda" />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Saqlash harorati, °C (min)">
              <Input value={f.storageMin} onChange={(e) => set("storageMin", tempText(e.target.value))} placeholder="+2" />
            </Field>
            <Field label="Saqlash harorati, °C (max)">
              <Input value={f.storageMax} onChange={(e) => set("storageMax", tempText(e.target.value))} placeholder="+8" />
            </Field>
          </div>
          <p className="-mb-1 pt-2 text-[13px] font-medium">Veterinariya preparati</p>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Roʻyxatdan oʻtganlik guvohnomasi №">
              <Input value={f.registrationNo} onChange={(e) => set("registrationNo", e.target.value)} />
            </Field>
            <Field label="Dori shakli">
              <Input value={f.dosageForm} onChange={(e) => set("dosageForm", e.target.value)} list="dosage-forms" placeholder="inyeksiya eritmasi" />
            </Field>
            <Field label="Ishlab chiqarilgan mamlakat">
              <Input value={f.country} onChange={(e) => set("country", e.target.value)} />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Goʻsht uchun kutish, kun" hint="Soʻyishgacha (karantin)">
              <Input inputMode="numeric" value={f.withdrawalMeat ?? ""} onChange={(e) => set("withdrawalMeat", optInt(e.target.value))} placeholder="—" />
            </Field>
            <Field label="Sut uchun kutish, kun" hint="Sutni isteʼmol qilishgacha">
              <Input inputMode="numeric" value={f.withdrawalMilk ?? ""} onChange={(e) => set("withdrawalMilk", optInt(e.target.value))} placeholder="—" />
            </Field>
          </div>
          <datalist id="dosage-forms">
            {["inyeksiya eritmasi", "tabletka", "kukun", "suspenziya", "maz", "sprey", "tomchi", "vaksina", "boluslar", "premiks"].map((x) => (
              <option key={x} value={x} />
            ))}
          </datalist>
          <div className="flex flex-col gap-3 pt-1">
            <Toggle checked={f.prescription} onChange={(v) => set("prescription", v)} label="Retsept boʻyicha" hint="Kassada veterinar va retsept raqami soʻraladi, retseptlar jurnaliga yoziladi" />
            <Toggle checked={f.nonReturnable} onChange={(v) => set("nonReturnable", v)} label="Sifatli holda qaytarilmaydi" hint="Qaytarishda nuqson sababi yozilishi shart" />
            <Toggle checked={f.marked} onChange={(v) => set("marked", v)} label="Markirovkalangan (DataMatrix)" hint="Sotuvda har qadoq kodi skanerlanadi" />
            <Toggle checked={f.isActive} onChange={(v) => set("isActive", v)} label="Faol (sotuvda)" />
          </div>
        </div>

        <div className="flex flex-col gap-4">
          <div className="neu-inset rounded-[20px] p-4">
            <div className="mb-3 flex items-center justify-between gap-3">
              <p className="text-[14px] font-medium">Birliklar va narxlar</p>
              <Button variant="ghost" className="h-9 px-3" onClick={() => set("units", [...f.units, { name: "", factor: 10, price: 0, isDefault: false }])}>
                <Plus /> Birlik
              </Button>
            </div>
            <p className="mb-3 text-[12px] text-muted">
              Asosiy birlik — eng kichigi (tabletka, ml, dona). Qoldiq shu birlikda yuritiladi. Katta birlik nechta asosiy birlikdan iborat ekanini yozing. ★ — kassada tovar tanlanganda avtomatik qoʻshiladigan birlik.
            </p>
            {locked && (
              <p className="mb-3 rounded-xl bg-warn/10 px-3 py-2 text-[12px] text-ink">
                Omborda harakati bor: asosiy birlik va mavjud birliklarning koeffitsiyenti qulflangan (aks holda qoldiq notoʻgʻri boʻlib qoladi). Yangi birlik qoʻshish va narxni oʻzgartirish mumkin.
              </p>
            )}
            <div className="flex flex-col gap-2">
              {f.units.map((u, i) => (
                <div key={i} className="grid grid-cols-[1fr_90px_130px_auto] items-end gap-2">
                  <Field label={u.factor === 1 ? "Asosiy birlik" : "Nomi"}>
                    <Input
                      list="unit-choices"
                      disabled={locked && u.factor === 1 && u.id !== undefined}
                      value={u.factor === 1 ? f.baseUnit : u.name}
                      onChange={(e) => {
                        if (u.factor === 1) set("baseUnit", e.target.value);
                        set(
                          "units",
                          f.units.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)),
                        );
                      }}
                      placeholder="quti"
                      className="h-11"
                    />
                  </Field>
                  <Field label={`= ${f.baseUnit}`}>
                    <Input
                      inputMode="numeric"
                      disabled={(u.factor === 1 && i === f.units.findIndex((x) => x.factor === 1)) || (locked && u.id !== undefined)}
                      aria-label={`${u.name || "Birlik"} ichida nechta ${f.baseUnit}`}
                      value={u.factor}
                      onChange={(e) => set("units", f.units.map((x, j) => (j === i ? { ...x, factor: Math.max(1, Number(e.target.value.replace(/\D/g, "")) || 1) } : x)))}
                      className="text-price h-11"
                    />
                  </Field>
                  <Field label="Sotuv narxi">
                    <MoneyInput value={u.price} onValue={(v) => set("units", f.units.map((x, j) => (j === i ? { ...x, price: v } : x)))} className="h-11" />
                  </Field>
                  <div className="flex h-11 items-center gap-1">
                    <button type="button" title="Kassada standart birlik: tovar skanerlansa yoki tanlansa shu birlik qoʻshiladi" aria-label="Kassada standart birlik" aria-pressed={u.isDefault} onClick={() => set("units", f.units.map((x, j) => ({ ...x, isDefault: j === i })))} className={cn("neu-press grid size-10 cursor-pointer place-items-center rounded-full text-[11.5px] font-semibold", u.isDefault && "bg-ink! text-inverse")}>
                      ★
                    </button>
                    {f.units.length > 1 && !(u.factor === 1 && f.units.filter((x) => x.factor === 1).length === 1) && !(locked && u.id !== undefined) && (
                      <button type="button" aria-label="Oʻchirish" onClick={() => set("units", f.units.filter((_, j) => j !== i))} className="grid size-10 cursor-pointer place-items-center rounded-full text-muted hover:text-sale">
                        <Trash2 className="size-4" />
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
            {baseUnit && product?.lastCost ? (
              <p className="mt-3 text-[12px] text-muted">
                Oxirgi tannarx: {formatPrice(product.lastCost)} / {f.baseUnit}. Ustama:{" "}
                {f.units
                  .filter((u) => u.price > 0)
                  .map((u) => `${u.name} ${(((u.price / u.factor - product.lastCost!) / product.lastCost!) * 100).toFixed(0)}%`)
                  .join(", ")}
              </p>
            ) : null}
          </div>

          <div className="neu-inset rounded-[20px] p-4">
            <p className="mb-3 text-[14px] font-medium">Shtrix-kodlar</p>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const c = barcode.trim();
                if (c && !f.barcodes.some((b) => b.code === c)) set("barcodes", [...f.barcodes, { code: c, unit: null }]);
                setBarcode("");
              }}
            >
              <Input aria-label="Skanerlang va Enter" value={barcode} onChange={(e) => setBarcode(e.target.value)} placeholder="Skanerlang va Enter" className="h-11" />
              <Button type="submit" variant="soft" className="h-11">
                Qoʻshish
              </Button>
            </form>
            <ul className="mt-2 flex flex-col gap-1.5">
              {f.barcodes.map((b, i) => (
                <li key={b.code} className="flex items-center gap-2 text-[13px]">
                  <span className="text-price flex-1 font-mono">{b.code}</span>
                  <select value={b.unit ?? ""} onChange={(e) => set("barcodes", f.barcodes.map((x, j) => (j === i ? { ...x, unit: e.target.value || null } : x)))} className="neu-inset h-9 rounded-full px-3 text-[12px]" aria-label="Birlik">
                    <option value="">standart birlik</option>
                    {f.units.map((u) => (
                      <option key={u.name + u.factor} value={u.factor === 1 ? f.baseUnit : u.name}>
                        {u.factor === 1 ? f.baseUnit : u.name}
                      </option>
                    ))}
                  </select>
                  <button type="button" aria-label="Oʻchirish" onClick={() => set("barcodes", f.barcodes.filter((_, j) => j !== i))} className="cursor-pointer text-muted hover:text-sale">
                    <Trash2 className="size-4" />
                  </button>
                </li>
              ))}
            </ul>
          </div>

          <Field label="Izoh">
            <Textarea rows={2} value={f.note} onChange={(e) => set("note", e.target.value)} />
          </Field>

          {product && (
            <div className="neu-inset grid grid-cols-3 gap-3 rounded-[20px] p-4 text-[13px]">
              <div>
                <p className="text-muted">Sotiladigan</p>
                <p className="text-price mt-0.5 text-[15px]">{qtyWithPacks(product.stock.sellable, product.baseUnit, product.units)}</p>
              </div>
              <div>
                <p className="text-muted">Muddati oʻtgan</p>
                <p className={cn("text-price mt-0.5 text-[15px]", product.stock.expired && "text-sale")}>{product.stock.expired ? qtyWithPacks(product.stock.expired, product.baseUnit, product.units) : "—"}</p>
              </div>
              {product.stock.value !== undefined && product.stock.value !== null && (
                <div>
                  <p className="text-muted">Qiymati (tannarx)</p>
                  <p className="text-price mt-0.5 text-[15px]">{formatPrice(product.stock.value)}</p>
                </div>
              )}
            </div>
          )}
        </div>
      </fieldset>
      <div className="mt-4">
        <ErrorNote message={error} />
      </div>
      <datalist id="unit-choices">
        {UNIT_CHOICES.map((u) => (
          <option key={u} value={u} />
        ))}
      </datalist>
      <Confirm
        open={!!duplicate}
        title="Bu nomli tovar bor"
        text={`${duplicate ?? ""}. Baribir alohida tovar sifatida saqlansinmi?`}
        confirmLabel="Baribir saqlash"
        onCancel={() => setDuplicate(null)}
        onConfirm={() => {
          setDuplicate(null);
          save(true);
        }}
      />
      <Confirm open={del} danger title="Tovarni oʻchirasizmi?" text="Agar tovar boʻyicha kirim yoki sotuv boʻlgan boʻlsa, u oʻchirilmaydi — arxivga oʻtkaziladi." onCancel={() => setDel(false)} onConfirm={remove} confirmLabel="Oʻchirish" />
    </Modal>
  );
}

function CategoriesModal({ open, onClose, onChanged, items }: { open: boolean; onClose: () => void; onChanged: () => void; items: Category[] }) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [edit, setEdit] = useState<Record<number, string>>({});
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      onChanged();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };
  return (
    <Modal open={open} onClose={onClose} title="Kategoriyalar">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (!name.trim()) return;
          run(() => api.post("/api/categories", { name, position: items.length }));
          setName("");
        }}
      >
        <Input aria-label="Yangi kategoriya" value={name} onChange={(e) => setName(e.target.value)} placeholder="Yangi kategoriya" />
        <Button type="submit" disabled={!name.trim()}>
          Qoʻshish
        </Button>
      </form>
      <ul className="mt-4 flex flex-col gap-1.5">
        {items.map((c) => (
          <li key={c.id} className="flex items-center gap-2">
            <Input
              aria-label="Kategoriya nomi"
              value={edit[c.id] ?? c.name}
              onChange={(e) => setEdit({ ...edit, [c.id]: e.target.value })}
              onBlur={() => edit[c.id] !== undefined && edit[c.id] !== c.name && run(() => api.patch(`/api/categories/${c.id}`, { name: edit[c.id], position: c.position }))}
              className="h-11"
            />
            <span className="w-16 shrink-0 text-right text-[12px] text-muted">{c.productsCount} ta</span>
            <button type="button" aria-label="Oʻchirish" disabled={c.productsCount > 0} onClick={() => run(() => api.del(`/api/categories/${c.id}`))} className="grid size-10 cursor-pointer place-items-center rounded-full text-muted hover:text-sale disabled:opacity-30">
              <Trash2 className="size-4" />
            </button>
          </li>
        ))}
      </ul>
    </Modal>
  );
}

type ImportResult = { created: number; updated: number; errors: string[]; errorsTotal?: number; openingPurchase: string | null; stockSkipped?: number; columns?: Record<string, string>; ignored?: string[] };

function ImportModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [name, setName] = useState("");
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const upload = async (f: File) => {
    setBusy(true);
    setError(null);
    setResult(null);
    setName(f.name);
    const fd = new FormData();
    fd.append("file", f);
    try {
      const r = await api.post<ImportResult>("/api/products/import", fd);
      setResult(r);
      onDone();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (file.current) file.current.value = "";
    }
  };

  return (
    <Modal open={open} onClose={onClose} wide title="Tovarlarni fayldan import qilish">
      <p className="text-[14px] text-muted">
        Istalgan fayldagi roʻyxatni yuklang: <b className="text-ink">Excel (.xlsx, .xls), CSV, TXT, Word (.docx), OpenDocument (.ods), HTML yoki JSON</b>. Shablon shart emas — tizim sarlavhalarni oʻzi taniydi
        (oʻzbekcha, ruscha, inglizcha: «Nomi», «Наименование», «Name», «Narx», «Цена», «Qoldiq», «Кол-во», «Shtrix-kod» va h.k.). Sarlavha boʻlmasa — matnli birinchi ustun tovar nomi deb olinadi.
      </p>
      <div
        role="button"
        tabIndex={0}
        onClick={() => file.current?.click()}
        onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), file.current?.click())}
        onDragOver={(e) => (e.preventDefault(), setDrag(true))}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          const f = e.dataTransfer.files[0];
          if (f) upload(f);
        }}
        className={cn("mt-4 flex cursor-pointer flex-col items-center gap-2 rounded-3xl border-2 border-dashed border-line px-6 py-8 text-center transition-colors hover:border-ink/40", drag && "border-brass bg-brass/10", busy && "animate-pulse")}
      >
        <FileUp className="size-8 text-muted" />
        <span className="text-[15px] font-medium">{busy ? `«${name}» oʻqilmoqda…` : "Faylni shu yerga tashlang yoki bosib tanlang"}</span>
        <span className="text-[12.5px] text-muted">10 MB gacha · 20 000 qatorgacha</span>
      </div>
      <input ref={file} type="file" accept=".xlsx,.xlsm,.xls,.csv,.tsv,.txt,.ods,.docx,.html,.htm,.json" hidden onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
      <ul className="mt-4 flex list-disc flex-col gap-1 pl-5 text-[13px] text-muted">
        <li>Mavjud tovar (shtrix-kod, kod yoki nom boʻyicha) yangilanadi — faqat toʻldirilgan kataklar, yangisi qoʻshiladi.</li>
        <li>«Qoldiq» va «Kirim narxi» ustunlari boʻlsa — boshlangʻich qoldiq kirimi avtomatik yaratiladi.</li>
        <li>
          Barcha ustunlar bilan tayyor shablon kerak boʻlsa:{" "}
          <button type="button" className="cursor-pointer text-brass underline" onClick={() => download("/api/products-template.xlsx", undefined, "tovarlar-shablon.xlsx").catch((e) => toast(e.message, "bad"))}>
            shablonni yuklab olish
          </button>
        </li>
      </ul>
      <div className="mt-4">
        <ErrorNote message={error} />
      </div>
      {result && (
        <div className="neu-inset mt-4 flex flex-col gap-3 rounded-2xl p-4 text-[14px]">
          <p className="text-[15px]">
            ✓ Yangi: <b>{result.created}</b> · yangilandi: <b>{result.updated}</b>
            {!!result.errorsTotal && (
              <>
                {" "}
                · xato: <b className="text-sale">{result.errorsTotal}</b>
              </>
            )}
          </p>
          {result.columns && Object.keys(result.columns).length > 0 && (
            <div>
              <p className="mb-1.5 text-[12px] text-muted">Tanilgan ustunlar</p>
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(result.columns).map(([k, v]) => (
                  <span key={k} className="rounded-full bg-raised px-2.5 py-1 text-[12px] shadow-soft-sm">
                    {v === k ? k : `${v} → ${k}`}
                  </span>
                ))}
              </div>
            </div>
          )}
          {!!result.ignored?.length && <p className="text-[12px] text-muted">Eʼtiborsiz qoldirildi: {result.ignored.join(", ")}</p>}
          {result.openingPurchase && <p className="text-muted">Boshlangʻich qoldiq kirimi: № {result.openingPurchase} — omborga qoʻshildi</p>}
          {!!result.stockSkipped && <p className="text-[12px] text-muted">{result.stockSkipped} ta tovar omborda allaqachon bor — qoldigʻi oʻzgartirilmadi.</p>}
          {result.errors.length > 0 && (
            <ul className="max-h-40 overflow-y-auto text-[12px] text-sale">
              {result.errors.map((e, i) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Modal>
  );
}
