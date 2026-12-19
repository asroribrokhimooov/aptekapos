"use client";

import { useRef, useState, type ReactNode } from "react";
import { ArrowRight, History, PackageMinus, PackagePlus, Pencil, ScanLine, Settings2 } from "lucide-react";
import { api, ApiError, type Batch, type Category, type Product, type Supplier, type Unit } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, formatDateTime, formatNumber, qtyWithPacks } from "@/lib/utils";
import { ImagePicker, saveProductImage, type ProductImageData } from "@/components/product-image";
import { Badge, Button, Confirm, DateInput, ErrorNote, Field, Input, Loading, Modal, MoneyInput, Segmented, Select, Table, Td, Th, useToast } from "@/components/ui";

export const UNIT_CHOICES = ["dona", "tabletka", "flakon", "ampula", "shisha", "quti", "paket", "doza", "pipetka", "ml", "litr", "g", "kg"];

/** Pul summasini narx yaxlitlash qadamiga ko'tarish (masalan 100 so'mga). */
export function roundUp(value: number, step: number) {
  if (!value) return 0;
  return step > 1 ? Math.ceil(value / step) * step : Math.ceil(value);
}

/** Ustama foizi va bitta birlikdan foyda. */
export function Markup({ cost, price, unit }: { cost: number; price: number; unit: string }) {
  if (!cost || !price) return <p className="text-[13px] text-muted">Tan narx va sotish narxini kiriting: ustama va foyda shu yerda hisoblanadi</p>;
  const profit = price - cost;
  const pct = (profit / cost) * 100;
  return (
    <p className={cn("text-[13px]", profit < 0 ? "text-sale" : "text-muted")}>
      {profit < 0 ? "Diqqat: sotish narxi tan narxdan past! " : ""}
      Ustama <b className="text-ink">{formatNumber(Math.round(pct))}%</b> · har 1 {unit}dan foyda <b className="text-ink">{formatNumber(profit)} soʻm</b>
    </p>
  );
}

function MarkupChips({ cost, step, onPrice, base }: { cost: number; step: number; onPrice: (v: number) => void; base: number }) {
  if (!cost) return null;
  return (
    <div className="flex flex-wrap gap-1.5">
      {[10, 15, 20, 25, 30, 40, 50].map((p) => (
        <button
          key={p}
          type="button"
          onClick={() => onPrice(roundUp((cost * (100 + p)) / 100, step))}
          className={cn("neu-press h-8 cursor-pointer rounded-full px-3 text-[12px] font-medium", p === base && "text-brass")}
        >
          +{p}%
        </button>
      ))}
    </div>
  );
}

function Section({ n, title, hint, children }: { n: number; title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="neu-inset rounded-3xl p-4 md:p-5">
      <div className="mb-3 flex items-start gap-3">
        <span className="grid size-7 shrink-0 place-items-center rounded-full bg-brass text-[13px] font-semibold text-surface">{n}</span>
        <div>
          <h3 className="text-[15px] font-semibold">{title}</h3>
          {hint && <p className="text-[12px] text-muted">{hint}</p>}
        </div>
      </div>
      {children}
    </section>
  );
}

type Source = "opening" | "supplier" | "cash";

const SOURCES: { value: Source; label: string }[] = [
  { value: "opening", label: "Omborda bor edi" },
  { value: "supplier", label: "Yetkazib beruvchidan" },
  { value: "cash", label: "Naqd sotib oldim" },
];

const SOURCE_HINT: Record<Source, string> = {
  opening: "Dastur oʻrnatilganda omborda bor boʻlgan tovar. Pul harakati boʻlmaydi",
  supplier: "Yetkazib beruvchiga qarz yoziladi. Hozir toʻlagan summangizni kiriting, qolgani qarz boʻlib turadi",
  cash: "Tovar puli kassadan (naqd) chiqadi",
};

function Origin({ source, setSource, supplierId, setSupplierId, paid, setPaid, total }: { source: Source; setSource: (s: Source) => void; supplierId: number | null; setSupplierId: (v: number | null) => void; paid: number; setPaid: (v: number) => void; total: number }) {
  const suppliers = useData(() => (source === "supplier" ? api.get<Supplier[]>("/api/suppliers") : Promise.resolve([] as Supplier[])), [source]);
  return (
    <div className="space-y-3">
      <Segmented label="Tovar qayerdan keldi" value={source} onChange={setSource} options={SOURCES} />
      <p className="text-[12px] text-muted">{SOURCE_HINT[source]}</p>
      {source === "supplier" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Yetkazib beruvchi">
            <Select value={supplierId ?? ""} onChange={(e) => setSupplierId(e.target.value ? Number(e.target.value) : null)}>
              <option value="">Tanlang…</option>
              {suppliers.data?.filter((s) => s.isActive).map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Hozir toʻlandi (soʻm)" error={paid > total ? "Toʻlov kirim summasidan oshdi" : null} hint={total ? `Qarz boʻlib qoladi: ${formatNumber(Math.max(0, total - paid))} soʻm` : undefined}>
            <div className="flex gap-2">
              <MoneyInput value={paid} onValue={setPaid} placeholder="0" />
              {total > 0 && (
                <Button variant="soft" type="button" onClick={() => setPaid(total)}>
                  Hammasi
                </Button>
              )}
            </div>
          </Field>
        </div>
      )}
    </div>
  );
}

// ================================================================ Yangi tovar (oddiy)

type Quick = {
  name: string;
  barcode: string;
  /** Shtrix-kod qadoqda (flakon, quti) bosilgan bo'lsa — skanerlanganda qadoq sotiladi */
  barcodeOnPack: boolean;
  categoryId: number | null;
  ikpu: string;
  vat: number;
  unit: string;
  /** Tan narx qadoq uchun kiritiladi (fakturadagi kabi), asosiy birlik narxi o'zi hisoblanadi */
  costPerPack: boolean;
  cost: number;
  price: number;
  pack: boolean;
  packName: string;
  packFactor: number;
  packPrice: number;
  qty: number;
  qtyInPacks: boolean;
  expiry: string;
  minStock: number;
};

const blank: Quick = {
  name: "",
  barcode: "",
  barcodeOnPack: true,
  categoryId: null,
  ikpu: "",
  vat: 0,
  unit: "dona",
  costPerPack: true,
  cost: 0,
  price: 0,
  pack: false,
  packName: "quti",
  packFactor: 10,
  packPrice: 0,
  qty: 0,
  qtyInPacks: true,
  expiry: "",
  minStock: 0,
};

