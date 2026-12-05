"use client";

import { useState } from "react";
import { LayoutGrid, Pill, Rows3 } from "lucide-react";
import type { Product } from "@/lib/api";
import { cn, formatDate, formatNumber, qtyWithPacks } from "@/lib/utils";
import { Badge } from "@/components/ui";
import { ProductThumb } from "@/components/product-image";

export type ProductView = { mode: "list" | "grid"; size: number };

const VIEW_KEY = "aptekapos-products-view";
export const SIZE_MIN = 1;
export const SIZE_MAX = 5;
const DEFAULT_VIEW: ProductView = { mode: "list", size: 2 };

function readView(): ProductView {
  if (typeof window === "undefined") return DEFAULT_VIEW;
  try {
    const raw = JSON.parse(localStorage.getItem(VIEW_KEY) || "{}");
    const size = Number(raw.size);
    return {
      mode: raw.mode === "grid" ? "grid" : "list",
      size: Number.isInteger(size) && size >= SIZE_MIN && size <= SIZE_MAX ? size : DEFAULT_VIEW.size,
    };
  } catch {
    return DEFAULT_VIEW;
  }
}

/** Tovarlar ko'rinishi (ro'yxat / kartalar va o'lchami) — shu kompyuterda eslab qolinadi. */
export function useProductView() {
  const [view, setView] = useState<ProductView>(readView);
  const update = (patch: Partial<ProductView>) =>
    setView((prev) => {
      const next = { ...prev, ...patch };
      try {
        localStorage.setItem(VIEW_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });
  return [view, update] as const;
}

// O'lcham darajalari: 1 — ixcham, 2 — odatiy, 5 — eng katta
const LIST_THUMB = ["size-10", "size-12", "size-16", "size-20", "size-24"];
const LIST_PAD = ["py-2", "py-2.5", "py-3", "py-3.5", "py-4"];
const LIST_TITLE = ["text-[14px]", "text-[14.5px]", "text-[15.5px]", "text-[16.5px]", "text-[17.5px]"];
const LIST_COLS = ["40px", "48px", "64px", "80px", "96px"];
const GRID_MIN = [150, 185, 225, 275, 340];

/** Ko'rinish sozlamasi: ro'yxat yoki kartalar, va o'lcham surgichi. */
export function ProductViewControl({ view, onChange }: { view: ProductView; onChange: (v: Partial<ProductView>) => void }) {
  return (
    <div className="flex shrink-0 items-center gap-3">
      <div role="radiogroup" aria-label="Koʻrinish" className="neu-inset flex gap-1 rounded-full p-1">
        {(
          [
            { mode: "list", icon: Rows3, label: "Roʻyxat" },
            { mode: "grid", icon: LayoutGrid, label: "Kartalar" },
          ] as const
        ).map(({ mode, icon: Icon, label }) => (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={view.mode === mode}
            title={label}
            onClick={() => onChange({ mode })}
            className={cn("flex h-9 cursor-pointer items-center gap-1.5 rounded-full px-3 text-[13px] font-medium text-muted transition-colors hover:text-ink", view.mode === mode && "bg-raised text-ink shadow-soft-sm")}
          >
            <Icon className="size-4" aria-hidden />
            <span className="hidden sm:inline">{label}</span>
          </button>
        ))}
      </div>
      <label className="flex items-center gap-2 text-[12px] text-muted" title="Kartalar / qatorlar oʻlchami">
        <span className="hidden md:inline">Oʻlcham</span>
        <input
          type="range"
          min={SIZE_MIN}
          max={SIZE_MAX}
          step={1}
          value={view.size}
          onChange={(e) => onChange({ size: Number(e.target.value) })}
          aria-label="Oʻlcham"
          className="w-24 cursor-pointer accent-[var(--color-brass)]"
        />
      </label>
    </div>
  );
}

function priceInfo(p: Product, showMargin: boolean) {
  const def = p.units.find((u) => u.isDefault) ?? p.units[0];
  const margin = showMargin && p.lastCost && def?.price ? Math.round(((def.price - p.lastCost * def.factor) / (p.lastCost * def.factor)) * 100) : null;
  return { def, margin };
}

/** Uzun qatorlar (hozirgi ko'rinish), o'lchamni surgich boshqaradi. */
export function ProductList({ items, size, showMargin, onOpen }: { items: Product[]; size: number; showMargin: boolean; onOpen: (p: Product) => void }) {
  const i = size - 1;
  const cols = `${LIST_COLS[i]}_minmax(0,1fr)_minmax(160px,auto)_150px`;
  return (
    <>
      <div className="hidden gap-4 px-4 pb-2 text-[12px] font-medium tracking-[0.04em] text-muted uppercase md:grid" style={{ gridTemplateColumns: cols.replaceAll("_", " ") }}>
        <span />
        <span>Tovar</span>
        <span className="text-right">Qoldiq</span>
        <span className="text-right">Sotish narxi</span>
      </div>
      <ul className="flex flex-col gap-1.5">
        {items.map((p) => {
          const { def, margin } = priceInfo(p, showMargin);
          const out = p.stock.sellable === 0;
          return (
            <li key={p.id}>
              <button
                type="button"
                onClick={() => onOpen(p)}
                style={{ ["--cols" as string]: cols.replaceAll("_", " "), ["--thumb" as string]: LIST_COLS[i] }}
                className={cn(
                  "neu-inset grid w-full cursor-pointer grid-cols-[var(--thumb)_1fr_auto] items-center gap-x-4 gap-y-1 rounded-2xl px-4 text-left transition-colors hover:bg-raised md:grid-cols-[var(--cols)]",
                  LIST_PAD[i],
                )}
              >
                <ProductThumb src={p.thumb} name={p.name} className={cn(LIST_THUMB[i], i >= 3 && "rounded-2xl", !p.isActive && "opacity-50")} />
                <span className="min-w-0">
                  <span className={cn("flex flex-wrap items-center gap-1.5 font-medium", LIST_TITLE[i])}>
                    <span className="truncate">{p.name}</span>
                    {p.prescription && <Badge tone="warn">Retsept</Badge>}
                    {p.marked && <Badge>Markirovka</Badge>}
                    {!p.isActive && <Badge>arxiv</Badge>}
                  </span>
                  <span className={cn("block truncate text-muted", i >= 2 ? "text-[13px]" : "text-[12px]")}>{[p.category, p.activeSubstance, p.manufacturer, p.code].filter(Boolean).join(" · ") || "—"}</span>
                </span>
                <span className={cn("col-start-2 row-start-2 md:col-start-auto md:row-start-auto md:text-right", i >= 2 ? "text-[14px]" : "text-[13px]")}>
                  <span className={cn("font-medium", out ? "text-sale" : p.lowStock ? "text-warn" : "")}>{out ? "Tugagan" : qtyWithPacks(p.stock.sellable, p.baseUnit, p.units)}</span>
                  {p.stock.expired > 0 ? (
                    <span className="ml-2 text-[12px] text-sale md:ml-0 md:block">{p.stock.expired} muddati oʻtgan</span>
                  ) : (
                    p.stock.nearestExpiry && <span className="ml-2 text-[12px] text-muted md:ml-0 md:block">muddat {formatDate(p.stock.nearestExpiry)}</span>
                  )}
                </span>
                <span className="row-span-2 text-right md:row-span-1">
                  <span className={cn("text-price block font-semibold", i >= 2 ? "text-[17px]" : "text-[15.5px]")}>{formatNumber(def?.price)}</span>
                  <span className="block text-[12px] text-muted">
                    soʻm / {def?.name}
                    {margin !== null ? ` · +${margin}%` : ""}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </>
  );
}

/** Kartalar (video-galereya uslubi): katta rasm, ustida narx yorlig'i, pastida nom va qisqa ma'lumot. */
export function ProductGrid({ items, size, showMargin, onOpen }: { items: Product[]; size: number; showMargin: boolean; onOpen: (p: Product) => void }) {
  const min = GRID_MIN[size - 1];
  return (
    <ul className="grid gap-x-4 gap-y-6" style={{ gridTemplateColumns: `repeat(auto-fill, minmax(min(${min}px, 100%), 1fr))` }}>
      {items.map((p) => {
        const { def, margin } = priceInfo(p, showMargin);
        const out = p.stock.sellable === 0;
        const meta = [p.category, p.manufacturer].filter(Boolean).join(" · ");
        return (
          <li key={p.id} className="min-w-0">
            <button type="button" onClick={() => onOpen(p)} className="group flex w-full cursor-pointer flex-col gap-2.5 text-left">
              <span className={cn("relative block aspect-video w-full overflow-hidden rounded-2xl bg-sunken ring-1 ring-line/70 transition-[border-radius,box-shadow] duration-200 group-hover:rounded-lg group-hover:shadow-soft-sm", !p.isActive && "opacity-60")}>
                {p.thumb ? (
                  // eslint-disable-next-line @next/next/no-img-element -- data URL
                  <img src={p.thumb} alt="" loading="lazy" decoding="async" className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.03]" />
                ) : (
                  <span className="grid size-full place-items-center text-muted">
                    <span className="flex flex-col items-center gap-1 leading-none">
                      <Pill className="size-7 opacity-50" aria-hidden />
                      <span className="text-[15px] font-semibold tracking-wide uppercase">{p.name.trim().slice(0, 2)}</span>
                    </span>
                  </span>
                )}
                <span className="text-price absolute right-2 bottom-2 rounded-md bg-black/75 px-1.5 py-0.5 text-[12.5px] font-semibold text-white">
                  {formatNumber(def?.price)} <span className="font-normal opacity-80">soʻm</span>
                </span>
                {(out || p.lowStock || p.stock.expired > 0) && (
                  <span className={cn("absolute top-2 left-2 rounded-md px-1.5 py-0.5 text-[11.5px] font-semibold text-white", out || p.stock.expired > 0 ? "bg-sale/90" : "bg-warn/90")}>
                    {out ? "Tugagan" : p.stock.expired > 0 ? "Muddati oʻtgan bor" : "Kam qoldi"}
                  </span>
                )}
                {(p.prescription || p.marked) && (
                  <span className="absolute top-2 right-2 flex gap-1">
                    {p.prescription && <span className="rounded-md bg-black/70 px-1.5 py-0.5 text-[11px] font-medium text-white">Rx</span>}
                    {p.marked && <span className="rounded-md bg-black/70 px-1.5 py-0.5 text-[11px] font-medium text-white">DM</span>}
                  </span>
                )}
              </span>
              <span className="flex min-w-0 px-0.5">
                <span className="min-w-0 flex-1">
                  <span className={cn("line-clamp-2 leading-snug font-medium", size >= 4 ? "text-[15.5px]" : "text-[14px]")}>{p.name}</span>
                  {meta && <span className="mt-0.5 block truncate text-[12.5px] text-muted">{meta}</span>}
                  <span className="block truncate text-[12.5px] text-muted">
                    <span className={cn(out ? "text-sale" : p.lowStock ? "text-warn" : "")}>{out ? "Tugagan" : qtyWithPacks(p.stock.sellable, p.baseUnit, p.units)}</span>
                    {def && ` · ${def.name}`}
                    {margin !== null && ` · +${margin}%`}
                    {!p.isActive && " · arxiv"}
                  </span>
                </span>
              </span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}
