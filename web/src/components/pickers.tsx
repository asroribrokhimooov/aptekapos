"use client";

import { useEffect, useRef, useState } from "react";
import { Plus, Search, ShieldCheck, UserRound } from "lucide-react";
import { api, ApiError, type Customer, type Paged, type Product } from "@/lib/api";
import { useDebounced } from "@/lib/use-data";
import { cn, formatPrice } from "@/lib/utils";
import { Button, ErrorNote, Field, Input, Modal } from "@/components/ui";

/** Ega/menejer PIN kodini so'rash. */
export function PinModal({ open, reason, onClose, onPin }: { open: boolean; reason: string; onClose: () => void; onPin: (pin: string) => void }) {
  const [pin, setPin] = useState("");
  useEffect(() => {
    if (open) setPin(""); // eslint-disable-line react-hooks/set-state-in-effect
  }, [open]);
  return (
    <Modal
      open={open}
      onClose={onClose}
      title="Ruxsat kerak"
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button disabled={pin.length < 4} onClick={() => onPin(pin)}>
            <ShieldCheck /> Tasdiqlash
          </Button>
        </>
      }
    >
      <p className="mb-4 text-[14px] text-muted">{reason}</p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (pin.length >= 4) onPin(pin);
        }}
      >
        <Input aria-label="Ega yoki menejer PIN kodi" autoFocus type="password" inputMode="numeric" placeholder="Ega yoki menejer PIN kodi" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 8))} className="text-price text-center text-[22px] tracking-[0.4em]" />
      </form>
    </Modal>
  );
}

/** 403 + PIN talab qilinsa — PIN so'rab, so'rovni qayta yuboradi. */
export function useApproval() {
  const [state, setState] = useState<{ reason: string; resolve: (pin: string | null) => void } | null>(null);
  const run = async <T,>(fn: (pin?: string) => Promise<T>): Promise<T> => {
    try {
      return await fn();
    } catch (e) {
      if (e instanceof ApiError && e.status === 403 && /PIN|ruxsat/i.test(e.message)) {
        const pin = await new Promise<string | null>((resolve) => setState({ reason: e.message, resolve }));
        setState(null);
        if (!pin) throw new Error("Bekor qilindi");
        return fn(pin);
      }
      throw e;
    }
  };
  const modal = <PinModal open={Boolean(state)} reason={state?.reason ?? ""} onClose={() => state?.resolve(null)} onPin={(p) => state?.resolve(p)} />;
  return { run, modal };
}

/** Mijoz tanlash (qidiruv + tezkor qo'shish). */
export function CustomerPicker({ open, onClose, onPick }: { open: boolean; onClose: () => void; onPick: (c: Customer) => void }) {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 250);
  const [items, setItems] = useState<Customer[]>([]);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", phone: "", address: "" });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    api.get<Paged<Customer> & { debtTotal: number }>("/api/customers", { q: dq, size: 30 }).then(
      (r) => alive && setItems(r.items),
      () => {},
    );
    return () => {
      alive = false;
    };
  }, [dq, open]);

  const create = async () => {
    setError(null);
    try {
      const c = await api.post<Customer>("/api/customers", form);
      onPick(c);
      setCreating(false);
      setForm({ name: "", phone: "", address: "" });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <Modal open={open} onClose={onClose} title={creating ? "Yangi mijoz" : "Mijozni tanlash"}>
      {creating ? (
        <div className="flex flex-col gap-3">
          <Field label="Ism / ferma nomi">
            <Input autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Telefon">
            <Input inputMode="tel" placeholder="+998" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} />
          </Field>
          <Field label="Manzil">
            <Input value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />
          </Field>
          <ErrorNote message={error} />
          <div className="flex justify-end gap-2">
            <Button variant="soft" onClick={() => setCreating(false)}>
              Orqaga
            </Button>
            <Button disabled={!form.name.trim()} onClick={create}>
              Saqlash va tanlash
            </Button>
          </div>
        </div>
      ) : (
        <>
          <div className="relative">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input aria-label="Ism, telefon yoki manzil" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ism, telefon yoki manzil" className="pl-11" />
          </div>
          <ul className="mt-3 flex flex-col gap-1">
            {items.map((c) => (
              <li key={c.id}>
                <button type="button" onClick={() => onPick(c)} className="flex w-full cursor-pointer items-center gap-3 rounded-2xl px-3 py-2.5 text-left hover:bg-sunken">
                  <span className="neu-inset grid size-9 shrink-0 place-items-center rounded-full text-muted">
                    <UserRound className="size-4" />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-[14px] font-medium">{c.name}</span>
                    <span className="block truncate text-[12px] text-muted">{[c.phone, c.address].filter(Boolean).join(" · ") || "—"}</span>
                  </span>
                  {c.debt > 0 && <span className={cn("text-price text-[13px]", c.overdue ? "text-sale" : "text-warn")}>{formatPrice(c.debt)}</span>}
                </button>
              </li>
            ))}
          </ul>
          <Button variant="soft" className="mt-3 w-full" onClick={() => setCreating(true)}>
            <Plus /> Yangi mijoz
          </Button>
        </>
      )}
    </Modal>
  );
}