/** Yaroqlilik muddati holati: o'tgan yoki yaqin (kirimda ogohlantirish uchun). */
export function expiryNote(expiry: string): { tone: "bad" | "warn"; text: string } | null {
  if (!expiry) return null;
  const days = Math.floor((new Date(`${expiry}T00:00:00`).getTime() - new Date(new Date().toDateString()).getTime()) / 86_400_000);
  if (days < 0) return { tone: "bad", text: "Muddati oʻtgan — bunday tovar sotilmaydi va hisobdan chiqarilishi kerak" };
  if (days <= 90) return { tone: "warn", text: `Muddati ${days} kunda tugaydi` };
  return null;
}

export function QuickProduct({
  categories,
  onClose,
  onSaved,
  onAdvanced,
  noStock,
}: {
  categories: Category[];
  onClose: () => void;
  onSaved: (p: Product) => void;
  onAdvanced?: () => void;
  /** Kirim hujjati ichidan: omborga qo'shish bo'limi yo'q (miqdor hujjatda yoziladi) */ noStock?: boolean;
}) {
  const toast = useToast();
  const { settings } = useSession();
  const step = settings?.stock.priceRound ?? 100;
  const markup = settings?.stock.defaultMarkupPct ?? 25;
  const defaultVat = settings?.tax.regime && settings.tax.regime !== "turnover" ? settings.tax.vatRate : 0;
  const [f, setF] = useState<Quick>(() => ({ ...blank, vat: defaultVat }));
  const [source, setSource] = useState<Source>("opening");
  const [supplierId, setSupplierId] = useState<number | null>(null);
  const [paid, setPaid] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [duplicate, setDuplicate] = useState<{ again: boolean; message: string } | null>(null);
  const [image, setImage] = useState<ProductImageData | null>(null);
  const nameRef = useRef<HTMLInputElement>(null);
  const set = <K extends keyof Quick>(k: K, v: Quick[K]) => setF((s) => ({ ...s, [k]: v }));

  const packed = f.pack && f.packFactor > 1;
  const packName = f.packName.trim() || "qadoq";
  const perPack = packed && f.costPerPack;
  /** 1 asosiy birlik tannarxi (kasr bo'lishi mumkin: 33 000 / 100 ml = 330) */
  const baseCost = perPack ? f.cost / f.packFactor : f.cost;
  const inPacks = packed && f.qtyInPacks;
  const baseQty = inPacks ? f.qty * f.packFactor : f.qty;
  const receiveCost = inPacks ? (perPack ? f.cost : f.cost * f.packFactor) : Math.round(baseCost);
  const total = f.qty * receiveCost;
  const fractional = perPack && !inPacks && !Number.isInteger(baseCost);
  const costError = "Qadoq narxi donaga butun boʻlinmaydi. Miqdorni qadoqda yoki tannarxni donada kiriting";
  const expiry = expiryNote(f.expiry);
  const ikpuBad = f.ikpu !== "" && !/^\d{17}$/.test(f.ikpu);

  const suggest = (cost: number, perPackCost: boolean) => {
    const factor = perPackCost && packed ? f.packFactor : 1;
    return roundUp((cost * (100 + markup)) / (100 * factor), step);
  };

  const submit = async (again: boolean, allowDuplicate = false) => {
    setError(null);
    if (!f.name.trim()) return setError("Tovar nomini yozing");
    if (!f.price) return setError("Sotish narxini kiriting");
    if (ikpuBad) return setError("IKPU (MXIK) kodi 17 ta raqam boʻlsin");
    if (!noStock && f.qty && fractional) return setError(costError);
    if (!noStock && f.qty && source === "supplier" && paid > total) return setError("Toʻlov kirim summasidan oshdi");
    if (!noStock && f.qty > 0 && !f.cost) return setError("Omborga qoʻshish uchun tan narxni kiriting");
    if (!noStock && f.qty > 0 && source === "supplier" && !supplierId) return setError("Yetkazib beruvchini tanlang");
    if (!noStock && f.qty > 0 && expiry?.tone === "bad") return setError("Muddati oʻtgan tovarni omborga kirim qilib boʻlmaydi");
    setBusy(true);
    const units = [{ name: f.unit, factor: 1, price: f.price, isDefault: true }];
    if (packed) units.push({ name: packName === "qadoq" ? "quti" : packName, factor: f.packFactor, price: f.packPrice || f.price * f.packFactor, isDefault: false });
    const useUnit = inPacks ? units[1] : units[0];
    const barcodeUnit = packed && f.barcodeOnPack ? units[1].name : f.unit;
    // Kirim tannarxi tanlangan birlikda: qadoq narxi aniq o'tadi, asosiy birlikka bo'lganda yaxlitlanadi
    try {
      const p = await api.post<Product>("/api/products", {
        name: f.name.trim(),
        baseUnit: f.unit,
        categoryId: f.categoryId,
        ikpuCode: f.ikpu,
        units,
        barcodes: f.barcode.trim() ? [{ code: f.barcode.trim(), unit: barcodeUnit }] : [],
        minStock: f.minStock,
        vatRate: f.vat,
        allowDuplicate,
        receive:
          !noStock && f.qty > 0 ? { unitName: useUnit.name, qty: f.qty, cost: receiveCost, expiry: f.expiry || null, source, supplierId: source === "supplier" ? supplierId : null, paid: source === "supplier" ? paid : 0, method: "cash" } : null,
      });
      if (image) await saveProductImage(p.id, image).catch((e) => toast(`Rasm saqlanmadi: ${(e as Error).message}`, "bad"));
      toast(!noStock && f.qty > 0 ? `«${p.name}» qoʻshildi va omborga ${formatNumber(baseQty)} ${f.unit} kirdi` : `«${p.name}» qoʻshildi`);
      if (!p.ikpuCode) toast("IKPU kiritilmagan — fiskal chek uchun «Tahrirlash»da qoʻshing", "info");
      if (again) {
        setF((s) => ({ ...blank, vat: s.vat, unit: s.unit, categoryId: s.categoryId, pack: s.pack, packName: s.packName, packFactor: s.packFactor, costPerPack: s.costPerPack, qtyInPacks: s.qtyInPacks, barcodeOnPack: s.barcodeOnPack }));
        setPaid(0);
        setImage(null);
        setBusy(false);
        nameRef.current?.focus();
        onSaved(p);
      } else {
        onSaved(p);
        onClose();
      }
    } catch (e) {
      setBusy(false);
      if (e instanceof ApiError && e.status === 409 && /nomli tovar/.test(e.message)) setDuplicate({ again, message: e.message });
      else setError((e as Error).message);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      wide
      title={noStock ? "Yangi tovar — kirim hujjatiga" : "Yangi tovar"}
      footer={
        <>
          {onAdvanced && (
            <Button variant="ghost" className="mr-auto" onClick={onAdvanced}>
              <Settings2 /> Batafsil forma
            </Button>
          )}
          <Button variant="soft" busy={busy} onClick={() => submit(true)}>
            Saqlash va yana qoʻshish
          </Button>
          <Button busy={busy} onClick={() => submit(false)}>
            Saqlash
          </Button>
        </>
      }
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          submit(false);
        }}
      >
        <Section n={1} title="Tovar" hint="Nomi va sotish narxi majburiy. Shtrix-kodni skaner bilan oʻqiting">
          <div className="grid gap-3 sm:grid-cols-[120px_1fr_1fr]">
            <ImagePicker value={image?.thumb ?? null} onChange={setImage} className="sm:row-span-2" />
            <Field label="Nomi *" className="sm:col-span-2">
              <Input ref={nameRef} autoFocus value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="Dori nomi, dozasi va hajmi" />
            </Field>
            <Field label="Shtrix-kod">
              <div className="relative">
                <ScanLine className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
                <Input value={f.barcode} onChange={(e) => set("barcode", e.target.value)} onKeyDown={(e) => e.key === "Enter" && e.preventDefault()} placeholder="Skanerlang yoki yozing" className="pl-11" />
              </div>
            </Field>
            <Field label="Kategoriya">
              <Select value={f.categoryId ?? ""} onChange={(e) => set("categoryId", e.target.value ? Number(e.target.value) : null)}>
                <option value="">Kategoriyasiz</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field className="sm:col-span-2" label="IKPU (MXIK) kodi" hint={ikpuBad ? undefined : "17 raqam, tasnif.soliq.uz — fiskal chek uchun kerak"} error={ikpuBad ? `17 ta raqam boʻlsin (hozir ${f.ikpu.length})` : undefined}>
              <Input inputMode="numeric" value={f.ikpu} onChange={(e) => set("ikpu", e.target.value.replace(/\D/g, "").slice(0, 17))} placeholder="00000000000000000" />
            </Field>
            <Field label="QQS" hint={settings?.tax.regime === "turnover" ? "Aylanma soligʻi rejimida — QQSsiz" : "Veterinariya dorilari ham QQS ga tortiladi (2024-yildan)"}>
              <Select value={f.vat} onChange={(e) => set("vat", Number(e.target.value))}>
                <option value={0}>QQSsiz</option>
                {[...new Set([12, settings?.tax.vatRate ?? 12])]
                  .filter((v) => v > 0)
                  .map((v) => (
                    <option key={v} value={v}>
                      QQS {v}%
                    </option>
                  ))}
              </Select>
            </Field>
          </div>
        </Section>

        <Section n={2} title="Qanday sotiladi va narxi" hint="Asosiy birlik — eng kichik sotiladigan birlik (tabletka, ml, dona). Qoldiq shu birlikda yuritiladi">
          <div className="mb-3 flex flex-wrap gap-1.5" role="radiogroup" aria-label="Asosiy birlik">
            {UNIT_CHOICES.map((u) => (
              <button key={u} type="button" role="radio" aria-checked={f.unit === u} onClick={() => set("unit", u)} className={cn("h-9 cursor-pointer rounded-full px-3.5 text-[13px] font-medium", f.unit === u ? "bg-brass text-surface" : "neu-press text-muted")}>
                {u}
              </button>
            ))}
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-[14px]">
            <input type="checkbox" checked={f.pack} onChange={(e) => set("pack", e.target.checked)} className="size-4 accent-[var(--color-brass)]" />
            Qadoqlab ham sotiladi (masalan, 1 flakon = 50 {f.unit})
          </label>
          {f.pack && (
            <div className="mt-3 grid gap-3 sm:grid-cols-3">
              <Field label="Qadoq nomi">
                <Input value={f.packName} onChange={(e) => set("packName", e.target.value)} list="unit-choices" />
              </Field>
              <Field label={`Ichida nechta ${f.unit}`}>
                <Input inputMode="numeric" value={f.packFactor || ""} onChange={(e) => set("packFactor", Math.max(0, Number(e.target.value.replace(/\D/g, "")) || 0))} />
              </Field>
              <Field label={`1 ${packName} sotish narxi`} hint={f.price && f.packFactor > 1 ? `${f.unit}lab hisoblasa: ${formatNumber(f.price * f.packFactor)} soʻm` : undefined}>
                <MoneyInput value={f.packPrice} onValue={(v) => set("packPrice", v)} placeholder={f.price ? formatNumber(f.price * f.packFactor) : "0"} />
              </Field>
            </div>
          )}
          {packed && (
            <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px]">
              <span className="text-muted">Shtrix-kod qayerda bosilgan:</span>
              <Segmented
                label="Shtrix-kod birligi"
                value={f.barcodeOnPack ? "pack" : "unit"}
                onChange={(v) => set("barcodeOnPack", v === "pack")}
                options={[
                  { value: "pack", label: `${packName}da` },
                  { value: "unit", label: `har bir ${f.unit}da` },
                ]}
              />
            </div>
          )}
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Field label={perPack ? `Tan narxi (1 ${packName})` : `Tan narxi (1 ${f.unit})`} hint={perPack && f.cost ? `1 ${f.unit} = ${formatNumber(Math.round(baseCost * 100) / 100)} soʻm` : "Fakturadagi xarid narxi"}>
              <MoneyInput
                value={f.cost}
                onValue={(v) => setF((s) => ({ ...s, cost: v, price: !s.price || s.price === suggest(s.cost, s.costPerPack) ? suggest(v, s.costPerPack) : s.price, packPrice: packed && s.costPerPack && (!s.packPrice || s.packPrice === roundUp(s.cost * (100 + markup) / 100, step)) ? roundUp(v * (100 + markup) / 100, step) : s.packPrice }))}
                placeholder="0"
              />
            </Field>
            <Field label={`Sotish narxi (1 ${f.unit}) *`} hint="Xaridorga necha soʻmga sotasiz">
              <MoneyInput value={f.price} onValue={(v) => set("price", v)} placeholder="0" className="text-[17px] font-semibold" />
            </Field>
          </div>
          {packed && (
            <label className="mt-2 flex cursor-pointer items-center gap-2 text-[13px] text-muted">
              <input type="checkbox" checked={f.costPerPack} onChange={(e) => set("costPerPack", e.target.checked)} className="size-4 accent-[var(--color-brass)]" />
              Tan narxini {packName} boʻyicha kiritaman
            </label>
          )}
          <div className="mt-2 space-y-2">
            <MarkupChips cost={baseCost} step={step} base={markup} onPrice={(v) => set("price", v)} />
            <Markup cost={baseCost} price={f.price} unit={f.unit} />
          </div>
        </Section>

        {!noStock && (
          <Section n={3} title="Omborga qoʻshish" hint="Hozir tovar boʻlmasa, miqdorni boʻsh qoldiring: keyin «Kirim qilish» bilan qoʻshasiz">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Nechta keldi">
                <div className="flex gap-2">
                  <Input inputMode="numeric" value={f.qty || ""} onChange={(e) => set("qty", Math.max(0, Number(e.target.value.replace(/\D/g, "")) || 0))} placeholder="0" className="text-[17px] font-semibold" />
                  {packed && (
                    <Select value={f.qtyInPacks ? "pack" : "unit"} onChange={(e) => set("qtyInPacks", e.target.value === "pack")} className="w-32" aria-label="Miqdor birligi">
                      <option value="pack">{packName}</option>
                      <option value="unit">{f.unit}</option>
                    </Select>
                  )}
                </div>
              </Field>
              <Field label="Yaroqlilik muddati" error={expiry?.tone === "bad" ? expiry.text : undefined} hint={expiry?.tone === "warn" ? expiry.text : undefined}>
                <DateInput value={f.expiry} onChange={(v) => set("expiry", v)} />
              </Field>
              <Field label="Kam qolsa ogohlantirish" hint={`${f.unit}da: shundan kam qolganda`}>
                <Input inputMode="numeric" value={f.minStock || ""} onChange={(e) => set("minStock", Math.max(0, Number(e.target.value.replace(/\D/g, "")) || 0))} placeholder="0" />
              </Field>
            </div>
            {f.qty > 0 && (
              <div className="mt-4 space-y-3">
                {fractional && <ErrorNote message={costError} />}
                <Origin source={source} setSource={setSource} supplierId={supplierId} setSupplierId={setSupplierId} paid={paid} setPaid={setPaid} total={total} />
                <div className="flex flex-wrap items-baseline justify-between gap-2 rounded-2xl bg-raised px-4 py-3 shadow-soft-sm">
                  <span className="text-[13px] text-muted">
                    {formatNumber(f.qty)} {inPacks ? packName : f.unit}
                    {inPacks && ` (${formatNumber(baseQty)} ${f.unit})`} × {formatNumber(inPacks ? (perPack ? f.cost : f.cost * f.packFactor) : Math.round(baseCost))} soʻm
                  </span>
                  <span className="text-price text-[18px] font-semibold">Jami tannarx: {formatNumber(total)} soʻm</span>
                </div>
              </div>
            )}
          </Section>
        )}
        <datalist id="unit-choices">
          {UNIT_CHOICES.map((u) => (
            <option key={u} value={u} />
          ))}
        </datalist>
        <ErrorNote message={error} />
        <button type="submit" hidden />
      </form>
      <Confirm
        open={!!duplicate}
        title="Bu nomli tovar bor"
        text={`${duplicate?.message ?? ""}. Baribir alohida tovar sifatida yaratilsinmi? Odatda mavjud tovarga «Kirim qilish» toʻgʻriroq.`}
        confirmLabel="Baribir yaratish"
        onCancel={() => setDuplicate(null)}
        onConfirm={() => {
          const again = duplicate?.again ?? false;
          setDuplicate(null);
          submit(again, true);
        }}
      />
    </Modal>
  );
}

