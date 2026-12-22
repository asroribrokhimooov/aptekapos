"use client";
import { DemandDialog } from "@/components/missed-demand";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Barcode, Clock3, CreditCard, FileDown, Lock, Minus, PauseCircle, Percent, Plus, Printer, QrCode, RotateCcw, ScanLine, Trash2, UserRound, Wallet, X } from "lucide-react";
import { api, ApiError, type Category, type Customer, type Paged, type Product, type Sale, type Shift } from "@/lib/api";
import { printError, printPage, savePdf } from "@/lib/print";
import { useSession } from "@/lib/session";
import { useData, useDebounced } from "@/lib/use-data";
import { cn, formatDate, formatNumber, formatPrice, formatTime, methodLabel, qtyWithPacks } from "@/lib/utils";
import { anyModalOpen, Badge, Button, Confirm, DateInput, ErrorNote, Field, Input, Modal, MoneyInput, Pager, Segmented, Select, Textarea, useToast } from "@/components/ui";
import { CustomerPicker, useApproval } from "@/components/pickers";
import { paymentRequestId } from "@/components/party";
import { productSorts, productViews } from "@/lib/product-layout";
import { ProductThumb } from "@/components/product-image";
import { AcquiringSummary, customerFee, quoteAcquiring, type AcquiringRates } from "@/components/acquiring";
import { PrintArea, SaleReceipt, ShiftReceipt, receiptStatus } from "@/components/receipt";
import { ReturnModal, ShiftSummary } from "@/components/sale-tools";
import { EraGuide, FiscalAttach, FiscalScanPicker, fixLayout, isFiscalQr } from "@/components/fiscal";

type CartItem = { key: string; product: Product; unitId: number; qty: number; price: number | null; discount: number; codes: string[] };
type Held = { id: number; label: string; payload: { items: CartItem[]; customer: Customer | null; discountPct: number; discount: number }; createdAt: string; userId: number | null; user: string };
type Draft = { items: CartItem[]; customer: Customer | null; discountPct: number; discount: number; heldId: number | null; savedAt: number };

/** Ochiq chek brauzerda saqlanadi: sahifa yangilansa yoki tasodifan yopilsa ham savat yo'qolmaydi. */
const draftKey = (userId: number) => `aptekapos-cart-${userId}`;
const DRAFT_TTL = 12 * 3600 * 1000;

/** Saqlangan tovarlarni serverdan qayta yuklaydi: narx, qoldiq yoki birlik o'zgargan bo'lishi mumkin. */
async function refreshItems(list: CartItem[]) {
  const fresh = await Promise.all(list.map((i) => api.get<Product>(`/api/products/${i.product.id}`).catch((e) => {
    if (e instanceof ApiError && e.status === 404) return null;
    throw e;
  })));
  const restored: CartItem[] = [];
  const dropped: string[] = [];
  list.forEach((i, n) => {
    const p = fresh[n];
    if (!p || !p.isActive || !p.units.some((u) => u.id === i.unitId)) dropped.push(i.product.name);
    else restored.push({ ...i, product: p, qty: Math.min(MAX_QTY, Math.max(1, Math.round(i.qty) || 1)) });
  });
  return { restored, dropped };
}

const unitOf = (item: CartItem) => item.product.units.find((u) => u.id === item.unitId) ?? item.product.units[0];
const priceOf = (item: CartItem) => item.price ?? unitOf(item).price;
const lineGross = (item: CartItem) => priceOf(item) * item.qty;
const lineTotal = (item: CartItem) => Math.max(0, lineGross(item) - item.discount);
const MAX_QTY = 1_000_000;