/** Tovar qidiruvi (kirim, hisobdan chiqarish va boshqalar uchun). */
export function ProductSearch({ onPick, placeholder = "Tovar nomi, kod yoki shtrix-kod", autoFocus }: { onPick: (p: Product) => void; placeholder?: string; autoFocus?: boolean }) {
  const [q, setQ] = useState("");
  const dq = useDebounced(q, 200);
  const [items, setItems] = useState<Product[]>([]);
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (dq.trim().length < 1) {
      setItems([]); // eslint-disable-line react-hooks/set-state-in-effect
      return;
    }
    let alive = true;
    api.get<Paged<Product>>("/api/products", { q: dq.trim(), size: 15 }).then(
      (r) => {
        if (!alive) return;
        setItems(r.items);
        setHi(0);
        setOpen(true);
      },
      () => {},
    );
    return () => {
      alive = false;
    };
  }, [dq]);

  useEffect(() => {
    const close = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const pick = (p: Product) => {
    onPick(p);
    setQ("");
    setItems([]);
    setOpen(false);
  };

  return (
    <div ref={box} className="relative">
      <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
      <Input
        aria-label="Tovar qidirish"
        autoFocus={autoFocus}
        value={q}
        onChange={(e) => setQ(e.target.value)}
        onFocus={() => items.length && setOpen(true)}
        onKeyDown={async (e) => {
          if (e.key === "ArrowDown") setHi((h) => Math.min(items.length - 1, h + 1));
          else if (e.key === "ArrowUp") setHi((h) => Math.max(0, h - 1));
          else if (e.key === "Enter") {
            e.preventDefault();
            const term = q.trim();
            if (!term) return;
            const exact = items.find((p) => p.barcodes.some((b) => b.code === term) || p.code === term);
            if (exact) return pick(exact);
            try {
              const r = await api.get<{ product: Product }>("/api/pos/scan", { code: term });
              pick(r.product);
            } catch {
              if (items[hi]) pick(items[hi]);
            }
          }
        }}
        placeholder={placeholder}
        className="pl-11"
      />
      {open && items.length > 0 && (
        <ul className="neu-lg absolute inset-x-0 top-full z-30 mt-2 max-h-80 overflow-y-auto rounded-2xl p-1.5">
          {items.map((p, i) => (
            <li key={p.id}>
              <button type="button" onMouseEnter={() => setHi(i)} onClick={() => pick(p)} className={cn("flex w-full cursor-pointer items-center justify-between gap-3 rounded-xl px-3 py-2 text-left", i === hi && "bg-sunken")}>
                <span className="min-w-0">
                  <span className="block truncate text-[14px]">{p.name}</span>
                  <span className="block truncate text-[12px] text-muted">{[p.code, p.activeSubstance, p.category].filter(Boolean).join(" · ")}</span>
                </span>
                <span className="text-price shrink-0 text-[12px] text-muted">
                  {p.stock.sellable} {p.baseUnit}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