// ================================================================ Kirim (mavjud tovarga)

export function ReceiveModal({ product, onClose, onDone }: { product: Product; onClose: () => void; onDone: (p: Product) => void }) {
  const toast = useToast();
  const { settings } = useSession();
  const step = settings?.stock.priceRound ?? 100;
  const markup = settings?.stock.defaultMarkupPct ?? 25;
  const def = product.units.find((u) => u.isDefault) ?? product.units[0];
  const [unitId, setUnitId] = useState(def.id);
  const unit = product.units.find((u) => u.id === unitId) ?? def;
  const lastCost = product.lastCost ? Math.round(product.lastCost * unit.factor) : 0;
  const [qty, setQty] = useState(0);
  const [cost, setCost] = useState(lastCost);
  const [price, setPrice] = useState(unit.price);
  const [expiry, setExpiry] = useState("");
  const [source, setSource] = useState<Source>("supplier");
  const [supplierId, setSupplierId] = useState<number | null>(null);
  const [paid, setPaid] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const pickUnit = (u: Unit) => {
    setUnitId(u.id);
    setPrice(u.price);
    setCost(product.lastCost ? Math.round(product.lastCost * u.factor) : 0);
  };

  const total = qty * cost;
  const save = async () => {
    setError(null);
    if (!qty) return setError("Nechta kelganini yozing");
    if (source === "supplier" && paid > total) return setError("Toʻlov kirim summasidan oshdi");
    if (source === "supplier" && !supplierId) return setError("Yetkazib beruvchini tanlang");
    if (expiryNote(expiry)?.tone === "bad") return setError("Muddati oʻtgan tovarni omborga kirim qilib boʻlmaydi");
    setBusy(true);
    try {
      const p = await api.post<Product>(`/api/products/${product.id}/receive`, {
        unitId,
        qty,
        cost,
        salePrice: price && price !== unit.price ? price : null,
        expiry: expiry || null,
        source,
        supplierId: source === "supplier" ? supplierId : null,
        paid: source === "supplier" ? paid : 0,
        method: "cash",
      });
      toast(`Omborga ${formatNumber(qty)} ${unit.name} qoʻshildi`);
      onDone(p);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      wide
      title={`Kirim: ${product.name}`}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} onClick={save}>
            <PackagePlus /> Omborga qoʻshish
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <p className="text-[14px] text-muted">
          Hozir omborda: <b className="text-ink">{qtyWithPacks(product.stock.total, product.baseUnit, product.units)}</b>
        </p>
        {product.units.length > 1 && <Segmented label="Birlik" value={String(unitId)} onChange={(v) => pickUnit(product.units.find((u) => String(u.id) === v)!)} options={product.units.map((u) => ({ value: String(u.id), label: u.factor > 1 ? `${u.name} (${u.factor} ${product.baseUnit})` : u.name }))} />}
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label={`Nechta ${unit.name} keldi`}>
            <Input autoFocus inputMode="numeric" value={qty || ""} onChange={(e) => setQty(Math.max(0, Number(e.target.value.replace(/\D/g, "")) || 0))} placeholder="0" className="text-[17px] font-semibold" />
          </Field>
          <Field label={`Tan narxi (1 ${unit.name})`} hint={lastCost ? `Oxirgi marta: ${formatNumber(lastCost)} soʻm` : undefined}>
            <MoneyInput value={cost} onValue={setCost} placeholder="0" />
          </Field>
          <Field label={`Sotish narxi (1 ${unit.name})`} hint={price !== unit.price ? `Hozirgi: ${formatNumber(unit.price)} → yangi narx saqlanadi` : "Oʻzgartirsangiz, yangi narx saqlanadi"}>
            <MoneyInput value={price} onValue={setPrice} placeholder="0" className="text-[17px] font-semibold" />
          </Field>
        </div>
        <MarkupChips cost={cost} step={step} base={markup} onPrice={setPrice} />
        <Markup cost={cost} price={price} unit={unit.name} />
        <Field label="Yaroqlilik muddati" className="sm:w-1/3" error={expiryNote(expiry)?.tone === "bad" ? expiryNote(expiry)?.text : undefined} hint={expiryNote(expiry)?.tone === "warn" ? expiryNote(expiry)?.text : undefined}>
          <DateInput value={expiry} onChange={setExpiry} />
        </Field>
        <Origin source={source} setSource={setSource} supplierId={supplierId} setSupplierId={setSupplierId} paid={paid} setPaid={setPaid} total={total} />
        {qty > 0 && (
          <div className="flex flex-wrap items-baseline justify-between gap-2 rounded-2xl bg-raised px-4 py-3 shadow-soft-sm">
            <span className="text-[13px] text-muted">
              {formatNumber(qty)} {unit.name} × {formatNumber(cost)} soʻm
            </span>
            <span className="text-price text-[18px] font-semibold">Jami: {formatNumber(total)} soʻm</span>
          </div>
        )}
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}

// ================================================================ Qoldiqni o'zgartirish

const REASONS = ["Qayta sanaldi", "Singan / buzilgan", "Yoʻqolgan", "Xato kiritilgan edi", "Ichki ehtiyojga olindi"];

export function AdjustModal({ product, onClose, onDone }: { product: Product; onClose: () => void; onDone: (p: Product) => void }) {
  const toast = useToast();
  const pack = [...product.units].filter((u) => u.factor > 1).sort((a, b) => b.factor - a.factor)[0];
  const [packs, setPacks] = useState(pack ? Math.floor(product.stock.total / pack.factor) : 0);
  const [rest, setRest] = useState(pack ? product.stock.total % pack.factor : product.stock.total);
  const [reason, setReason] = useState("");
  const [unitCost, setUnitCost] = useState(product.lastCost ? Math.round(product.lastCost) : 0);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const target = (pack ? packs * pack.factor : 0) + rest;
  const diff = target - product.stock.total;
  const perUnit = product.lastCost ?? unitCost;
  const value = Math.round(Math.abs(diff) * (perUnit || 0));
  const needsCost = diff > 0 && !product.lastCost;

  const save = async () => {
    setError(null);
    if (diff === 0) return setError("Qoldiq oʻzgarmadi");
    if (reason.trim().length < 3) return setError("Sababini tanlang yoki yozing");
    if (needsCost && !unitCost) return setError("Tan narxini kiriting");
    setBusy(true);
    try {
      const p = await api.post<Product>(`/api/products/${product.id}/adjust`, { qty: target, reason: reason.trim(), unitCost: needsCost ? unitCost : null });
      toast(`Qoldiq oʻzgardi: ${formatNumber(product.stock.total)} → ${formatNumber(target)} ${product.baseUnit}`);
      onDone(p);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const num = (v: string) => Math.max(0, Number(v.replace(/\D/g, "")) || 0);

  return (
    <Modal
      open
      onClose={onClose}
      title={`Qoldiqni oʻzgartirish: ${product.name}`}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} disabled={diff === 0} onClick={save}>
            Saqlash
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <div className="rounded-2xl bg-raised px-4 py-3 shadow-soft-sm">
          <p className="text-[13px] text-muted">Dasturdagi qoldiq</p>
          <p className="text-price text-[20px] font-semibold">{qtyWithPacks(product.stock.total, product.baseUnit, product.units)}</p>
        </div>
        <div className={cn("grid gap-3", pack && "grid-cols-2")}>
          {pack && (
            <Field label={`Haqiqatda: ${pack.name}`}>
              <Input autoFocus inputMode="numeric" value={String(packs)} onChange={(e) => setPacks(num(e.target.value))} className="text-[17px] font-semibold" />
            </Field>
          )}
          <Field label={pack ? `+ ${product.baseUnit}` : `Haqiqatda nechta ${product.baseUnit}`}>
            <Input autoFocus={!pack} inputMode="numeric" value={String(rest)} onChange={(e) => setRest(num(e.target.value))} className="text-[17px] font-semibold" />
          </Field>
        </div>
        {diff !== 0 && (
          <p className={cn("flex items-center gap-2 text-[15px] font-medium", diff < 0 ? "text-sale" : "text-ok")}>
            {formatNumber(product.stock.total)} <ArrowRight className="size-4" /> {formatNumber(target)} {product.baseUnit}
            <span className="text-[13px]">
              ({diff > 0 ? "+" : ""}
              {formatNumber(diff)}
              {value ? `, ${diff < 0 ? "−" : "+"}${formatNumber(value)} soʻm tannarxda` : ""})
            </span>
          </p>
        )}
        {diff < 0 && <p className="-mt-2 text-[12.5px] text-muted">Kamomad sifatida yoziladi (5910): Buxgalteriya → Kamomadlar boʻlimida aybdorga yoki xarajatga hal qilinadi.</p>}
        {diff > 0 && !needsCost && <p className="-mt-2 text-[12.5px] text-muted">Ortiqcha oxirgi partiya tannarxida kirim qilinadi (boshqa daromad, 9390).</p>}
        {needsCost && (
          <Field label={`Tan narxi (1 ${product.baseUnit})`} hint="Bu tovar omborga hali kirmagan, shuning uchun tan narxi kerak">
            <MoneyInput value={unitCost} onValue={setUnitCost} />
          </Field>
        )}
        <Field label="Sababi *" hint="Jurnalga kim, qachon va nima uchun oʻzgartirgani yoziladi">
          <div className="mb-2 flex flex-wrap gap-1.5">
            {REASONS.map((r) => (
              <button key={r} type="button" onClick={() => setReason(r)} className={cn("h-8 cursor-pointer rounded-full px-3 text-[12px] font-medium", reason === r ? "bg-brass text-surface" : "neu-press text-muted")}>
                {r}
              </button>
            ))}
          </div>
          <Input aria-label="Sabab" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="yoki oʻzingiz yozing" />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}

// ================================================================ Tarix (kim, qachon, nimani)

type LogItem = { id: number; createdAt: string; actor: string; action: string; label: string; target?: string | null; details: Record<string, unknown> | null };
type MoveItem = { id: number; createdAt: string; kind: string; label: string; qty: number; cost: number; user: string };

const val = (v: unknown) => (typeof v === "number" ? formatNumber(v) : typeof v === "boolean" ? (v ? "ha" : "yoʻq") : v === null || v === undefined || v === "" ? "—" : String(v));

const HIDDEN = new Set(["productId", "methodLabel", "baseUnit"]);
const METHOD: Record<string, string> = { cash: "naqd", card: "karta", transfer: "oʻtkazma", bank: "bank", credit: "nasiya" };
const KEY_LABELS: Record<string, string> = {
  amount: "Summa",
  method: "Usul",
  note: "Izoh",
  total: "Jami",
  discount: "Chegirma",
  reason: "Sabab",
  number: "Raqam",
  count: "Soni",
  qty: "Miqdor",
  price: "Narx",
  oldPrice: "Eski narx",
  newPrice: "Yangi narx",
  cash: "Naqd",
  card: "Karta",
  counted: "Sanaldi",
  expected: "Kutilgan",
  diff: "Farq",
  shortage: "Kamomad",
  surplus: "Ortiqcha",
  supplier: "Yetkazib beruvchi",
  customer: "Mijoz",
  period: "Davr",
  role: "Rol",
  username: "Login",
  approvedBy: "Ruxsat berdi",
};

/** Jurnal yozuvi tafsilotlarini odam tilida ko'rsatish (tovar tarixi va umumiy jurnal uchun). */
export function AuditDetails({ action, details }: { action: string; details: Record<string, unknown> | null }) {
  if (!details) return null;
  const d = details as Record<string, never>;
  const lines: ReactNode[] = [];
  if (Array.isArray(d.changes)) {
    for (const c of d.changes as { field: string; from: unknown; to: unknown }[])
      lines.push(
        <span key={c.field}>
          {c.field}: <s className="text-muted">{val(c.from)}</s> → <b>{val(c.to)}</b>
        </span>,
      );
  }
  if (action === "stock.adjust" || action === "stock.receive") {
    lines.push(
      <span key="qty">
        Qoldiq: <s className="text-muted">{val(d.before)}</s> → <b>{val(d.after)}</b> {d.baseUnit ?? ""}
      </span>,
    );
    if (action === "stock.receive") lines.push(<span key="r">{`${val(d.qty)} ${d.unit ?? ""} × ${val(d.cost)} = ${val(d.total)} soʻm, hujjat ${d.doc ?? ""}`}</span>);
    if (d.price) lines.push(<span key="p">{`Sotuv narxi: ${val((d.price as { from: number }).from)} → ${val((d.price as { to: number }).to)}`}</span>);
    if (d.reason) lines.push(<span key="why">Sabab: {String(d.reason)}</span>);
  }
  if (action === "product.create" && d.received) {
    const r = d.received as { qty: number; cost: number; doc: string };
    lines.push(<span key="rc">{`Omborga: ${val(r.qty)} × ${val(r.cost)} soʻm (${r.doc})`}</span>);
  }
  if (action === "product.create" && d.prices) lines.push(<span key="pr">{"Narx: " + Object.entries(d.prices as Record<string, number>).map(([k, v]) => `${formatNumber(v)}/${k}`).join(", ")}</span>);
  if (!lines.length) {
    const simple = Object.entries(d).filter(([k, v]) => !HIDDEN.has(k) && v !== null && v !== "" && typeof v !== "object");
    if (!simple.length) return null;
    lines.push(<span key="s">{simple.map(([k, v]) => `${KEY_LABELS[k] ?? k}: ${k === "method" ? (METHOD[String(v)] ?? v) : val(v)}`).join(" · ")}</span>);
  }
  return <span className="flex flex-col gap-0.5 text-[13px]">{lines}</span>;
}

export function HistoryModal({ product, onClose }: { product: Product; onClose: () => void }) {
  const [tab, setTab] = useState<"log" | "moves">("log");
  const h = useData(() => api.get<{ log: LogItem[]; moves: MoveItem[]; baseUnit: string }>(`/api/products/${product.id}/history`), [product.id]);
  return (
    <Modal open onClose={onClose} wide title={`Tarix: ${product.name}`}>
      <Segmented
        className="mb-4"
        label="Tarix"
        value={tab}
        onChange={setTab}
        options={[
          { value: "log", label: "Kim nimani oʻzgartirdi" },
          { value: "moves", label: "Ombor harakatlari" },
        ]}
      />
      <ErrorNote message={h.error} />
      {h.loading && !h.data ? (
        <Loading />
      ) : tab === "log" ? (
        <Table>
          <thead>
            <tr>
              <Th>Vaqt</Th>
              <Th>Kim</Th>
              <Th>Nima qildi</Th>
            </tr>
          </thead>
          <tbody>
            {h.data?.log.map((r) => (
              <tr key={r.id}>
                <Td className="whitespace-nowrap text-muted">{formatDateTime(r.createdAt)}</Td>
                <Td className="whitespace-nowrap">{r.actor}</Td>
                <Td>
                  <span className="font-medium">{r.label}</span>
                  <AuditDetails action={r.action} details={r.details} />
                </Td>
              </tr>
            ))}
            {!h.data?.log.length && (
              <tr>
                <Td colSpan={3} className="text-center text-muted">
                  Hali oʻzgarish yoʻq
                </Td>
              </tr>
            )}
          </tbody>
        </Table>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Vaqt</Th>
              <Th>Harakat</Th>
              <Th>Kim</Th>
              <Th right>Miqdor</Th>
              <Th right>Tannarx</Th>
            </tr>
          </thead>
          <tbody>
            {h.data?.moves.map((m) => (
              <tr key={m.id}>
                <Td className="whitespace-nowrap text-muted">{formatDateTime(m.createdAt)}</Td>
                <Td>{m.label}</Td>
                <Td>{m.user}</Td>
                <Td right className={m.qty < 0 ? "text-sale" : "text-ok"}>
                  {m.qty > 0 ? "+" : ""}
                  {formatNumber(m.qty)} {h.data?.baseUnit}
                </Td>
                <Td right className="text-muted">
                  {formatNumber(m.cost)}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
    </Modal>
  );
}

// ================================================================ Tovar kartochkasi

export function ProductCard({ product, canWrite, showCost, onClose, onChanged, onEdit }: { product: Product; canWrite: boolean; showCost: boolean; onClose: () => void; onChanged: (p: Product) => void; onEdit: () => void }) {
  const [mode, setMode] = useState<"receive" | "adjust" | "history" | null>(null);
  const [imgBusy, setImgBusy] = useState(false);
  const toast = useToast();
  const def = product.units.find((u) => u.isDefault) ?? product.units[0];
  const cost = product.lastCost ? Math.round(product.lastCost * def.factor) : null;
  const done = (p: Product) => {
    setMode(null);
    onChanged(p);
  };
  return (
    <>
      <Modal
        open={!mode}
        onClose={onClose}
        wide
        title={product.name}
        footer={
          <>
            <Button variant="soft" className="mr-auto" onClick={() => setMode("history")}>
              <History /> Tarix
            </Button>
            {canWrite && (
              <>
                <Button variant="soft" onClick={onEdit}>
                  <Pencil /> Tahrirlash
                </Button>
                <Button variant="soft" onClick={() => setMode("adjust")}>
                  <PackageMinus /> Qoldiqni oʻzgartirish
                </Button>
                <Button onClick={() => setMode("receive")}>
                  <PackagePlus /> Kirim qilish
                </Button>
              </>
            )}
          </>
        }
      >
        <div className="mb-5 grid gap-5 sm:grid-cols-[180px_1fr]">
          <div>
            <ImagePicker
              value={product.image ?? product.thumb ?? null}
              disabled={!canWrite || imgBusy}
              onChange={async (img) => {
                setImgBusy(true);
                try {
                  onChanged(await saveProductImage(product.id, img));
                  toast(img ? "Rasm saqlandi" : "Rasm olib tashlandi");
                } catch (e) {
                  toast((e as Error).message, "bad");
                } finally {
                  setImgBusy(false);
                }
              }}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-3">
            <div className="flex flex-wrap gap-1.5">
              {product.category && <Badge>{product.category}</Badge>}
              {product.prescription && <Badge tone="warn">Retsept bilan</Badge>}
              {product.marked && <Badge>Markirovka</Badge>}
              {product.lowStock && <Badge tone="warn">Kam qolgan</Badge>}
              {product.stock.sellable === 0 && <Badge tone="bad">Tugagan</Badge>}
              {product.stock.expired > 0 && <Badge tone="bad">{product.stock.expired} muddati oʻtgan</Badge>}
              {!product.isActive && <Badge>Arxivda</Badge>}
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              <Tile label="Omborda" value={qtyWithPacks(product.stock.sellable, product.baseUnit, product.units)} />
              <Tile label={`Sotish narxi (1 ${def.name})`} value={`${formatNumber(def.price)} soʻm`} strong />
              {showCost && <Tile label={`Tan narxi (1 ${def.name})`} value={cost ? `${formatNumber(cost)} soʻm` : "—"} hint={cost && def.price ? `Ustama ${Math.round(((def.price - cost) / cost) * 100)}%` : undefined} />}
            </div>
            {product.units.length > 1 && (
              <div className="flex flex-wrap gap-2">
                {product.units.map((u) => (
                  <span key={u.id} className="rounded-full bg-raised px-3 py-1.5 text-[13px] shadow-soft-sm">
                    1 {u.name}
                    {u.factor > 1 ? ` (${u.factor} ${product.baseUnit})` : ""}: <b>{formatNumber(u.price)}</b>
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
        {/* To'liq ma'lumot: kiritilmagan maydonlar ham ko'rinadi — nimani to'ldirish kerakligi bilinsin */}
        <DetailGroup title="Asosiy">
          <Row k="Nomi" v={product.name} />
          <Row k="Ichki kod (artikul)" v={product.code} />
          <Row k="Kategoriya" v={product.category} />
          <Row k="Shtrix-kod" v={product.barcodes.map((b) => (b.unit ? `${b.code} (${b.unit})` : b.code)).join(", ")} />
          <Row k="Asosiy birlik" v={product.baseUnit} />
          <Row k="Holat" v={product.isActive ? "Faol" : "Arxivda"} />
        </DetailGroup>
        <DetailGroup title="Ombor va narx">
          <Row k="Sotiladigan qoldiq" v={qtyWithPacks(product.stock.sellable, product.baseUnit, product.units)} />
          <Row k="Jami qoldiq (muddati oʻtgan bilan)" v={`${formatNumber(product.stock.total)} ${product.baseUnit}`} />
          <Row k="Yaqin muddat" v={product.stock.nearestExpiry ? product.stock.nearestExpiry.split("-").reverse().join(".") : null} />
          <Row k="Kam qolsa ogohlantirish" v={product.minStock ? `${formatNumber(product.minStock)} ${product.baseUnit}` : null} />
          {showCost && <Row k="Ombordagi qiymati (tannarx)" v={`${formatNumber(product.stock.value ?? 0)} soʻm`} />}
          {product.units.map((u) => (
            <Row key={u.id} k={`Narx: 1 ${u.name}${u.factor > 1 ? ` (${u.factor} ${product.baseUnit})` : ""}`} v={`${formatNumber(u.price)} soʻm`} />
          ))}
        </DetailGroup>
        <DetailGroup title="Preparat">
          <Row k="Taʼsir etuvchi modda" v={product.activeSubstance} />
          <Row k="Ishlab chiqaruvchi" v={product.manufacturer} />
          <Row k="Ishlab chiqarilgan mamlakat" v={product.country} />
          <Row k="Dori shakli" v={product.dosageForm} />
          <Row k="Roʻyxatdan oʻtganlik guvohnomasi" v={product.registrationNo} />
          <Row k="Qaysi hayvonlar uchun" v={product.animals.join(", ")} />
          <Row k="Retsept bilan" v={product.prescription ? "Ha" : "Yoʻq"} />
          <Row k="Saqlash joyi" v={product.storage} />
          <Row k="Saqlash harorati" v={product.storageMin != null || product.storageMax != null ? `${product.storageMin ?? "…"} … ${product.storageMax ?? "…"} °C` : null} />
          <Row
            k="Karantin (kutish muddati)"
            v={product.withdrawalMeat != null || product.withdrawalMilk != null ? [product.withdrawalMeat != null && `goʻsht ${product.withdrawalMeat} kun`, product.withdrawalMilk != null && `sut ${product.withdrawalMilk} kun`].filter(Boolean).join(", ") : null}
          />
          <Row k="Qaytarish" v={product.nonReturnable ? "Faqat nuqson boʻlsa (sababi bilan)" : "Odatdagidek"} />
        </DetailGroup>
        <DetailGroup title="Soliq va fiskal">
          <Row k="IKPU (MXIK)" v={product.ikpuCode} />
          <Row k="Qadoq kodi" v={product.packageCode} />
          <Row k="QQS" v={product.vatRate ? `${product.vatRate}%` : "QQSsiz"} />
          <Row k="Markirovka (Asl belgisi)" v={product.marked ? "Ha" : "Yoʻq"} />
        </DetailGroup>
        <DetailGroup title="Qoʻshimcha">
          <Row k="Izoh" v={product.note} />
          <Row k="Qoʻshilgan" v={product.createdAt ? formatDateTime(product.createdAt) : null} />
          <Row k="Oxirgi oʻzgarish" v={product.updatedAt ? formatDateTime(product.updatedAt) : null} />
        </DetailGroup>
        <BatchList product={product} showCost={showCost} />
      </Modal>
      {mode === "receive" && <ReceiveModal product={product} onClose={() => setMode(null)} onDone={done} />}
      {mode === "adjust" && <AdjustModal product={product} onClose={() => setMode(null)} onDone={done} />}
      {mode === "history" && <HistoryModal product={product} onClose={() => setMode(null)} />}
    </>
  );
}

/** Ombordagi qoldiq qaysi partiyalardan iborat: muddat (FEFO tartibida — birinchi sotiladigani tepada), qoldiq, tannarx. */
function BatchList({ product, showCost }: { product: Product; showCost: boolean }) {
  const list = useData(() => api.get<Batch[]>("/api/batches", { productId: product.id }), [product.id, product.stock.sellable]);
  const rows = list.data ?? [];
  if (list.error) return <ErrorNote message={list.error} />;
  if (!list.data) return <Loading />;
  return (
    <div className="mt-5">
      <p className="mb-2 text-[13px] text-muted">Partiyalar {rows.length > 0 && `(${rows.length}) — birinchi sotiladigani tepada`}</p>
      {rows.length === 0 ? (
        <p className="text-[13px] text-muted">Omborda partiya yoʻq</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {rows.map((b) => (
            <li key={b.id} className="neu-inset flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 rounded-2xl px-4 py-2.5 text-[13px]">
              <span className="min-w-0">
                <span className="font-medium">{b.batchNo ? `№ ${b.batchNo}` : "Raqamsiz partiya"}</span>
                <span className={cn("ml-2", b.expired ? "text-sale" : b.daysLeft != null && b.daysLeft <= 90 ? "text-warn" : "text-muted")}>
                  {b.expiry ? `muddati ${b.expiry.split("-").reverse().join(".")}${b.expired ? " — oʻtgan" : b.daysLeft != null ? ` (${b.daysLeft} kun)` : ""}` : "muddatsiz"}
                </span>
                <span className="block text-muted">
                  kirim {b.receivedAt.slice(0, 10).split("-").reverse().join(".")}
                  {b.supplier ? ` · ${b.supplier}` : ""}
                  {showCost && b.unitCost != null ? ` · tannarx ${formatNumber(Math.round(b.unitCost))} / ${product.baseUnit}` : ""}
                </span>
              </span>
              <span className="text-price font-semibold">
                {qtyWithPacks(b.qtyLeft, product.baseUnit, product.units)}
                <span className="font-normal text-muted"> / {formatNumber(b.qtyIn)}</span>
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Tile({ label, value, hint, strong }: { label: string; value: ReactNode; hint?: string; strong?: boolean }) {
  return (
    <div className="rounded-2xl bg-raised px-4 py-3 shadow-soft-sm">
      <p className="text-[12px] text-muted">{label}</p>
      <p className={cn("text-price mt-0.5 text-[17px]", strong && "font-semibold")}>{value}</p>
      {hint && <p className="text-[12px] text-muted">{hint}</p>}
    </div>
  );
}

function DetailGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-4">
      <h3 className="mb-1 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">{title}</h3>
      <dl className="grid gap-x-6 rounded-2xl bg-raised px-4 py-1 text-[14px] shadow-soft-sm sm:grid-cols-2">{children}</dl>
    </section>
  );
}

function Row({ k, v }: { k: string; v: ReactNode }) {
  const empty = v === null || v === undefined || v === "";
  return (
    <div className="flex justify-between gap-3 border-b border-line/50 py-2">
      <dt className="text-muted">{k}</dt>
      <dd className={cn("text-right", empty && "text-muted/70 italic")}>{empty ? "Kiritilmagan" : v}</dd>
    </div>
  );
}