export default function PosPage() {
  const { settings, me } = useSession();
  const toast = useToast();
  const approval = useApproval();

  const [confirmClear, setConfirmClear] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [shift, setShift] = useState<Shift | null | undefined>(undefined);
  const [items, setItems] = useState<CartItem[]>([]);
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [discountPct, setDiscountPct] = useState(0);
  const [discount, setDiscount] = useState(0);
  const [heldId, setHeldId] = useState<number | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const [modal, setModal] = useState<null | "pay" | "customer" | "discount" | "held" | "return" | "close" | "marking" | "cashop">(null);
  const [receipt, setReceipt] = useState<Sale | null>(null);
  // Oxirgi yakunlangan chek: savat bo'sh paytda o'ng panelda ko'rinadi (qayta chop etish uchun)
  const [lastSale, setLastSale] = useState<Sale | null>(null);
  const [catalogRevision, setCatalogRevision] = useState(0);
  const [reprint, setReprint] = useState(false);
  const [printShift, setPrintShift] = useState<Shift | null>(null);
  // Asosiy qidiruvga ERA chekining QR-kodi skanerlansa — qaysi sotuvga biriktirishni so'raymiz
  const [fiscalScan, setFiscalScan] = useState<string | null>(null);
  const search = useRef<HTMLInputElement>(null);

  const loadShift = useCallback(() => api.get<Shift | null>("/api/shifts/current").then((s) => { setShift(s); setLoadError(""); }, (e: Error) => setLoadError(e.message)), []);
  useEffect(() => {
    loadShift();
  }, [loadShift]);

  // Ochiq chekni saqlash va sahifa qayta ochilganda tiklash (har xodimning o'z savati)
  const [draftError, setDraftError] = useState("");
  const [draftReady, setDraftReady] = useState(false);
  const meId = me?.id;
  useEffect(() => {
    if (!meId || draftReady) return;
    let raw: Draft | null = null;
    try {
      raw = JSON.parse(localStorage.getItem(draftKey(meId)) || "null") as Draft | null;
    } catch {
      raw = null;
    }
    if (!raw || !Array.isArray(raw.items) || !raw.items.length || raw.items.some((i) => !i?.product?.id) || Date.now() - (raw.savedAt || 0) > DRAFT_TTL) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setDraftReady(true);
      return;
    }
    const saved = raw;
    refreshItems(saved.items).then(({ restored, dropped }) => {
      setItems((cur) => (cur.length ? cur : restored));
      setCustomer((c) => c ?? saved.customer);
      setDiscountPct(saved.discountPct || 0);
      setDiscount(saved.discount || 0);
      setHeldId(saved.heldId ?? null);
      setDraftReady(true);
      if (restored.length) toast(`Yakunlanmagan chek tiklandi (${restored.length} xil tovar)`, "info");
      if (dropped.length) toast(`Olib tashlandi (oʻchirilgan yoki oʻzgargan): ${dropped.join(", ")}`, "bad");
    }).catch(() => setDraftError("Savatni tiklab boʻlmadi. Saqlangan chek oʻchirilmagan."));
  }, [meId, draftReady, toast]);
  useEffect(() => {
    if (!meId || !draftReady) return;
    try {
      if (items.length || customer) localStorage.setItem(draftKey(meId), JSON.stringify({ items, customer, discountPct, discount, heldId, savedAt: Date.now() } satisfies Draft));
      else localStorage.removeItem(draftKey(meId));
    } catch {
      /* brauzer xotirasi to'lgan — savat faqat ekranda qoladi */
    }
  }, [meId, draftReady, items, customer, discountPct, discount, heldId]);

  const subtotal = items.reduce((a, i) => a + lineGross(i), 0);
  const lineDiscounts = items.reduce((a, i) => a + Math.min(i.discount, lineGross(i)), 0);
  const afterLines = subtotal - lineDiscounts;
  const extra = discount + Math.round((afterLines * Math.round(discountPct * 100)) / 10000);
  const requested = new Map<number, number>();
  for (const item of items) requested.set(item.product.id, (requested.get(item.product.id) ?? 0) + item.qty * unitOf(item).factor);
  const short = items.find((i) => (requested.get(i.product.id) ?? 0) > i.product.stock.sellable);
  const issue = subtotal > 1e12 ? "Chek summasi juda katta" :
    extra > afterLines || items.some(i => i.discount > lineGross(i)) ? "Chegirmani qayta kiriting. U jami summadan oshdi" :
    short ? short.product.name + " uchun ombor qoldigʻi yetarli emas" :
    items.some(i => !priceOf(i)) ? "Narxi yoʻq tovarni tekshiring" : "";
  const total = Math.max(0, afterLines - extra);

  const focusSearch = () => window.setTimeout(() => search.current?.focus(), 30);

  const add = useCallback(
    (product: Product, unitId?: number | null, markingCode?: string | null) => {
      const uid = unitId ?? product.units.find((u) => u.isDefault)?.id ?? product.units[0]?.id;
      if (!uid) return;
      if (markingCode && items.some(item => item.codes.includes(markingCode))) {
        toast("Bu markirovka kodi savatda bor", "bad");
        return;
      }
      setItems((list) => {
        if (markingCode && list.some(item => item.codes.includes(markingCode))) return list;
        const idx = list.findIndex((i) => i.product.id === product.id && i.unitId === uid && i.price === null && i.discount === 0);
        if (idx >= 0) {
          const next = [...list];
          const it = next[idx];
          next[idx] = { ...it, qty: Math.min(MAX_QTY, it.qty + 1), codes: markingCode && !it.codes.includes(markingCode) ? [...it.codes, markingCode] : it.codes };
          setSelected(it.key);
          return next;
        }
        const key = `${product.id}-${uid}-${Date.now()}`;
        setSelected(key);
        return [...list, { key, product, unitId: uid, qty: 1, price: null, discount: 0, codes: markingCode ? [markingCode] : [] }];
      });
      const quarantine = [product.withdrawalMeat != null && `goʻsht ${product.withdrawalMeat} kun`, product.withdrawalMilk != null && `sut ${product.withdrawalMilk} kun`].filter(Boolean).join(", ");
      if (product.stock.sellable <= 0) toast(`«${product.name}» omborda yoʻq`, "bad");
      else if (product.prescription) toast(`«${product.name}» — retsept boʻyicha beriladi`, "info");
      else if (quarantine) toast(`«${product.name}»: karantin — ${quarantine}. Mijozga ayting`, "info");
    },
    [items, toast],
  );

  const update = (key: string, patch: Partial<CartItem>) => setItems((list) => list.map((i) => (i.key === key ? { ...i, ...patch } : i)));
  const remove = (key: string) => setItems((list) => list.filter((i) => i.key !== key));
  const reset = () => {
    setItems([]);
    setCustomer(null);
    setDiscount(0);
    setDiscountPct(0);
    setHeldId(null);
  };
  const clear = () => {
    reset();
    focusSearch();
  };

  const hold = async () => {
    if (!items.length) return;
    try {
      await api.post("/api/pos/held", { label: customer?.name || `${items[0].product.name}${items.length > 1 ? ` +${items.length - 1}` : ""}`, payload: { items, customer, discountPct, discount }, replaceId: heldId });
      toast("Chek kechiktirildi");
      clear();
    } catch (e) {
      toast((e as Error).message, "bad");
    }
  };

  // Mijoz tanlanganda uning doimiy chegirmasi qo'llanadi (agar kassir boshqa chegirma bermagan bo'lsa).
  // Ekrandagi jami va serverdagi chek har doim bir xil bo'lishi uchun foiz so'rovda aniq yuboriladi.
  const pickCustomer = (c: Customer | null) => {
    const prev = customer?.discountPct ?? 0;
    setCustomer(c);
    if (!discount && (discountPct === 0 || discountPct === prev)) setDiscountPct(c?.discountPct ?? 0);
  };

  // Tezkor tugmalar (biror oyna ochiq bo'lsa — ishlamaydi: to'lov oynasi ustiga yana bittasi ochilmasin)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.key === "F2" || e.key === "F4" || e.key === "F8") && anyModalOpen()) return;
      if (e.key === "F2") {
        e.preventDefault();
        search.current?.focus();
      } else if (e.key === "F4" && items.length && shift) {
        e.preventDefault();
        if (issue) toast(issue, "bad");
        else setModal("pay");
      } else if (e.key === "F8") {
        e.preventDefault();
        hold();
      } else if (!modal && !receipt && !fiscalScan && document.activeElement === document.body && e.key.length === 1 && !e.ctrlKey && !e.metaKey) {
        // Skaner sahifaga yozsa — qidiruv maydoniga yo'naltiramiz
        search.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (draftError) return <div className="mx-auto mt-10 max-w-lg"><ErrorNote message={draftError} /><Button className="mt-4" onClick={() => window.location.reload()}>Qayta urinish</Button></div>;
  if (loadError && !shift) return <div className="mx-auto mt-10 max-w-lg"><ErrorNote message={loadError} /><Button className="mt-4" onClick={loadShift}>Qayta urinish</Button></div>;
  if (shift === undefined || !draftReady) return <p className="p-6 text-muted">Yuklanmoqda…</p>;
  if (shift === null) return <OpenShift onOpened={(s) => setShift(s)} />;

  const width = settings?.pos.receiptWidth ?? 80;

  return (
    <div className="flex flex-col gap-4 lg:h-[calc(100dvh-2rem)]">
      <h1 className="sr-only">Kassa</h1>
      <ErrorNote message={loadError} />
      <Confirm open={confirmClear} title="Savat tozalansinmi?" text="Joriy tovarlar, mijoz va chegirma olib tashlanadi." danger confirmLabel="Savatni tozalash"
        onCancel={() => setConfirmClear(false)} onConfirm={() => { setConfirmClear(false); clear(); }} />
      {/* Yuqori panel */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="neu flex h-11 min-w-0 items-center gap-2 rounded-xl px-4 text-[13px]">
          <span className="size-2 shrink-0 rounded-full bg-ok" aria-hidden />
          <span className="truncate">
            Smena #{shift.number} · {shift.cashier}
            <span className="max-sm:hidden"> · {formatTime(shift.openedAt)} dan</span>
          </span>
        </div>
        <div className="neu hidden min-h-11 flex-wrap items-center gap-3 rounded-xl px-4 py-2 sm:flex"><span className="text-sm text-muted">Kassada</span><strong className="text-price text-[17px] font-semibold">{formatPrice(shift.report?.expectedCash)}</strong></div>
        <div className="ml-auto flex gap-2">
          {[
            { key: "held", label: "Kechiktirilgan", icon: Clock3 },
            { key: "return", label: "Qaytarish", icon: RotateCcw },
            { key: "cashop", label: "Pul", icon: Wallet },
            { key: "close", label: "Smenani yopish", icon: Lock },
          ].map(({ key, label, icon: Icon }) => (
            <Button key={key} variant="soft" title={label} aria-label={label} className="max-md:size-11 max-md:px-0" onClick={() => setModal(key as typeof modal)}>
              <Icon /> <span className="max-md:hidden">{label}</span>
            </Button>
          ))}
        </div>
      </div>

      <div className="grid min-h-0 flex-1 gap-5 lg:grid-cols-[minmax(0,1fr)_385px] xl:grid-cols-[minmax(0,1fr)_460px]">
        {/* Chap: qidiruv va savat */}
        <section className="neu flex min-h-72 min-w-0 flex-col rounded-[22px] p-4 md:p-5">
          <ScanBox inputRef={search} onAdd={add} onFiscal={setFiscalScan} />
          <div className="mt-3 min-h-0 flex-1 overflow-y-auto">
            {items.length > 0 && (
              <ul className="flex flex-col gap-1.5">
                {items.map((it, idx) => (
                  <CartRow
                    key={it.key}
                    index={idx + 1}
                    item={it}
                    active={selected === it.key}
                    canEditPrice={Boolean(settings?.pos.allowPriceEdit || me?.role === "owner" || me?.role === "manager")}
                    markingRequired={Boolean(settings?.pos.markingRequired)}
                    onSelect={() => setSelected(it.key)}
                    onChange={(p) => update(it.key, p)}
                    onRemove={() => remove(it.key)}
                    onMarking={() => {
                      setSelected(it.key);
                      setModal("marking");
                    }}
                  />
                ))}
              </ul>
            )}
            <QuickProducts add={add} withCart={items.length > 0} refreshKey={catalogRevision} />
          </div>
        </section>

        {/* O'ng: jami va to'lov */}
        <aside className="pos-check neu flex min-h-0 flex-col gap-5 rounded-[22px] p-4 md:p-6 lg:overflow-y-auto">
          <div className="flex items-center justify-between"><h2 className="text-title text-[22px]">Joriy chek</h2><Badge tone="accent">{items.length} xil tovar</Badge></div>
          <div className="flex items-center gap-1">
          <button type="button" onClick={() => setModal("customer")} className="neu-press flex min-h-14 min-w-0 flex-1 cursor-pointer items-center gap-3 rounded-2xl px-4 text-left">
            <UserRound className="size-5 text-muted" />
            {customer ? (
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[14px] font-medium">{customer.name}</span>
                <span className="block text-[12px] text-muted">
                  {customer.phone || "—"}
                  {customer.debt > 0 && <span className={customer.overdue ? "text-sale" : "text-warn"}> · qarz {formatPrice(customer.debt)}</span>}
                  {customer.discountPct > 0 && ` · chegirma ${customer.discountPct}%`}
                </span>
              </span>
            ) : (
              <span className="flex-1 text-[14px] text-muted">Mijoz (ixtiyoriy, nasiya uchun shart)</span>
            )}
            </button>
            {customer && <Button variant="ghost" aria-label="Mijozni olib tashlash" onClick={() => pickCustomer(null)}><X /></Button>}
          </div>

          <div className="sale-totals flex flex-col rounded-2xl text-[15px]">
            <div className="flex justify-between">
              <span className="text-muted">Tovarlar ({items.reduce((a, i) => a + i.qty, 0)})</span>
              <span className="text-price">{formatPrice(subtotal)}</span>
            </div>
            <button type="button" onClick={() => setModal("discount")} className="-mx-2 -my-1.5 flex min-h-9 cursor-pointer items-center justify-between rounded-xl px-2 py-1.5 text-left hover:bg-sunken/60">
              <span className="flex items-center gap-1.5 text-muted">
                <Percent className="size-3.5" /> Chegirma {discountPct ? `${discountPct}%` : ""}
              </span>
              <span className="text-price">{lineDiscounts + extra ? `−${formatPrice(lineDiscounts + extra)}` : "qoʻshish"}</span>
            </button>
            <div className="mt-1 flex items-end justify-between border-t border-line pt-3">
              <span className="text-[15px] font-medium">Jami</span>
              <span className="grand-total text-price text-display text-brass">{formatPrice(total)}</span>
            </div>
          </div>

          <SelectedInfo item={items.find((i) => i.key === selected) ?? items[items.length - 1] ?? null} />
          {!items.length && lastSale && (
            <div className="hidden rounded-2xl border border-line px-4 py-3 text-[13px] lg:block">
              <div className="flex items-center justify-between gap-2">
                <p className="font-medium">Oxirgi chek № {lastSale.number}</p>
                <span className="text-[12px] text-muted">{formatTime(lastSale.createdAt)}</span>
              </div>
              <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12.5px]">
                {receiptStatus(lastSale) && <dt className="col-span-2 text-warn">{receiptStatus(lastSale)}</dt>}
                <dt className="text-muted">{receiptStatus(lastSale) ? "Sof savdo" : "Jami"}</dt>
                <dd className="text-price text-right">{formatPrice(lastSale.total - lastSale.returnedTotal)}</dd>
                {lastSale.change > 0 && (
                  <>
                    <dt className="text-muted">Qaytim</dt>
                    <dd className="text-price text-right">{formatPrice(lastSale.change)}</dd>
                  </>
                )}
                {lastSale.customer && (
                  <>
                    <dt className="text-muted">Mijoz</dt>
                    <dd className="truncate text-right">{lastSale.customer}</dd>
                  </>
                )}
              </dl>
              <Button variant="ghost" className="mt-2 h-9 w-full text-[13px]" onClick={() => { setReprint(true); setReceipt(lastSale); }}>
                <Printer /> Chekni ochish / chop etish
              </Button>
            </div>
          )}

          <div className="mt-auto grid grid-cols-2 gap-2">
            <Button variant="soft" onClick={hold} disabled={!items.length}>
              <PauseCircle /> Kechiktirish
            </Button>
            <Button variant="danger" onClick={() => setConfirmClear(true)} disabled={!items.length && !customer}>
              <Trash2 /> Tozalash
            </Button>
          </div>
          <ErrorNote message={issue} />
          <Button className="h-14 shrink-0 text-[17px]" disabled={!items.length || !!issue} title={!items.length ? "Avval tovar qoʻshing" : "F4"} onClick={() => setModal("pay")}>
            Toʻlash · {formatPrice(total)}
          </Button>
          {items.length > 0 && <p className="hidden text-center text-[11.5px] text-muted lg:block">F4 — toʻlov · F8 — kechiktirish · F2 — qidiruv</p>}
        </aside>
      </div>

      {/* Telefonda: jami va «To'lash» doim ko'rinib turadi (pastki menyu ustida) */}
      {items.length > 0 && (
        <div className="fixed inset-x-3 bottom-[calc(max(env(safe-area-inset-bottom),12px)+80px)] z-30 lg:hidden">
          <div className="neu-lg mx-auto flex max-w-md items-center gap-3 rounded-[22px] p-2 pl-4">
            <div className="min-w-0 flex-1">
              <p className="text-[11.5px] text-muted">{items.reduce((a, i) => a + i.qty, 0)} ta tovar · jami</p>
              <p className="text-price truncate text-[20px] font-semibold">{formatPrice(total)}</p>
            </div>
            <Button className="h-12 px-6 text-[15px]" onClick={() => issue ? toast(issue, "bad") : setModal("pay")}>
              Toʻlash
            </Button>
          </div>
        </div>
      )}

      <CustomerPicker
        open={modal === "customer"}
        onClose={() => setModal(null)}
        onPick={(c) => {
          pickCustomer(c);
          setModal(null);
          focusSearch();
        }}
      />

      <DiscountModal
        open={modal === "discount"}
        onClose={() => setModal(null)}
        pct={discountPct}
        sum={discount}
        max={afterLines}
        onApply={(pct, sum) => {
          setDiscountPct(pct);
          setDiscount(sum);
          setModal(null);
        }}
      />

      <MarkingModal
        open={modal === "marking"}
        item={items.find((i) => i.key === selected) ?? null}
        onClose={() => {
          setModal(null);
          focusSearch();
        }}
        onChange={(codes) => selected && update(selected, { codes })}
      />

      {modal === "pay" && (
        <PayModal
          open
          total={total}
          customer={customer}
          rx={[...new Set(items.filter((i) => i.product.prescription).map((i) => i.product.name))]}
          onClose={() => {
            setModal(null);
            focusSearch();
          }}
          onPay={async (payments, note, clientRef, prescription, expectedAcquiring) => {
            const body = (pin?: string) => ({
              lines: items.map((i) => ({ productId: i.product.id, unitId: i.unitId, qty: i.qty, expectedPrice: unitOf(i).price, price: i.price ?? undefined, discount: i.discount, markingCodes: i.codes })),
              payments,
              expectedAcquiring,
              customerId: customer?.id ?? null,
              discount,
              discountPct,
              note,
              heldId,
              approvePin: pin,
              clientRef,
              prescription: prescription ? { ...prescription, date: prescription.date || null } : null,
            });
            const sale = await approval.run((pin) => api.post<Sale>("/api/pos/sales", body(pin)));
            setModal(null);
            setReprint(false);
            setReceipt(sale);
            setLastSale(sale);
            setCatalogRevision(v => v + 1);
            // Fokusni qidiruvga qaytarmaymiz: chek oynasida QR maydoni (ERA cheki uchun) fokusda turadi
            reset();
            loadShift();
            if (settings?.pos.autoPrint)
              window.setTimeout(async () => {
                const err = printError(await printPage());
                if (err) toast(err, "bad");
              }, 150);
          }}
        />
      )}

      <HeldModal
        open={modal === "held"}
        onClose={() => setModal(null)}
        onRestore={async (h) => {
          if (items.length) {
            toast("Avval joriy chekni yakunlang yoki kechiktiring (F8)", "bad");
            return;
          }
          // Kechiktirilgan paytdan beri narx, qoldiq yoki birlik o'zgargan bo'lishi mumkin — tovarlar qayta yuklanadi
          const result = await refreshItems(h.payload.items).catch(() => null);
          if (!result) return toast("Chekni yuklab boʻlmadi. Qayta urinib koʻring.", "bad");
          const { restored, dropped } = result;
          setItems(restored);
          setCustomer(h.payload.customer);
          setDiscountPct(h.payload.discountPct || 0);
          setDiscount(h.payload.discount || 0);
          setHeldId(h.id);
          setModal(null);
          if (dropped.length) toast(`Olib tashlandi (oʻchirilgan yoki oʻzgargan): ${dropped.join(", ")}`, "bad");
          focusSearch();
        }}
      />

      <ReturnModal open={modal === "return"} onClose={() => setModal(null)} run={approval.run} onDone={() => {
        setCatalogRevision(v => v + 1);
        void loadShift();
        if (lastSale) {
          void api.get<Sale>("/api/sales/" + lastSale.id).then(
            fresh => setLastSale(prev => prev?.id === fresh.id ? fresh : prev),
            () => setLastSale(prev => prev?.id === lastSale.id ? null : prev),
          );
        }
      }} />
      {modal === "cashop" && <CashOpModal open onClose={() => setModal(null)} onDone={() => loadShift()} />}

      <CloseShiftModal
        open={modal === "close"}
        shift={shift}
        onClose={() => setModal(null)}
        onClosed={(s) => {
          setModal(null);
          setPrintShift(s);
        }}
      />

      {receipt && (
        <ReceiptModal
          sale={receipt}
          reprint={reprint}
          onClose={() => {
            setReceipt(null);
            focusSearch();
          }}
          onUpdate={(s) => {
            setReceipt(s);
            setLastSale(s);
          }}
        />
      )}

      {fiscalScan && (
        <FiscalScanPicker
          scan={fiscalScan}
          shiftId={shift.id}
          onClose={() => {
            setFiscalScan(null);
            focusSearch();
          }}
        />
      )}

      {printShift && (
        <Modal
          open
          onClose={() => {
            setPrintShift(null);
            setShift(null);
          }}
          title={`Smena #${printShift.number} yopildi`}
          footer={
            <>
              <Button variant="soft" onClick={async () => {
                const result = await printPage();
                const reason = printError(result);
                if (reason) toast(reason, "bad");
                else if (result.printer) toast("Printerga yuborildi · " + result.printer);
              }}>
                <Printer /> Z-hisobotni chop etish
              </Button>
              <Button
                onClick={() => {
                  setPrintShift(null);
                  setShift(null);
                }}
              >
                Yopish
              </Button>
            </>
          }
        >
          <ShiftSummary shift={printShift} />
        </Modal>
      )}

      {approval.modal}

      <PrintArea width={width}>{printShift ? <ShiftReceipt shift={printShift} settings={settings} /> : receipt ? <SaleReceipt sale={receipt} settings={settings} copy={reprint} /> : null}</PrintArea>
    </div>
  );
}

