import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

const money = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 0 });
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

export function formatNumber(value: number | null | undefined) {
  return money.format(Math.round(value ?? 0)).replace(/[  ]/g, " ");
}

export function formatDecimal(value: number | null | undefined) {
  return decimal.format(value ?? 0).replace(/[  ]/g, " ");
}

export function formatPrice(value: number | null | undefined) {
  return `${formatNumber(value)} soʻm`;
}

export function formatShort(value: number) {
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) return `${(value / 1_000_000_000).toFixed(1)} mlrd`;
  if (abs >= 1_000_000) return `${(value / 1_000_000).toFixed(abs >= 10_000_000 ? 0 : 1)} mln`;
  if (abs >= 1_000) return `${Math.round(value / 1_000)} ming`;
  return String(value);
}

const dateTime = new Intl.DateTimeFormat("ru-RU", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" });
const dateOnly = new Intl.DateTimeFormat("ru-RU", { day: "2-digit", month: "2-digit", year: "numeric" });
const timeOnly = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit" });

export const formatDateTime = (iso: string | null | undefined) => (iso ? dateTime.format(new Date(iso)) : "—");
export const formatDate = (iso: string | null | undefined) => (iso ? dateOnly.format(new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)) : "—");
export const formatTime = (iso: string | null | undefined) => (iso ? timeOnly.format(new Date(iso)) : "—");

/** Mahalliy sana YYYY-MM-DD */
export function isoDate(d: Date = new Date()) {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function daysAgo(n: number) {
  const d = new Date();
  d.setDate(d.getDate() - n);
  return isoDate(d);
}

export function monthStart() {
  const d = new Date();
  return isoDate(new Date(d.getFullYear(), d.getMonth(), 1));
}

export const currentPeriod = () => isoDate().slice(0, 7);

/** "12 500" kabi kiritilgan matndan son */
export function parseMoney(value: string): number {
  const n = Number(value.replace(/[^\d-]/g, ""));
  return Number.isFinite(n) ? n : 0;
}

export const saleStatusLabel = { completed: "Sotilgan", returned: "Qaytarilgan", partial_return: "Qisman qaytarilgan", void: "Bekor qilingan" } as const;
export const methodLabel: Record<string, string> = { cash: "Naqd", card: "Karta", transfer: "Oʻtkazma", credit: "Nasiya", bank: "Bank" };

/** Miqdorni qadoq + dona ko'rinishida: 125 ml (2 flakon + 25 ml) */
export function qtyWithPacks(qty: number, baseUnit: string, units: { name: string; factor: number }[]) {
  const pack = [...units].filter((u) => u.factor > 1).sort((a, b) => b.factor - a.factor)[0];
  if (!pack || qty < pack.factor) return `${formatNumber(qty)} ${baseUnit}`;
  const packs = Math.floor(qty / pack.factor);
  const rest = qty % pack.factor;
  return `${formatNumber(qty)} ${baseUnit} (${packs} ${pack.name}${rest ? ` + ${rest} ${baseUnit}` : ""})`;
}