// ---------------------------------------------------------------- Qidiruv / skaner

function ScanBox({ inputRef, onAdd, onFiscal }: { inputRef: React.RefObject<HTMLInputElement | null>; onAdd: (p: Product, unitId?: number | null, code?: string | null) => void; onFiscal: (scan: string) => void }) {
  const [demand, showDemand] = useState(false);
  const scanPrefix = useSession().settings?.devices?.scannerPrefix;
  const toast = useToast();
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 180);
  const [results, setResults] = useState<Product[]>([]);
  const [hi, setHi] = useState(0);
  const [analogs, setAnalogs] = useState<{ of: Product; items: Product[] } | null>(null);

  useEffect(() => {
    const term = dq.trim();
    if (term.length < 2 || /^\d{8,}$/.test(term)) {
      setResults([]); // eslint-disable-line react-hooks/set-state-in-effect
      return;
    }
    let alive = true;
    api.get<Product[]>("/api/pos/search", { q: term }).then(
      (r) => {
        if (alive) {
          setResults(r);
          setHi(0);
        }
      },
      (e: Error) => { if (alive) toast(e.message, "bad"); },
    );
    return () => {
      alive = false;
    };
  }, [dq, toast]);

  const pick = async (p: Product, unitId?: number | null, code?: string | null) => {
    setQ("");
    setResults([]);
    if (p.stock.sellable <= 0) {
      const items = await api.get<Product[]>(`/api/pos/analogs/${p.id}`).catch(() => []);
      if (items.length) setAnalogs({ of: p, items });
      else toast("Bu tovar omborda qolmagan", "bad");
      return;
    }
    onAdd(p, unitId, code);
    inputRef.current?.focus();
  };

  const submit = async () => {
    let term = q.trim();
    if (!term) return;
    // Sozlamalar → Qurilmalar: skaner kod oldiga qo'shadigan prefiks olib tashlanadi
    const prefix = scanPrefix ?? "";
    if (prefix && term.startsWith(prefix)) term = term.slice(prefix.length).trim();
    if (isFiscalQr(term)) {
      // Bu tovar emas — ERA fiskal chekining QR-kodi
      setQ("");
      setResults([]);
      onFiscal(fixLayout(term));
      return;
    }
    const codeLike = /^\d{6,}$/.test(term) || term.length >= 40 || term.startsWith("01") && term.length > 16;
    if (!codeLike && results.length && term === dq.trim()) return pick(results[hi] ?? results[0]);
    try {
      const r = await api.get<{ product: Product; unitId: number | null; markingCode: string | null }>("/api/pos/scan", { code: term });
      pick(r.product, r.unitId, r.markingCode);
    } catch (e) {
      if (!codeLike && e instanceof ApiError && e.status === 404) {
        const matches = await api.get<Product[]>("/api/pos/search", { q: term }).catch(() => []);
        if (matches.length === 1) return pick(matches[0]);
        if (matches.length) { setResults(matches); setHi(0); return; }
      }
      toast(e instanceof ApiError ? e.message : "Topilmadi", "bad");
      setQ("");
    }
  };

  return (
    <div className="relative">
      <Barcode className="absolute top-1/2 left-4 size-5 -translate-y-1/2 text-muted" />
      <input
        ref={inputRef}
        autoFocus
        value={q}
        onChange={(e) => { setResults([]); setQ(e.target.value); }}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            submit();
          } else if (e.key === "ArrowDown") {
            e.preventDefault();
            setHi((h) => Math.min(results.length - 1, h + 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setHi((h) => Math.max(0, h - 1));
          } else if (e.key === "Escape") setQ("");
        }}
        placeholder="Nom, modda yoki kod (F2)"
        className={cn("input-control h-14 w-full rounded-xl pl-12 text-[16px] outline-none focus-visible:outline-2 focus-visible:outline-ink", q.trim().length > 1 ? "pr-24" : "pr-4")}
        aria-label="Tovar qidirish"
      />
      {q.trim().length > 1 && (
        <button type="button" className="absolute right-2 top-2 h-10 rounded-xl px-3 text-sm text-brass bg-sunken cursor-pointer" onClick={() => showDemand(true)}>
          Talab +
        </button>
      )}
      {demand && <DemandDialog query={q} initial={q.trim() === dq.trim() ? results[hi] : undefined}
        onClose={() => showDemand(false)}
        onDone={() => { showDemand(false); setQ(""); setResults([]); inputRef.current?.focus(); }} />}
      {q.trim() === dq.trim() && results.length > 0 && (
        <ul className="neu-lg absolute inset-x-0 top-full z-30 mt-2 max-h-[60vh] overflow-y-auto rounded-2xl p-1.5">
          {results.map((p, i) => (
            <li key={p.id}>
              <div className={cn("flex items-center gap-3 rounded-xl px-3 py-2", i === hi && "bg-sunken")} onMouseEnter={() => setHi(i)}>
                <button type="button" onClick={() => pick(p)} className="min-w-0 flex-1 cursor-pointer text-left">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-[14.5px] font-medium">{p.name}</span>
                    {p.prescription && <Badge tone="warn">Retsept</Badge>}
                  </span>
                  <span className="block truncate text-[12px] text-muted">
                    {[p.activeSubstance, p.category].filter(Boolean).join(" · ")} · {p.stock.sellable > 0 ? qtyWithPacks(p.stock.sellable, p.baseUnit, p.units) : <span className="text-sale">tugagan</span>}
                    {p.stock.nearestExpiry && ` · muddat ${formatDate(p.stock.nearestExpiry)}`}
                  </span>
                </button>
                <div className="flex shrink-0 gap-1">
                  {p.units
                    .filter((u) => u.price > 0)
                    .map((u) => (
                      <button key={u.id} type="button" onClick={() => pick(p, u.id)} className="neu-press text-price cursor-pointer rounded-full px-3 py-1.5 text-[12px]" title={`1 ${u.name} = ${u.factor} ${p.baseUnit}`}>
                        {u.name} · {formatNumber(u.price)}
                      </button>
                    ))}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {analogs && (
        <Modal open onClose={() => setAnalogs(null)} title={`«${analogs.of.name}» tugagan — analoglar`}>
          <p className="mb-3 text-[13px] text-muted">Xuddi shu taʼsir qiluvchi modda: {analogs.of.activeSubstance}</p>
          <ul className="flex flex-col gap-1">
            {analogs.items.map((p) => (
              <li key={p.id}>
                <button
                  type="button"
                  onClick={() => {
                    onAdd(p);
                    setAnalogs(null);
                  }}
                  className="flex w-full cursor-pointer items-center justify-between gap-3 rounded-2xl px-3 py-2.5 text-left hover:bg-sunken"
                >
                  <span className="min-w-0">
                    <span className="block truncate text-[14px] font-medium">{p.name}</span>
                    <span className="block text-[12px] text-muted">{qtyWithPacks(p.stock.sellable, p.baseUnit, p.units)}</span>
                  </span>
                  <span className="text-price text-[13px]">{formatPrice(p.units.find((u) => u.isDefault)?.price ?? p.units[0]?.price)}</span>
                </button>
              </li>
            ))}
          </ul>
        </Modal>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- Savat qatori

function CartRow({
  index,
  item,
  active,
  canEditPrice,
  markingRequired,
  onSelect,
  onChange,
  onRemove,
  onMarking,
}: {
  index: number;
  item: CartItem;
  active: boolean;
  canEditPrice: boolean;
  markingRequired: boolean;
  onSelect: () => void;
  onChange: (p: Partial<CartItem>) => void;
  onRemove: () => void;
  onMarking: () => void;
}) {
  const unit = unitOf(item);
  const need = item.qty * unit.factor;
  const short = need > item.product.stock.sellable;
  const biggest = Math.max(...item.product.units.map((u) => u.factor));
  const codesNeeded = item.product.marked ? Math.ceil(need / biggest) : 0;
  const [editPrice, setEditPrice] = useState(false);

  return (
    <li onClick={onSelect} className={cn("rounded-2xl px-3 py-2.5 transition-colors", active ? "neu-inset" : "hover:bg-sunken/60")}>
      <div className="flex items-start gap-3">
        <span className="text-price mt-0.5 w-5 shrink-0 text-[12px] text-muted">{index}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[14.5px] font-medium">{item.product.name}</span>
            {item.product.prescription && <Badge tone="warn">Retsept</Badge>}
            {item.product.marked && (
              <button type="button" onClick={onMarking} className="cursor-pointer">
                <Badge tone={item.codes.length === codesNeeded || !markingRequired ? "ok" : "bad"}>
                  <QrCode className="mr-1 size-3" /> {item.codes.length}/{codesNeeded}
                </Badge>
              </button>
            )}
          </div>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            {item.product.units.length > 1 ? (
              <select
                value={item.unitId}
                onChange={(e) => onChange({ unitId: Number(e.target.value), price: null })}
                className="neu-inset h-9 cursor-pointer rounded-full px-3 text-[13px]"
                aria-label="Birlik"
              >
                {item.product.units.map((u) => (
                  <option key={u.id} value={u.id}>
                    {u.name} {u.factor > 1 ? `(${u.factor} ${item.product.baseUnit})` : ""} — {formatNumber(u.price)}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-[13px] text-muted">{unit.name}</span>
            )}
            <div className="neu-inset flex h-9 items-center rounded-full">
              <button type="button" aria-label="Kamaytirish" onClick={() => onChange({ qty: Math.max(1, item.qty - 1) })} className="grid size-9 cursor-pointer place-items-center rounded-full">
                <Minus className="size-3.5" />
              </button>
              <input
                value={item.qty}
                inputMode="numeric"
                onFocus={(e) => e.target.select()}
                onChange={(e) => onChange({ qty: Math.min(MAX_QTY, Math.max(1, Number(e.target.value.replace(/\D/g, "").slice(0, 7)) || 1)) })}
                className="text-price w-12 bg-transparent text-center text-[14px] outline-none"
                aria-label="Miqdor"
              />
              <button type="button" aria-label="Koʻpaytirish" onClick={() => onChange({ qty: Math.min(MAX_QTY, item.qty + 1) })} className="grid size-9 cursor-pointer place-items-center rounded-full">
                <Plus className="size-3.5" />
              </button>
            </div>
            {editPrice ? (
              <MoneyInput aria-label="Narx" autoFocus value={priceOf(item)} onValue={(v) => onChange({ price: v === unit.price ? null : v })} onBlur={() => setEditPrice(false)} className="h-9 w-32 rounded-full text-[13px]" />
            ) : (
              <button type="button" disabled={!canEditPrice} onClick={() => setEditPrice(true)} className={cn("text-price text-[13px] text-muted", canEditPrice && "cursor-pointer underline decoration-dotted underline-offset-4", item.price !== null && "text-brass")}>
                × {formatNumber(priceOf(item))}
              </button>
            )}
          </div>
          {short && (
            <p className="mt-1 flex items-center gap-1 text-[12px] text-sale">
              <AlertTriangle className="size-3.5" /> Omborda {qtyWithPacks(item.product.stock.sellable, item.product.baseUnit, item.product.units)}
            </p>
          )}
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1">
          <span className="text-price text-[15px] font-medium">{formatNumber(lineTotal(item))}</span>
          {item.discount > 0 && <span className="text-price text-[12px] text-sale">−{formatNumber(item.discount)}</span>}
          <button type="button" onClick={onRemove} aria-label="Oʻchirish" className="grid size-8 cursor-pointer place-items-center rounded-full text-muted hover:bg-sunken hover:text-sale">
            <Trash2 className="size-4" />
          </button>
        </div>
      </div>
    </li>
  );
}

// ---------------------------------------------------------------- Modallar

function OpenShift({ onOpened }: { onOpened: (s: Shift) => void }) {
  const toast = useToast();
  const [cash, setCash] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const last = useData(() => api.get<Paged<Shift>>("/api/shifts", { size: 1 }).catch(() => ({ total: 0, items: [] as Shift[] })), []);
  const prev = last.data?.items[0];
  return (
    <div className="mx-auto mt-10 max-w-md">
      {prev && prev.status === "closed" && (
        <a href={`/shifts?id=${prev.id}`} className="neu-press mb-4 flex items-center justify-between gap-3 rounded-[22px] px-5 py-4 text-[14px]">
          <span>
            <span className="block font-medium">
              Oldingi smena #{prev.number} · {prev.cashier}
            </span>
            <span className="block text-[12px] text-muted">
              {formatDate(prev.closedAt)} {formatTime(prev.closedAt)} yopilgan · savdo {formatNumber(prev.salesNet)} · sanalgan {formatNumber(prev.countedCash)}
            </span>
          </span>
          <span className="shrink-0 text-[13px] text-brass">Hisobot →</span>
        </a>
      )}
      <div className="neu rounded-[28px] p-7">
        <span className="neu-inset grid size-14 place-items-center rounded-full text-muted">
          <Lock className="size-6" />
        </span>
        <h1 className="text-title mt-5 text-[24px]">Smena ochilmagan</h1>
        <p className="mt-1 text-[14px] text-muted">Sotuvni boshlash uchun smenani oching. Kassadagi boshlangʻich naqd pulni kiriting.</p>
        <form
          className="mt-6 flex flex-col gap-4"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            try {
              const opened = await api.post<Shift & { cashWarning?: string }>("/api/shifts/open", { openingCash: cash });
              if (opened.cashWarning) toast(opened.cashWarning, "info");
              onOpened(opened);
            } catch (err) {
              setError((err as Error).message);
              setBusy(false);
            }
          }}
        >
          <Field label="Kassadagi naqd pul (soʻm)" hint={prev?.countedCash ? `Oldingi smena yopilganda sanalgan: ${formatNumber(prev.countedCash)}` : undefined}>
            <div className="flex gap-2">
              <MoneyInput autoFocus value={cash} onValue={setCash} placeholder="0" />
              {prev?.countedCash ? (
                <Button type="button" variant="soft" onClick={() => setCash(prev.countedCash ?? 0)}>
                  Shuncha
                </Button>
              ) : null}
            </div>
          </Field>
          <ErrorNote message={error} />
          <Button type="submit" busy={busy} className="h-12">
            Smenani ochish
          </Button>
        </form>
      </div>
    </div>
  );
}

function DiscountModal({ open, onClose, pct, sum, max, onApply }: { open: boolean; onClose: () => void; pct: number; sum: number; max: number; onApply: (pct: number, sum: number) => void }) {
  const [mode, setMode] = useState<"pct" | "sum">(sum ? "sum" : "pct");
  const [rawPct, setRawPct] = useState(String(pct || ""));
  const p = Number(rawPct.replace(",", "."));

  const [s, setS] = useState(sum);
  useEffect(() => {
    if (open) {
      setRawPct(String(pct || "")); // eslint-disable-line react-hooks/set-state-in-effect
      setS(sum);
    }
  }, [open, pct, sum]);
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Chekka chegirma"
      footer={
        <>
          <Button variant="soft" onClick={() => onApply(0, 0)}>
            Olib tashlash
          </Button>
          <Button disabled={mode === "pct" ? p > 100 : s > max} onClick={() => (mode === "pct" ? onApply(p, 0) : onApply(0, s))}>Qoʻllash</Button>
        </>
      }
    >
      <Segmented
        label="Turi"
        value={mode}
        onChange={setMode}
        options={[
          { value: "pct", label: "Foiz" },
          { value: "sum", label: "Summa" },
        ]}
      />
      <div className="mt-4">
        {mode === "pct" ? (
          <>
            <div className="grid grid-cols-5 gap-2">
              {[3, 5, 10, 15, 20].map((v) => (
                <button key={v} type="button" onClick={() => setRawPct(String(v))} className={cn("neu-press h-12 cursor-pointer rounded-2xl text-[15px] font-medium", p === v && "bg-ink text-inverse")}>
                  {v}%
                </button>
              ))}
            </div>
            <Field label="Yoki oʻzingiz kiriting (%)" className="mt-3">
              <Input inputMode="decimal" value={rawPct} onChange={(e) => { if (/^\d{0,3}([,.]\d{0,2})?$/.test(e.target.value)) setRawPct(e.target.value); }} />
            </Field>
          </>
        ) : (
          <Field label="Chegirma summasi (soʻm)" hint={`Maksimal ${formatPrice(max)}`}>
            <MoneyInput autoFocus value={s} onValue={setS} />
          </Field>
        )}
        <ErrorNote message={(mode === "pct" ? p > 100 : s > max) ? "Chegirma chek summasidan oshdi" : null} />
        <p className="mt-3 text-[12px] text-muted">Kassir uchun chegirma limiti sozlamalarda. Undan oshsa — ega yoki menejer PIN kodi soʻraladi.</p>
      </div>
    </Modal>
  );
}

function MarkingModal({ open, item, onClose, onChange }: { open: boolean; item: CartItem | null; onClose: () => void; onChange: (codes: string[]) => void }) {
  const [code, setCode] = useState("");
  if (!item) return null;
  return (
    <Modal open={open} onClose={onClose} title={`Markirovka: ${item.product.name}`} footer={<Button onClick={onClose}>Tayyor</Button>}>
      <p className="mb-3 text-[13px] text-muted">Qadoqdagi DataMatrix kodni skanerlang. Har bir qadoq uchun alohida kod.</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const c = code.trim();
          if (c && !item.codes.includes(c)) onChange([...item.codes, c]);
          setCode("");
        }}
      >
        <Input aria-label="Kodni skanerlang" autoFocus value={code} onChange={(e) => setCode(e.target.value)} placeholder="Kodni skanerlang" />
      </form>
      <ul className="mt-3 flex flex-col gap-1">
        {item.codes.map((c) => (
          <li key={c} className="neu-inset flex items-center gap-2 rounded-xl px-3 py-2 text-[12px]">
            <span className="min-w-0 flex-1 truncate font-mono">{c}</span>
            <button type="button" onClick={() => onChange(item.codes.filter((x) => x !== c))} aria-label="Oʻchirish" className="cursor-pointer text-muted hover:text-sale">
              <X className="size-4" />
            </button>
          </li>
        ))}
      </ul>
    </Modal>
  );
}

type Payments = { cash: number; card: number; transfer: number; credit: number };

type Rx = { vet: string; number: string; date: string; owner: string; animal: string };

function PayModal({ open, total, customer, rx, onClose, onPay }: { open: boolean; total: number; customer: Customer | null; /** savatdagi retseptli preparatlar */ rx: string[]; onClose: () => void; onPay: (p: Payments, note: string, clientRef: string, prescription: Rx | null, rates?: AcquiringRates) => Promise<void> }) {
  const [rxData, setRxData] = useState<Rx>({ vet: "", number: "", date: "", owner: customer?.name ?? "", animal: "" });
  const rxOk = !rx.length || Boolean(rxData.vet.trim() || rxData.number.trim());
  const [mode, setMode] = useState<"cash" | "card" | "transfer" | "credit" | "mixed">("cash");
  const [p, setP] = useState<Payments>({ cash: total, card: 0, transfer: 0, credit: 0 });
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cashRef = useRef<HTMLInputElement>(null);
  const dev = useSession().settings?.devices;
  // Har to'lov oynasi uchun bir martalik kalit: javob kelmay qolib qayta bosilsa, server ikkinchi chek yaratmaydi
  const [clientRef] = useState(newRef);

  useEffect(() => {
    if (!open) return;
    /* eslint-disable react-hooks/set-state-in-effect */
    setMode("cash");
    setP({ cash: total, card: 0, transfer: 0, credit: 0 });
    setNote("");
    setError(null);
    setBusy(false);
    /* eslint-enable react-hooks/set-state-in-effect */
    window.setTimeout(() => cashRef.current?.select(), 60);
  }, [open, total]);

  const choose = (m: typeof mode) => {
    setMode(m);
    setError(null);
    setP({ cash: m === "cash" ? total : 0, card: m === "card" ? total : 0, transfer: m === "transfer" ? total : 0, credit: m === "credit" ? total : 0 });
  };

  const showRates = mode === "card" || mode === "transfer" || mode === "mixed";
  const rates = useData<AcquiringRates>(() => showRates
    ? api.get<AcquiringRates>("/api/pos/acquiring")
    : Promise.resolve({ cardFee: 0, transferFee: 0, feePayer: "pharmacy" as const }), [showRates]);
  const needsRates = Boolean(p.card || p.transfer);
  const rows = rates.data ? quoteAcquiring(p.card, p.transfer, rates.data) : [];
  const surcharge = customerFee(rows);
  const due = total + surcharge;
  const tooLarge = due > 1_000_000_000_000;
  const customerPays = rates.data?.feePayer === "customer" && rows.some((row) => row.rate > 0);
  const paid = p.cash + p.card + p.transfer + p.credit;
  const change = Math.max(0, paid - total);
  const left = Math.max(0, total - paid);
  const nonCash = p.card + p.transfer + p.credit;
  const valid = !tooLarge && paid >= total && nonCash <= total && (!p.credit || customer) && change <= p.cash && rxOk && (!needsRates || !!rates.data);

  const quick = useMemo(() => {
    const steps = [1000, 5000, 10000, 50000, 100000];
    const set = new Set<number>([total]);
    for (const s of steps) set.add(Math.ceil(total / s) * s);
    return [...set].filter((v) => v >= total).sort((a, b) => a - b).slice(0, 5);
  }, [total]);

  const submit = async () => {
    if (!valid || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onPay(p, note, clientRef, rx.length ? rxData : null, needsRates ? rates.data ?? undefined : undefined);
    } catch (e) {
      if (needsRates && e instanceof ApiError && e.status === 409) rates.reload();
      setError((e as Error).message);
      setBusy(false);
    }
  };

  const methods = [
    { value: "cash", label: "Naqd", icon: Wallet },
    { value: "card", label: "Karta", icon: CreditCard },
    { value: "transfer", label: "Click / Payme", icon: QrCode },
    { value: "credit", label: "Nasiya", icon: UserRound },
    { value: "mixed", label: "Aralash", icon: Plus },
  ] as const;

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Toʻlov"
      busy={busy}
      wide
      footer={
        <>
          <Button variant="soft" disabled={busy} onClick={onClose}>
            Bekor
          </Button>
          <Button className="h-12 min-w-44 text-[16px]" disabled={!valid} busy={busy} title={!rxOk ? "Retsept maʼlumotini kiriting" : undefined} onClick={submit}>
            Toʻlovni yakunlash
          </Button>
        </>
      }
    >
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="neu-inset rounded-2xl p-4" aria-live="polite">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className="text-[14px] text-muted">Toʻlanadi</span>
            <span className="text-price text-display wrap-anywhere text-[clamp(24px,4vw,36px)]">
              {tooLarge || (needsRates && !rates.data) ? "—" : formatPrice(due)}
            </span>
          </div>
          {!tooLarge && surcharge > 0 && <p className="mt-2 text-[14px] text-muted">Tovarlar {formatPrice(total)} + komissiya {formatPrice(surcharge)}</p>}
          {tooLarge && <ErrorNote message="Komissiya bilan summa juda katta. Stavkani tekshiring" />}
        </div>
        {rx.length > 0 && (
          <fieldset className="mt-4 rounded-2xl border border-warn/50 bg-warn/5 p-4">
            <legend className="px-1 text-[13px] font-medium">Retsept: {rx.join(", ")}</legend>
            <p className="mb-3 text-[12px] text-muted">Retseptli preparat — veterinar F.I.Sh. yoki retsept raqami majburiy. Retseptlar jurnaliga yoziladi.</p>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Veterinar (F.I.Sh.)">
                <Input value={rxData.vet} onChange={(e) => setRxData({ ...rxData, vet: e.target.value })} />
              </Field>
              <Field label="Retsept raqami">
                <Input value={rxData.number} onChange={(e) => setRxData({ ...rxData, number: e.target.value })} />
              </Field>
              <Field label="Retsept sanasi">
                <DateInput value={rxData.date} onChange={(v) => setRxData({ ...rxData, date: v })} />
              </Field>
              <Field label="Hayvon egasi">
                <Input value={rxData.owner} onChange={(e) => setRxData({ ...rxData, owner: e.target.value })} />
              </Field>
              <Field label="Hayvon (turi, soni)" className="sm:col-span-2">
                <Input value={rxData.animal} onChange={(e) => setRxData({ ...rxData, animal: e.target.value })} placeholder="masalan: sigir, 2 bosh" />
              </Field>
            </div>
          </fieldset>
        )}
        <div className="mt-4 grid grid-cols-3 gap-2 sm:grid-cols-5">
          {methods.map(({ value, label, icon: Icon }) => (
            <button key={value} type="button" onClick={() => choose(value)} className={cn("neu-press flex h-16 cursor-pointer flex-col items-center justify-center gap-1 rounded-2xl text-[12.5px] font-medium", mode === value && "bg-ink! text-inverse")}>
              <Icon className="size-5" />
              {label}
            </button>
          ))}
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          {(mode === "cash" || mode === "mixed") && (
            <Field label="Naqd berildi">
              <MoneyInput ref={cashRef} autoFocus value={p.cash} onValue={(v) => setP({ ...p, cash: v })} className="h-14 text-[20px]" />
            </Field>
          )}
          {(mode === "card" || mode === "mixed") && (
            <Field
              label={customerPays ? "Karta · komissiyasiz qism" : "Karta (Uzcard / Humo)"}
              hint={customerPays ? "Terminalga quyidagi yakuniy summani kiriting" : dev?.terminalEnabled ? `Terminal: ${[dev.terminalBank, dev.terminalModel, dev.terminalId && `TID ${dev.terminalId}`].filter(Boolean).join(" · ") || "bank terminali"} — shu summani terminalga kiriting` : undefined}
            >
              <MoneyInput value={p.card} onValue={(v) => setP({ ...p, card: v })} className="h-14 text-[20px]" />
            </Field>
          )}
          {(mode === "transfer" || mode === "mixed") && (
            <Field label={customerPays ? "Click / Payme · komissiyasiz qism" : "Click / Payme / oʻtkazma"}>
              <MoneyInput value={p.transfer} onValue={(v) => setP({ ...p, transfer: v })} className="h-14 text-[20px]" />
            </Field>
          )}
          {(mode === "credit" || mode === "mixed") && (
            <Field label="Nasiyaga" error={p.credit && !customer ? "Nasiya uchun mijozni tanlang" : null} hint={customer ? `${customer.name}, joriy qarz ${formatPrice(customer.debt)}` : undefined}>
              <MoneyInput value={p.credit} onValue={(v) => setP({ ...p, credit: v })} className="h-14 text-[20px]" />
            </Field>
          )}
        </div>
        {needsRates && (rates.data ? (
          !tooLarge && <AcquiringSummary rows={rows} />
        ) : rates.error ? (
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <ErrorNote message="Komissiya stavkasini olib bo‘lmadi" />
            <Button type="button" variant="soft" onClick={rates.reload}>Qayta tekshirish</Button>
          </div>
        ) : <p role="status" className="mt-3 text-sm text-muted">Komissiya tekshirilmoqda…</p>)}
        {mode === "mixed" && left > 0 && (
          <div className="ub-row my-3">
            <span className="ub-hint">Qolgan {formatPrice(left)}</span>
            {([["cash", "Naqd"], ["card", "Karta"], ["transfer", "Click / Payme"], ["credit", "Nasiya"]] as const).map(([key, label]) => (
              <button type="button" key={key} className="ub-chip" disabled={key === "credit" && !customer}
                onClick={() => setP({ ...p, [key]: p[key] + left })}>
                {label}
              </button>
            ))}
          </div>
        )}
        {mode === "cash" && (
          <div className="mt-3 flex flex-wrap gap-2">
            {quick.map((v) => (
              <button key={v} type="button" onClick={() => setP({ ...p, cash: v })} className="neu-press text-price h-10 cursor-pointer rounded-full px-4 text-[13px]">
                {formatNumber(v)}
              </button>
            ))}
          </div>
        )}
        <div className="mt-4 grid grid-cols-2 gap-3">
          <div className="neu-inset rounded-2xl p-4">
            <p className="text-[12px] text-muted">Qaytim</p>
            <p className={cn("text-price text-title mt-1 text-[26px]", change > 0 && "text-ok")}>{formatPrice(change)}</p>
          </div>
          <div className="neu-inset rounded-2xl p-4">
            <p className="text-[12px] text-muted">Yetishmaydi</p>
            <p className={cn("text-price text-title mt-1 text-[26px]", left > 0 && "text-sale")}>{formatPrice(left)}</p>
          </div>
        </div>
        <Field label="Izoh (ixtiyoriy)" className="mt-4">
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <div className="mt-3">
          <ErrorNote message={error} />
        </div>
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}

/** Chek urilgach: chop etiladi va (QR skanerlash shart bo'lmasa) bir necha soniyada o'zi yopiladi. */
const AUTO_CLOSE_SECONDS = 3;

function ReceiptModal({ sale, reprint, onClose, onUpdate }: { sale: Sale; reprint: boolean; onClose: () => void; onUpdate: (s: Sale) => void }) {
  const { settings } = useSession();
  const toast = useToast();
  const manual = settings?.fiscal.mode === "manual";
  const needFiscal = sale.fiscal.status === "pending" || sale.fiscal.status === "error";
  const auto = !reprint && (settings?.pos.autoClose ?? true) && !needFiscal && sale.paidCredit === 0;
  const [left, setLeft] = useState<number | null>(auto ? AUTO_CLOSE_SECONDS : null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  }, [onClose]);
  useEffect(() => {
    if (left === null) return;
    const t = window.setTimeout(() => (left <= 1 ? close.current() : setLeft((v) => (v === null ? null : v - 1))), 1000);
    return () => window.clearTimeout(t);
  }, [left]);
  const stop = () => setLeft(null);
  return (
    <Modal
      open
      onClose={onClose}
      title={`Chek № ${sale.number}`}
      footer={
        <>
          <Button
            variant="soft"
            onClick={async () => {
              stop();
              const err = printError(await printPage());
              if (err) toast(err, "bad");
            }}
          >
            <Printer /> Chop etish
          </Button>
          <Button
            variant="soft"
            onClick={async () => {
              stop();
              if (await savePdf(`chek-${sale.number}`)) toast("Chek PDF qilib saqlandi");
            }}
          >
            <FileDown /> PDF saqlash
          </Button>
          <Button autoFocus={!(manual && needFiscal)} onClick={onClose}>
            Yangi sotuv{left !== null ? ` (${left})` : ""}
          </Button>
        </>
      }
    >
      <div onPointerDown={stop} onKeyDown={stop}>
      {receiptStatus(sale) && <p className="mb-3 rounded-xl bg-sunken p-4 font-semibold">{receiptStatus(sale)} · Sof savdo {formatPrice(sale.total - sale.returnedTotal)}</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="neu-inset rounded-2xl p-4">
          <p className="text-[12px] text-muted">{receiptStatus(sale) ? "Dastlabki jami" : "Jami"}</p>
          <p className="text-price text-title mt-1 text-[24px]">{formatPrice(sale.total)}</p>
        </div>
        <div className="neu-inset rounded-2xl p-4">
          <p className="text-[12px] text-muted">Qaytim</p>
          <p className="text-price text-title mt-1 text-[24px] text-ok">{formatPrice(sale.change)}</p>
        </div>
      </div>
      <AcquiringSummary rows={sale.acquiring} receipt />
      <ul className="mt-4 flex flex-col gap-1 text-[14px]">
        {sale.lines.map((l) => (
          <li key={l.id} className="flex justify-between gap-3">
            <span className="min-w-0 truncate">
              {l.name} · {l.qty} {l.unitName}
            </span>
            <span className="text-price">{formatNumber(l.total)}</span>
          </li>
        ))}
      </ul>
      {sale.paidCredit > 0 && (
        <p className="mt-3 text-[13px] text-brass">
          Nasiyaga: {formatPrice(sale.paidCredit)} · {sale.customer}ning umumiy qarzi {formatPrice(sale.customerDebt)}
        </p>
      )}
      {manual && needFiscal && (
        <div className="mt-5">
          <EraGuide sale={sale} />
        </div>
      )}
      <div className="mt-3">
        <FiscalAttach<Sale> kind="sale" id={sale.id} fiscal={sale.fiscal} onDone={onUpdate} autoFocus={manual && needFiscal} />
      </div>
      {left !== null && <p className="mt-3 text-[12px] text-muted">Oyna {left} soniyada oʻzi yopiladi — toʻxtatish uchun oynani bosing.</p>}
      </div>
    </Modal>
  );
}

/** Tanlangan qator haqida: qoldiq, eng yaqin muddat, retsept — kassir mijozga darhol javob bera olsin. */
function SelectedInfo({ item }: { item: CartItem | null }) {
  const [now] = useState(() => Date.now());
  if (!item) return null;
  const p = item.product;
  const expiry = p.stock.nearestExpiry;
  const soon = expiry ? (new Date(`${expiry}T00:00:00`).getTime() - now) / 86_400_000 < 90 : false;
  return (
    <div className="hidden rounded-2xl border border-line px-4 py-3 text-[13px] lg:block">
      <p className="truncate font-medium">{p.name}</p>
      <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-[12.5px]">
        <dt className="text-muted">Omborda</dt>
        <dd className={cn("text-price", p.stock.sellable <= 0 && "text-sale")}>{qtyWithPacks(p.stock.sellable, p.baseUnit, p.units)}</dd>
        {expiry && (
          <>
            <dt className="text-muted">Eng yaqin muddat</dt>
            <dd className={cn(soon && "text-warn")}>{formatDate(expiry)}</dd>
          </>
        )}
        {p.activeSubstance && (
          <>
            <dt className="text-muted">Taʼsir qiluvchi modda</dt>
            <dd className="truncate">{p.activeSubstance}</dd>
          </>
        )}
        {p.storage && (
          <>
            <dt className="text-muted">Saqlash</dt>
            <dd className="truncate">{p.storage}</dd>
          </>
        )}
        {(p.withdrawalMeat != null || p.withdrawalMilk != null) && (
          <>
            <dt className="text-muted">Karantin</dt>
            <dd className="text-warn">{[p.withdrawalMeat != null && `goʻsht ${p.withdrawalMeat} kun`, p.withdrawalMilk != null && `sut ${p.withdrawalMilk} kun`].filter(Boolean).join(", ")}</dd>
          </>
        )}
        {p.nonReturnable && (
          <>
            <dt className="text-muted">Qaytarish</dt>
            <dd>faqat nuqson boʻlsa</dd>
          </>
        )}
      </dl>
      {p.prescription && (
        <p className="mt-2 flex items-center gap-1.5 text-[12px] text-warn">
          <AlertTriangle className="size-3.5" /> Retsept boʻyicha beriladi — veterinar retseptini tekshiring
        </p>
      )}
    </div>
  );
}

function HeldModal({ open, onClose, onRestore }: { open: boolean; onClose: () => void; onRestore: (h: Held) => void }) {
  const { me } = useSession();
  const toast = useToast();
  const [items, setItems] = useState<Held[]>([]);
  const [error, setError] = useState<string | null>(null);
  const manage = me?.role === "owner" || me?.role === "manager";
  useEffect(() => {
    if (!open) return;
    api.get<Held[]>("/api/pos/held").then(
      (l) => {
        setItems(l);
        setError(null);
      },
      (e) => setError((e as Error).message),
    );
  }, [open]);
  return (
    <Modal open={open} onClose={onClose} title="Kechiktirilgan cheklar">
      <ErrorNote message={error} />
      {items.length === 0 ? (
        <p className="py-6 text-center text-[14px] text-muted">Kechiktirilgan chek yoʻq</p>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {items.map((h) => {
            const sum = h.payload.items.reduce((a, i) => a + lineTotal(i), 0);
            return (
              <li key={h.id} className="neu-inset flex items-center gap-3 rounded-2xl px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-[14px] font-medium">{h.label || "Chek"}</p>
                  <p className="text-[12px] text-muted">
                    {formatTime(h.createdAt)} · {h.payload.items.length} xil · {formatPrice(sum)}
                    {h.user && ` · ${h.userId === me?.id ? "siz" : h.user}`}
                  </p>
                </div>
                <Button variant="soft" onClick={() => onRestore(h)}>
                  Ochish
                </Button>
                {(manage || h.userId === null || h.userId === me?.id) && (
                  <button
                    type="button"
                    aria-label="Oʻchirish"
                    title="Kechiktirilgan chekni oʻchirish"
                    onClick={async () => {
                      try {
                        await api.del(`/api/pos/held/${h.id}`);
                        setItems((l) => l.filter((x) => x.id !== h.id));
                      } catch (e) {
                        toast((e as Error).message, "bad");
                      }
                    }}
                    className="grid size-9 cursor-pointer place-items-center rounded-full text-muted hover:text-sale"
                  >
                    <Trash2 className="size-4" />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Modal>
  );
}

function CashOpModal({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [requestId] = useState(paymentRequestId);
  const [evidence, setEvidence] = useState("");
  const [kind, setKind] = useState<"customer_payment" | "expense" | "deposit">("customer_payment");
  const [amount, setAmount] = useState(0);
  const [method, setMethod] = useState("cash");
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [picker, setPicker] = useState(false);
  const [cats, setCats] = useState<{ id: number; name: string; isActive: boolean }[]>([]);
  const [categoryId, setCategoryId] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    /* eslint-disable react-hooks/set-state-in-effect */
    setAmount(0);
    setNote("");
    setError(null);
    setCustomer(null);
    /* eslint-enable react-hooks/set-state-in-effect */
    api.get<{ id: number; name: string; isActive: boolean }[]>("/api/cash/categories").then((c) => setCats(c.filter((x) => x.isActive)), () => {});
  }, [open]);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      // Kassadan xarajat va kassaga pul qo'shish — faqat naqd (kassir boshqa hisob bilan ishlamaydi)
      await api.post("/api/cash/operations", { kind, amount, method: kind === "customer_payment" ? method : "cash", customerId: kind === "customer_payment" ? customer?.id : undefined, categoryId: kind === "expense" ? categoryId : undefined, note, evidence, requestId });
      toast("Saqlandi");
      onDone();
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Kassa operatsiyasi"
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} disabled={!amount || (kind === "customer_payment" && !customer) || (kind === "expense" && !categoryId)} onClick={submit}>
            Saqlash
          </Button>
        </>
      }
    >
      <Segmented
        label="Turi"
        value={kind}
        onChange={setKind}
        options={[
          { value: "customer_payment", label: "Qarz toʻlovi" },
          { value: "expense", label: "Xarajat" },
          { value: "deposit", label: "Kassaga qoʻshish" },
        ]}
      />
      <div className="mt-4 flex flex-col gap-3">
        {kind === "customer_payment" && (
          <button type="button" onClick={() => setPicker(true)} className="neu-press flex h-12 cursor-pointer items-center gap-3 rounded-2xl px-4 text-left text-[14px]">
            <UserRound className="size-4 text-muted" />
            {customer ? (
              <span>
                {customer.name} · qarz <span className="text-warn">{formatPrice(customer.debt)}</span>
              </span>
            ) : (
              <span className="text-muted">Mijozni tanlang</span>
            )}
          </button>
        )}
        {kind === "expense" && (
          <Field label="Xarajat turi">
            <select value={categoryId ?? ""} onChange={(e) => setCategoryId(Number(e.target.value) || null)} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
              <option value="">Tanlang</option>
              {cats.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </Field>
        )}
        <Field label="Summa">
          <MoneyInput autoFocus value={amount} onValue={setAmount} />
        </Field>
        {kind === "customer_payment" && (
          <Field label="Usul">
            <Segmented
              label="Usul"
              value={method}
              onChange={setMethod}
              options={[
                { value: "cash", label: methodLabel.cash },
                { value: "card", label: methodLabel.card },
                { value: "transfer", label: methodLabel.transfer },
              ]}
            />
          </Field>
        )}
        <Field label="Asos hujjati" hint="Masalan, chek yoki dalolatnoma raqami">
          <Input value={evidence} maxLength={120} onChange={e => setEvidence(e.target.value)} />
        </Field>
        <Field label="Sabab yoki izoh">
          <Textarea rows={2} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
      </div>
      <CustomerPicker
        open={picker}
        onClose={() => setPicker(false)}
        onPick={(c) => {
          setCustomer(c);
          setAmount(c.debt);
          setPicker(false);
        }}
      />
    </Modal>
  );
}

function CloseShiftModal({ open, shift, onClose, onClosed }: { open: boolean; shift: Shift; onClose: () => void; onClosed: (s: Shift) => void }) {
  const { settings } = useSession();
  const toast = useToast();
  const [current, setCurrent] = useState<Shift | null>(null);
  const [counted, setCounted] = useState(0);
  const [zeroCash, setZeroCash] = useState(false); // kassada naqd pul umuman yo'q — 0 ataylab kiritildi
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fiscalAck, setFiscalAck] = useState(false);

  useEffect(() => {
    if (!open) return;
    /* eslint-disable react-hooks/set-state-in-effect */
    setError(null);
    setFiscalAck(false);
    setNote("");
    setCounted(0);
    setZeroCash(false);
    /* eslint-enable react-hooks/set-state-in-effect */
    api.get<Shift>("/api/shifts/current").then(setCurrent, () => setCurrent(shift));
  }, [open, shift]);

  const s = current ?? shift;
  const expected = s.report?.expectedCash ?? 0;
  const diff = counted - expected;
  // Sanalgan summa kiritilmasa smena yopilmaydi: aks holda 0 «sanaldi» deb yozilib, butun naqd kamomad bo'lib chiqadi
  const countedReady = counted > 0 || zeroCash || expected === 0;
  const fp = s.report?.fiscalPending;
  // Fiskal chek ixtiyoriy bo'lsa (ERA ulanmagan) — ogohlantirish ham, cheklov ham yo'q
  const fiscalOpen = !!fp && fp.required !== false && (fp.count > 0 || fp.returnsCount > 0);

  const close = async () => {
    setBusy(true);
    setError(null);
    try {
      onClosed(await api.post<Shift>("/api/shifts/close", { countedCash: counted, note, fiscalAck }));
      setConfirm(false);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <Modal
        open={open && !confirm}
        onClose={onClose}
        title={`Smena #${s.number}ni yopish`}
        wide
        footer={
          <>
            <Button variant="soft" onClick={async () => {
                const result = await printPage();
                const reason = printError(result);
                if (reason) toast(reason, "bad");
                else if (result.printer) toast("Printerga yuborildi · " + result.printer);
              }}>
              <Printer /> X-hisobot
            </Button>
            <Button
              onClick={() => setConfirm(true)}
              disabled={(fiscalOpen && !fiscalAck) || !countedReady}
              title={!countedReady ? "Avval kassadagi naqd pulni sanab kiriting" : fiscalOpen && !fiscalAck ? "Avval ERA’da urilmagan cheklar haqidagi belgini qoʻying" : undefined}
            >
              Smenani yopish
            </Button>
          </>
        }
      >
        <ShiftSummary shift={s} />
        <PrintArea width={settings?.pos.receiptWidth ?? 80}><ShiftReceipt shift={s} settings={settings} /></PrintArea>
        {fiscalOpen && fp && (
          <div className="neu-inset mt-4 rounded-2xl px-4 py-3 text-[14px]">
            <p className="flex flex-wrap items-center gap-2 text-warn">
              <AlertTriangle className="size-4" />
              ERA’da urilmagan: {fp.count} chek ({formatPrice(fp.total)})
              {fp.returnsCount > 0 && `, ${fp.returnsCount} qaytarish`}. Smenani yopishdan oldin ularni ERA’da urib, QR-kodini biriktiring.{" "}
              <a href="/sales?fiscal=pending" target="_blank" rel="noreferrer" className="underline">
                Roʻyxat
              </a>
            </p>
            <label className="mt-2 flex min-h-10 cursor-pointer items-center gap-3 text-[13px]">
              <input type="checkbox" className="size-5 accent-[var(--warn)]" checked={fiscalAck} onChange={(e) => setFiscalAck(e.target.checked)} />
              Bilaman: fiskal cheksiz savdo uchun jarima boʻlishi mumkin — shu holatda yopaman (egaga xabar boradi)
            </label>
          </div>
        )}
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div>
            <Field label="Kassadagi naqd pulni sanab kiriting">
              <MoneyInput autoFocus value={counted} onValue={(v) => (setCounted(v), v && setZeroCash(false))} className="h-14 text-[20px]" placeholder={formatNumber(expected)} />
            </Field>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[12.5px]">
              <Button variant="ghost" className="h-9 px-3" onClick={() => (setCounted(expected), setZeroCash(false))} disabled={!expected}>
                Hisobdagidek: {formatNumber(expected)}
              </Button>
              {expected > 0 && (
                <label className="flex cursor-pointer items-center gap-2 text-muted">
                  <input type="checkbox" className="size-4" checked={zeroCash} onChange={(e) => (setZeroCash(e.target.checked), e.target.checked && setCounted(0))} />
                  Kassada naqd pul yoʻq (0)
                </label>
              )}
            </div>
            {!countedReady && <p className="mt-1 text-[12px] text-warn">Sanalgan summani kiriting — aks holda butun naqd kamomad boʻlib chiqadi.</p>}
          </div>
          <div className={cn("neu-inset rounded-2xl p-4", diff < 0 && countedReady ? "text-sale" : diff > 0 ? "text-ok" : "")}>
            <p className="text-[12px] text-muted">Farq</p>
            <p className="text-price text-title mt-1 text-[24px]">{countedReady ? `${diff > 0 ? "+" : ""}${formatPrice(diff)}` : "—"}</p>
          </div>
        </div>
        <Field label="Izoh" className="mt-3">
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <div className="mt-3">
          <ErrorNote message={error} />
        </div>
      </Modal>
      <Confirm
        open={open && confirm}
        title="Smenani yopasizmi?"
        text={
          diff !== 0
            ? `Kassada ${diff < 0 ? "kamomad" : "ortiqcha"}: ${formatPrice(Math.abs(diff))}. Egasiga Telegram orqali xabar boradi.`
            : "Kassadagi pul hisob bilan mos. Yopilgandan keyin bu smenada sotuv qilib boʻlmaydi."
        }
        onCancel={() => setConfirm(false)}
        onConfirm={close}
        busy={busy}
        confirmLabel="Ha, yopish"
      />
    </>
  );
}

function newRef() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

function QuickProducts({ add, withCart, refreshKey }: { withCart: boolean; refreshKey?: number; add: (product: Product, unitId: number) => void }) {
  const prefs = useSession().settings?.pos;
  const [expanded, setExpanded] = useState(false);
  const [view, setView] = useState<number | null>(null);
  const [sortBy, setSortBy] = useState<string | null>(null);
  const [group, setGroup] = useState("");
  const columns = view ?? prefs?.productColumns ?? 0;
  const sort = sortBy ?? prefs?.productSort ?? "name";
  const size = prefs?.productPageSize ?? 24;
  // Sotuv yoki qaytarishdan so‘ng sahifalar soni o‘zgarishi mumkin.
  const [position, setPosition] = useState({ page: 1, refreshKey, size });
  const page = position.refreshKey === refreshKey && position.size === size ? position.page : 1;
  const setPage = (next: number) => setPosition({ page: next, refreshKey, size });
  const images = prefs?.productImages === false ? "none" : "thumb";
  const categories = useData(() => api.get<Category[]>("/api/categories"), []);
  const { data, error, loading } = useData(
    () => api.get<Paged<Product>>("/api/products", { filter: "quick", sort, categoryId: group || undefined, page, size, images }),
    [sort, group, page, size, images, refreshKey],
  );
  return (
    <div className="quick-catalog pt-2">
      {withCart && <button type="button" aria-expanded={expanded} className="mt-2 w-full cursor-pointer border-t border-line py-3 text-left font-semibold text-brass"
        onClick={() => setExpanded(!expanded)}>{expanded ? "Tovarlarni yashirish" : "+ Yana tovar qo‘shish"}</button>}
      <div hidden={withCart && !expanded}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 className="text-title text-[20px]">Tez tanlash</h2>
        <div className="flex max-w-full flex-wrap gap-2">
          {!!categories.data?.length && <Select className="h-10 min-w-0 max-w-44 flex-1 text-sm" aria-label="Tovar guruhi" value={group}
            onChange={(e) => { setGroup(e.target.value); setPage(1); }}>
            <option value="">Barcha guruhlar</option>
            {categories.data.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
          </Select>}
          <Select aria-label="Tovarlarni saralash" value={sort} className="h-10 w-auto max-w-full text-sm"
            onChange={(e) => { setSortBy(e.target.value); setPage(1); }}>
            {productSorts.map(([v,label]) => <option key={v} value={v}>{label}</option>)}
          </Select>
          <Select aria-label="Tovarlar ko‘rinishi" value={columns} className="h-10 w-auto max-w-full text-sm" onChange={(e) => setView(Number(e.target.value))}>
            {productViews.map((v,i) => <option key={v} value={i}>{v}</option>)}
          </Select>
        </div>
      </div>
      <ErrorNote message={error || categories.error} />
      {loading && <p className="py-4 text-sm text-muted" role="status">Tovarlar yuklanmoqda…</p>}
      {data?.total === 0 && <p className="py-4 text-sm text-muted">Sotuvga tayyor, narxi va qoldig‘i bor tovar topilmadi.</p>}
      <div className="quick-grid grid gap-3 md:gap-4" data-columns={columns}
        style={columns ? { gridTemplateColumns: "repeat(min(" + columns + ", var(--fit)),minmax(0,1fr))" } : undefined}>
        {data?.items.map(product => {
          const unit = product.units.find(u => u.isDefault && u.price && u.factor <= product.stock.sellable)
            ?? product.units.find(u => u.price && u.factor <= product.stock.sellable);
          if (!unit) return null;
          return <button key={product.id} type="button" onClick={() => add(product, unit.id)}
            className={cn("quick-item group flex min-w-0 cursor-pointer gap-3 rounded-2xl p-3.5 text-left transition-colors",
              columns === 1 ? "items-center" : "flex-col items-start sm:p-4")}>
            {columns !== 1 && <span className="flex w-full items-center justify-between">
              {images === "thumb" && <ProductThumb src={product.thumb} name={product.name} />}
              <Plus className="ml-auto size-7 rounded-lg bg-brass/10 p-1 text-brass" />
            </span>}
            {columns === 1 && images === "thumb" && <ProductThumb src={product.thumb} name={product.name} />}
            <span className={cn("text-[16px] leading-snug font-semibold wrap-anywhere", columns === 1 && "min-w-0 flex-1")}>
              {product.name}
              {columns === 1 && <span className="mt-1 block text-[13px] font-normal text-muted">1 {unit.name} · {Math.floor(product.stock.sellable / unit.factor)} ta bor</span>}
            </span>
            <span className={cn("text-price text-[18px] leading-tight font-semibold text-brass wrap-anywhere", columns === 1 ? "max-w-[42%] text-right" : "mt-auto")}>{formatPrice(unit.price)}</span>
            {columns !== 1 && <span className="text-[13px] leading-snug text-muted">1 {unit.name} · {Math.floor(product.stock.sellable / unit.factor)} ta bor</span>}
          </button>;
        })}
      </div>
      {data && data.total > size && <Pager page={page} size={size} total={data.total} onPage={setPage} />}
      <div className="mt-6 flex items-center justify-center gap-2 text-sm text-muted">
        <ScanLine className="size-5 shrink-0" /> Boshqa tovarni skanerlang yoki nomini yozing
      </div>
      </div>
    </div>
  );
}
