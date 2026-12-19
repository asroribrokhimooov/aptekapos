"use client";

import { createContext, forwardRef, useCallback, useContext, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from "react";
import { createPortal } from "react-dom";
import { CalendarDays, ChevronLeft, ChevronRight, Download, Loader2, X } from "lucide-react";
import { download } from "@/lib/api";
import { cn, daysAgo, formatNumber, formatPrice, isoDate, monthStart, parseMoney } from "@/lib/utils";

type Variant = "primary" | "soft" | "ghost" | "danger" | "ok";

export const buttonStyles = (variant: Variant = "primary", className?: string) =>
  cn(
    "inline-flex h-11 cursor-pointer items-center justify-center gap-2 rounded-xl px-4 text-[14px] font-semibold whitespace-nowrap transition-[opacity,transform,background-color] duration-150 disabled:cursor-not-allowed disabled:opacity-50 disabled:shadow-none disabled:active:scale-100 [&_svg]:size-4",
    variant === "primary" && "control-primary active:scale-[0.98]",
    variant === "ok" && "bg-ok text-white hover:opacity-90 active:scale-[0.98] dark:text-[#10241b]",
    variant === "soft" && "control-soft",
    variant === "ghost" && "text-ink hover:bg-sunken",
    variant === "danger" && "control-danger",
    className,
  );

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }>(function Button(
  { variant = "primary", className, type = "button", busy, children, disabled, ...props },
  ref,
) {
  return (
    <button ref={ref} type={type} className={buttonStyles(variant, className)} disabled={disabled || busy} aria-busy={busy || undefined} {...props}>
      {busy && <Loader2 className="animate-spin" />}
      {children}
    </button>
  );
});

export function Field({ label, hint, error, children, className }: { label: string; hint?: ReactNode; error?: string | null; children: ReactNode; className?: string }) {
  return (
    <label className={cn("block min-w-0", className)}>
      <span className="mb-1.5 block text-[13px] font-medium text-ink">{label}</span>
      {children}
      {hint && !error && <span className="mt-1 block text-[12px] text-muted">{hint}</span>}
      {error && <span role="alert" className="mt-1 block text-[12px] text-sale">{error}</span>}
    </label>
  );
}

const inputBase = "input-control min-w-0 w-full rounded-xl px-3.5 text-[15px] placeholder:text-muted";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function Input({ className, ...props }, ref) {
  return <input ref={ref} className={cn(inputBase, "h-12", className)} {...props} />;
});

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(function Textarea({ className, ...props }, ref) {
  return <textarea ref={ref} className={cn(inputBase, "resize-y py-3", className)} {...props} />;
});

/** So'm kiritish: 1 250 000 ko'rinishida guruhlaydi. */
export const MoneyInput = forwardRef<HTMLInputElement, Omit<InputHTMLAttributes<HTMLInputElement>, "value" | "onChange"> & { value: number; onValue: (v: number) => void }>(function MoneyInput(
  { value, onValue, className, ...props },
  ref,
) {
  return (
    <input
      ref={ref}
      inputMode="numeric"
      className={cn(inputBase, "text-price h-12", className)}
      value={value ? formatNumber(value) : ""}
      onChange={(e) => {
        const input = e.currentTarget;
        const amount = parseMoney(input.value);
        if (amount === null) {
          input.value = value ? formatNumber(value) : "";
          input.setCustomValidity("Faqat butun soʻm kiriting. Eng katta summa 1 000 000 000 000.");
          input.reportValidity();
          input.setCustomValidity("");
          return;
        }
        onValue(amount);
      }}
      onFocus={(e) => e.target.select()}
      {...props}
    />
  );
});

export function Select({ className, children, ...props }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select className={cn(inputBase, "h-12 cursor-pointer pr-3", className)} {...props}>
      {children}
    </select>
  );
}

export function Card({ className, children, title, actions }: { className?: string; children: ReactNode; title?: ReactNode; actions?: ReactNode }) {
  return (
    <section className={cn("neu surface-card p-5 md:p-6", className)}>
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          {title && <h2 className="text-title text-[17px]">{title}</h2>}
          {actions && <div className="flex max-w-full min-w-0 flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Toggle({ checked, onChange, label, hint, className }: { checked: boolean; onChange: (v: boolean) => void; label: string; hint?: string; className?: string }) {
  return (
    <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)} className={cn("-my-1.5 flex min-h-10 cursor-pointer items-start gap-3 py-1.5 text-left text-[14px]", className)}>
      <span className={cn("neu-inset relative mt-0.5 h-7 w-12 shrink-0 rounded-full transition-colors", checked && "bg-ink")}>
        <span className={cn("absolute top-1 left-1 size-5 rounded-full bg-raised shadow-soft-sm transition-transform duration-200", checked && "translate-x-5")} />
      </span>
      <span>
        {label}
        {hint && <span className="block text-[12px] text-muted">{hint}</span>}
      </span>
    </button>
  );
}

type Tone = "neutral" | "ok" | "warn" | "bad" | "ink" | "accent";

export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center rounded-full px-2.5 text-[12px] font-medium whitespace-nowrap",
        tone === "neutral" && "neu-inset text-muted",
        tone === "ok" && "status-badge text-ok",
        tone === "warn" && "status-badge text-warn",
        tone === "bad" && "status-badge text-sale",
        tone === "accent" && "status-badge text-brass",
        tone === "ink" && "bg-ink text-inverse",
        className,
      )}
    >
      {children}
    </span>
  );
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-heading">
      <div className="min-w-0">
        <h1 className="text-display text-[25px] md:text-[30px]">{title}</h1>
        {description && <p className="mt-1 text-[14px] text-muted">{description}</p>}
      </div>
      {actions && <div className="action-list flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}

export function Stat({ label, value, hint, tone, className }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "ok" | "bad" | "warn"; className?: string }) {
  return (
    <div className={cn("neu metric p-4 md:p-5", className)}>
      <p className="text-[12.5px] text-muted">{label}</p>
      <p className={cn("metric-value text-price text-title mt-1 leading-tight text-balance", tone === "ok" && "text-ok", tone === "bad" && "text-sale", tone === "warn" && "text-warn")}>{value}</p>
      {hint && <div className="mt-1 text-[12px] text-muted">{hint}</div>}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="animate-fade rounded-xl border border-dashed border-line bg-surface p-7 text-center text-[14px] text-muted">{children}</p>;
}

export function ErrorNote({ message }: { message: string | null | undefined }) {
  if (!message) return null;
  return (
    <p role="alert" className="animate-pop rounded-xl border border-sale/35 bg-sale/5 px-4 py-3 text-[14px] text-sale">
      {message}
    </p>
  );
}

export function Loading({ label = "Yuklanmoqda…", rows = 4 }: { label?: string; rows?: number }) {
  return (
    <div role="status" aria-label={label} className="animate-fade py-3">
      <span className="sr-only">{label}</span>
      <div className="flex flex-col gap-2.5">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="skeleton h-9 rounded-xl" style={{ width: `${100 - ((i * 13) % 30)}%`, animationDelay: `${i * 90}ms` }} />
        ))}
      </div>
    </div>
  );
}

/** Gorizontal aylanadigan qator: sig'magan tomonida chet xiralashadi («davomi bor»), tanlangan band ko'rinishga suriladi. */
function useXFade<E extends HTMLElement>(active?: unknown) {
  const ref = useRef<E>(null);
  const [edges, setEdges] = useState({ left: false, right: false });
  const measure = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const left = el.scrollLeft > 2;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 2;
    setEdges((e) => (e.left === left && e.right === right ? e : { left, right }));
  }, []);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    el.addEventListener("scroll", measure, { passive: true });
    return () => {
      ro.disconnect();
      el.removeEventListener("scroll", measure);
    };
  }, [measure]);
  useEffect(() => {
    const el = ref.current;
    const on = el?.querySelector<HTMLElement>('[aria-checked="true"], [data-active="true"]');
    if (!el || !on || el.scrollWidth <= el.clientWidth) return;
    // Faqat qatorning o'zi suriladi (sahifa emas)
    const target = on.offsetLeft - (el.clientWidth - on.offsetWidth) / 2;
    el.scrollTo({ left: Math.max(0, target), behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  }, [active]);
  return { ref, fade: cn(edges.left && "x-fade-left", edges.right && "x-fade-right") };
}

export function Segmented<T extends string>({ value, onChange, options, label, className }: { value: T; onChange: (v: T) => void; options: { value: T; label: string }[]; label: string; className?: string }) {
  const { ref, fade } = useXFade<HTMLDivElement>(value);
  return (
    <div ref={ref} role="radiogroup" aria-label={label} className={cn("neu-inset scrollbar-none relative flex max-w-full min-w-0 gap-1 overflow-x-auto rounded-xl p-1", fade, className)}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          tabIndex={o.value === value || (!options.some((x) => x.value === value) && options[0] === o) ? 0 : -1}
          onKeyDown={(e) => {
            const keys = ["ArrowLeft", "ArrowUp", "ArrowRight", "ArrowDown", "Home", "End"];
            if (!keys.includes(e.key)) return;
            e.preventDefault();
            const step = keys.indexOf(e.key) < 2 ? -1 : 1;
            const next = e.key === "Home" ? 0 : e.key === "End" ? options.length - 1 : (options.indexOf(o) + step + options.length) % options.length;
            (ref.current?.children[next] as HTMLElement)?.focus();
            onChange(options[next].value);
          }}
          onClick={() => onChange(o.value)}
          className={cn("h-9 shrink-0 cursor-pointer rounded-lg px-3.5 text-[13px] font-medium whitespace-nowrap text-muted transition-[color,background-color,box-shadow] duration-200 hover:text-ink", o.value === value && "bg-raised font-semibold text-brass shadow-soft-sm")}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Modal

// Ochiq oynalar navbati: Escape faqat eng ustidagini yopadi (PIN oynasi ostidagi qaytarish oynasi yopilib ketmasin)
const modalStack: object[] = [];
let bodyOverflow = "";

/** Biror oyna ochiqmi — kassaning F4/F8 kabi tezkor tugmalari oyna ustidan ishlamasligi uchun */
export const anyModalOpen = () => modalStack.length > 0;

export function Modal({ open, onClose, title, children, footer, wide, className, busy }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; wide?: boolean | "xl"; className?: string; busy?: boolean }) {
  const titleId = useId();
  const panel = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  const isBusy = useRef(busy);
  useEffect(() => {
    close.current = onClose;
    isBusy.current = busy;
  });
  useEffect(() => {
    if (!open) return;
    const me = {};
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialog = panel.current;
    modalStack.push(me);
    const onKey = (e: KeyboardEvent) => {
      // So'rov ketayotganda (saqlash, to'lov) oyna yopilmaydi — natija yo'qolib qolmasin
      if (modalStack.at(-1) !== me || e.defaultPrevented) return;
      if (e.key === "Escape" && !isBusy.current) {
        e.preventDefault();
        close.current();
      }
      if (e.key === "Tab" && dialog) {
        const inputs = [...dialog.querySelectorAll<HTMLElement>("a[href],button,input,select,textarea,[tabindex]")]
          .filter((n) => n.tabIndex >= 0 && !n.matches(":disabled") && n.getClientRects().length);
        const first = inputs.at(0) ?? dialog, last = inputs.at(-1) ?? dialog;
        if (document.activeElement === (e.shiftKey ? first : last) || !inputs.includes(document.activeElement as HTMLElement)) {
          e.preventDefault();
          (e.shiftKey ? last : first).focus();
        }
      }
    };
    window.addEventListener("keydown", onKey);
    if (modalStack.length === 1) bodyOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", onKey);
      modalStack.splice(modalStack.indexOf(me), 1);
      if (!modalStack.length) document.body.style.overflow = bodyOverflow;
      if (previous?.isConnected && !dialog?.contains(previous)) previous.focus({ preventScroll: true });
    };
  }, [open]);
  const requestClose = () => {
    if (!busy) onClose();
  };
  useEffect(() => {
    // Fokus orqadagi maydonda qolmasin (masalan kassa qidiruvi): aks holda yozilgan summa yoki Enter
    // ochiq oynaga emas, orqadagi sahifaga ketadi. autoFocus'li element bo'lsa — u allaqachon fokusda.
    if (!open) return;
    const el = panel.current;
    if (el && !el.contains(document.activeElement)) el.focus({ preventScroll: true });
  }, [open]);
  if (!open || typeof document === "undefined") return null;
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end justify-center sm:items-center sm:p-4" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <button type="button" tabIndex={-1} aria-label="Yopish" onClick={requestClose} className="modal-scrim absolute inset-0 cursor-default bg-scrim" />
      <div
        ref={panel}
        tabIndex={-1}
        className={cn(
          "modal-sheet relative flex max-h-[92dvh] w-full flex-col rounded-t-[20px] bg-raised shadow-soft-lg outline-none sm:rounded-[20px]",
          wide === "xl" ? "sm:max-w-5xl" : wide ? "sm:max-w-3xl" : "sm:max-w-lg",
          className,
        )}
      >
        <div className="flex items-center justify-between gap-3 px-5 pt-5 pb-3 md:px-6">
          <h2 id={titleId} className="text-title min-w-0 text-[19px]">{title}</h2>
          <button type="button" onClick={requestClose} disabled={busy} aria-label="Yopish" className="neu-press grid size-10 shrink-0 cursor-pointer place-items-center rounded-full disabled:opacity-40">
            <X className="size-4" />
          </button>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pb-5 md:px-6">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-4 pb-[max(env(safe-area-inset-bottom),16px)] md:px-6">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

// ---------------------------------------------------------------- Jadval

export function Table({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div tabIndex={0} className={cn("table-wrap -mx-5 min-w-0 overflow-x-auto md:-mx-6", className)}>
      <table className="w-full min-w-[640px] border-collapse text-[14px]">{children}</table>
    </div>
  );
}

export function Th({ children, right, className }: { children?: ReactNode; right?: boolean; className?: string }) {
  return <th scope="col" className={cn("border-b border-line px-3 py-2.5 text-[12px] font-medium whitespace-nowrap text-muted first:pl-5 last:pr-5 md:first:pl-6 md:last:pr-6", right ? "text-right" : "text-left", className)}>{children}</th>;
}

export function Td({ children, right, className, colSpan }: { children?: ReactNode; right?: boolean; className?: string; colSpan?: number }) {
  return (
    <td colSpan={colSpan} className={cn("border-b border-line/60 px-3 py-3 align-middle first:pl-5 last:pr-5 md:first:pl-6 md:last:pr-6", right && "text-price text-right whitespace-nowrap", className)}>
      {children}
    </td>
  );
}

export function Money({ value, className, signed }: { value: number | null | undefined; className?: string; signed?: boolean }) {
  const v = value ?? 0;
  return <span className={cn("text-price whitespace-nowrap", signed && v > 0 && "text-ok", signed && v < 0 && "text-sale", className)}>{signed && v > 0 ? "+" : ""}{formatPrice(v)}</span>;
}

export function Pager({ page, size, total, onPage }: { page: number; size: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / size));
  if (pages <= 1) return null;
  // Sahifa raqamlari: 1 … 4 5 6 … 20
  const nums: (number | "…")[] = [];
  for (let i = 1; i <= pages; i++) {
    if (i === 1 || i === pages || Math.abs(i - page) <= 1) nums.push(i);
    else if (nums[nums.length - 1] !== "…") nums.push("…");
  }
  const go = (p: number) => {
    onPage(p);
    if (typeof window !== "undefined") window.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
  };
  return (
    <nav className="mt-4 flex flex-wrap items-center justify-between gap-3 text-[13px] text-muted" aria-label="Sahifalar">
      <span>
        {(page - 1) * size + 1}–{Math.min(total, page * size)} / {formatNumber(total)}
      </span>
      <div className="flex items-center gap-1">
        <button type="button" disabled={page <= 1} onClick={() => go(page - 1)} className="neu-press flex h-9 cursor-pointer items-center gap-1 rounded-full px-3 disabled:opacity-40" aria-label="Oldingi sahifa">
          <ChevronLeft className="size-4" /> <span className="hidden sm:inline">Oldingi</span>
        </button>
        {nums.map((n, i) =>
          n === "…" ? (
            <span key={`e${i}`} className="px-1">
              …
            </span>
          ) : (
            <button
              key={n}
              type="button"
              onClick={() => go(n)}
              aria-current={n === page ? "page" : undefined}
              className={cn("grid h-9 min-w-9 cursor-pointer place-items-center rounded-full px-2 tabular-nums", n === page ? "bg-ink font-medium text-inverse" : "hover:bg-sunken")}
            >
              {n}
            </button>
          ),
        )}
        <button type="button" disabled={page >= pages} onClick={() => go(page + 1)} className="neu-press flex h-9 cursor-pointer items-center gap-1 rounded-full px-3 disabled:opacity-40" aria-label="Keyingi sahifa">
          <span className="hidden sm:inline">Keyingi {Math.min(size, total - page * size) > 0 ? Math.min(size, total - page * size) : ""}</span> <ChevronRight className="size-4" />
        </button>
      </div>
    </nav>
  );
}

// ---------------------------------------------------------------- Davr tanlash

export type Range = { from: string; to: string };

export const presets: { key: string; label: string; range: () => Range }[] = [
  { key: "today", label: "Bugun", range: () => ({ from: isoDate(), to: isoDate() }) },
  { key: "yesterday", label: "Kecha", range: () => ({ from: daysAgo(1), to: daysAgo(1) }) },
  { key: "7", label: "7 kun", range: () => ({ from: daysAgo(6), to: isoDate() }) },
  { key: "month", label: "Shu oy", range: () => ({ from: monthStart(), to: isoDate() }) },
  { key: "30", label: "30 kun", range: () => ({ from: daysAgo(29), to: isoDate() }) },
  {
    key: "lastmonth",
    label: "O'tgan oy",
    range: () => {
      const d = new Date();
      return { from: isoDate(new Date(d.getFullYear(), d.getMonth() - 1, 1)), to: isoDate(new Date(d.getFullYear(), d.getMonth(), 0)) };
    },
  },
  { key: "year", label: "Shu yil", range: () => ({ from: `${new Date().getFullYear()}-01-01`, to: isoDate() }) },
];

// ---------------------------------------------------------------- Sana kiritish (kk.oo.yyyy)

const isoToText = (iso: string) => (/^\d{4}-\d{2}-\d{2}$/.test(iso) ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : "");

function maskDate(raw: string) {
  const d = raw.replace(/\D/g, "").slice(0, 8);
  return d.slice(0, 2) + (d.length > 2 ? `.${d.slice(2, 4)}` : "") + (d.length > 4 ? `.${d.slice(4)}` : "");
}

/** "31.12.2026" → "2026-12-31"; noto'g'ri sana (31.02) — null. */
export function textToIso(text: string): string | null {
  const m = /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(text);
  if (!m) return null;
  const [, dd, mm, yyyy] = m;
  const d = new Date(Number(yyyy), Number(mm) - 1, Number(dd));
  if (d.getFullYear() !== Number(yyyy) || d.getMonth() !== Number(mm) - 1 || d.getDate() !== Number(dd) || Number(yyyy) < 1900) return null;
  return `${yyyy}-${mm}-${dd}`;
}

type DateInputProps = { value: string; onChange: (iso: string) => void; min?: string; max?: string; required?: boolean; className?: string; inputClassName?: string; "aria-label"?: string; autoFocus?: boolean };

/**
 * Sana maydoni: har doim kk.oo.yyyy ko'rinishida (brauzer tiliga bog'liq emas), qo'lda yozish yoki kalendardan tanlash.
 * Qiymat ISO (yyyy-mm-dd) yoki bo'sh qator.
 */
export function DateInput({ value, onChange, min, max, required, className, inputClassName, autoFocus, "aria-label": ariaLabel }: DateInputProps) {
  const [text, setText] = useState(() => isoToText(value));
  const [seen, setSeen] = useState(value);
  const picker = useRef<HTMLInputElement>(null);
  if (value !== seen) {
    setSeen(value);
    setText(isoToText(value));
  }
  const iso = textToIso(text);
  const outside = iso !== null && ((min && iso < min) || (max && iso > max));
  const invalid = text.length === 10 && (iso === null || Boolean(outside));
  return (
    <div className={cn("relative min-w-0", className)}>
      <input
        value={text}
        inputMode="numeric"
        autoComplete="off"
        autoFocus={autoFocus}
        placeholder="kk.oo.yyyy"
        aria-label={ariaLabel}
        aria-invalid={invalid || undefined}
        onChange={(e) => {
          const next = maskDate(e.target.value);
          setText(next);
          if (!next && !required) onChange("");
          const parsed = textToIso(next);
          if (parsed && !(min && parsed < min) && !(max && parsed > max)) onChange(parsed);
        }}
        onBlur={() => {
          if (text && (!iso || outside)) setText(isoToText(value));
        }}
        className={cn(inputBase, "text-price h-12 pr-11 text-[14px]", inputClassName, invalid && "outline-2 outline-sale")}
      />
      <button
        type="button"
        aria-label="Kalendardan tanlash"
        onClick={() => {
          const el = picker.current;
          if (!el) return;
          try {
            el.showPicker();
          } catch {
            el.focus();
          }
        }}
        className="absolute top-1/2 right-1.5 grid size-8 -translate-y-1/2 cursor-pointer place-items-center rounded-full text-muted hover:bg-sunken hover:text-ink"
      >
        <CalendarDays className="size-4" />
      </button>
      <input ref={picker} type="date" tabIndex={-1} aria-hidden value={value} min={min} max={max} onChange={(e) => onChange(e.target.value)} className="pointer-events-none absolute right-0 bottom-0 size-px opacity-0" />
    </div>
  );
}

const MONTHS = ["Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun", "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr"];

export const monthLabel = (ym: string) => (/^\d{4}-\d{2}$/.test(ym) ? `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(0, 4)}` : ym);

/** Oy tanlash: «Dekabr 2026», oldingi/keyingi oy tugmalari (brauzerning «2026 M12» ko'rinishi o'rniga). */
export function MonthInput({ value, onChange, max, className }: { value: string; onChange: (ym: string) => void; max?: string; className?: string }) {
  const picker = useRef<HTMLInputElement>(null);
  const shift = (n: number) => {
    const d = new Date(Number(value.slice(0, 4)), Number(value.slice(5, 7)) - 1 + n, 1);
    const ym = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    if (!max || ym <= max) onChange(ym);
  };
  const atMax = Boolean(max && value >= max);
  return (
    <div className={cn("neu-inset relative inline-flex h-11 items-center rounded-full p-1", className)}>
      <button type="button" aria-label="Oldingi oy" onClick={() => shift(-1)} className="grid size-9 cursor-pointer place-items-center rounded-full text-muted hover:bg-sunken hover:text-ink">
        <ChevronLeft className="size-4" />
      </button>
      <button
        type="button"
        onClick={() => {
          try {
            picker.current?.showPicker();
          } catch {
            picker.current?.focus();
          }
        }}
        className="min-w-32 cursor-pointer px-2 text-center text-[14px] font-medium"
        aria-label={monthLabel(value) + ", oyni tanlash"}
      >
        {monthLabel(value)}
      </button>
      <button
        type="button"
        aria-label="Keyingi oy"
        disabled={atMax}
        onClick={() => shift(1)}
        className="grid size-9 cursor-pointer place-items-center rounded-full text-muted hover:bg-sunken hover:text-ink disabled:cursor-not-allowed disabled:opacity-30"
      >
        <ChevronRight className="size-4" />
      </button>
      <input ref={picker} type="month" tabIndex={-1} aria-hidden value={value} max={max} onChange={(e) => e.target.value && onChange(e.target.value)} className="pointer-events-none absolute bottom-0 left-1/2 size-px opacity-0" />
    </div>
  );
}

export function DateRange({ value, onChange, className }: { value: Range; onChange: (r: Range) => void; className?: string }) {
  const active = presets.find((p) => {
    const r = p.range();
    return r.from === value.from && r.to === value.to;
  })?.key;
  const { ref, fade } = useXFade<HTMLDivElement>(active);
  return (
    <div className={cn("flex max-w-full min-w-0 flex-wrap items-center gap-2", className)}>
      <div ref={ref} className={cn("neu-inset scrollbar-none relative flex max-w-full min-w-0 gap-1 overflow-x-auto rounded-xl p-1", fade)}>
        {presets.map((p) => (
          <button
            key={p.key}
            type="button"
            data-active={active === p.key}
            aria-pressed={active === p.key}
            onClick={() => onChange(p.range())}
            className={cn("h-8 shrink-0 cursor-pointer rounded-full px-3 text-[12.5px] font-medium whitespace-nowrap text-muted", active === p.key && "bg-raised text-ink shadow-soft-sm")}
          >
            {p.label}
          </button>
        ))}
      </div>
      <div className="flex min-w-0 items-center gap-1.5">
        <DateInput required value={value.from} max={value.to} onChange={(v) => v && onChange({ ...value, from: v })} className="w-[9.5rem]" inputClassName="h-10 rounded-full pl-3.5" aria-label="Boshlanish" />
        <span className="text-muted">—</span>
        <DateInput required value={value.to} min={value.from} onChange={(v) => v && onChange({ ...value, to: v })} className="w-[9.5rem]" inputClassName="h-10 rounded-full pl-3.5" aria-label="Tugash" />
      </div>
    </div>
  );
}

export function ExportButton({ path, params, label = "Excel", className }: { path: string; params?: Record<string, string | number | boolean | null | undefined>; label?: string; className?: string }) {
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <Button
      variant="soft"
      busy={busy}
      className={className}
      onClick={async () => {
        setBusy(true);
        try {
          await download(path, { ...params, format: "xlsx" });
        } catch (e) {
          toast((e as Error).message, "bad");
        } finally {
          setBusy(false);
        }
      }}
    >
      {!busy && <Download />} {label}
    </Button>
  );
}

// ---------------------------------------------------------------- Bildirishnoma

type ToastItem = { id: number; text: string; tone: "ok" | "bad" | "info" };
const ToastContext = createContext<(text: string, tone?: ToastItem["tone"]) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const push = useCallback((text: string, tone: ToastItem["tone"] = "ok") => {
    const id = Date.now() + Math.random();
    setItems((list) => [...list.slice(-3), { id, text, tone }]);
    window.setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), tone === "bad" ? 6000 : 3500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 bottom-24 z-[80] flex flex-col items-center gap-2 px-4 lg:bottom-6" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} role="status" className={cn("neu-lg toast-in pointer-events-auto flex max-w-md items-center gap-2.5 rounded-2xl px-4 py-3 text-[14px]", t.tone === "bad" && "text-sale", t.tone === "ok" && "text-ink")}>
            <span className={cn("size-2 shrink-0 rounded-full", t.tone === "bad" ? "bg-sale" : t.tone === "ok" ? "bg-ok" : "bg-brass")} />
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

/** Tasdiqlash oynasi (brauzer confirm() o'rniga). */
export function Confirm({ open, title, text, onCancel, onConfirm, danger, busy, confirmLabel = "Tasdiqlash", children }: { open: boolean; title: string; text?: ReactNode; onCancel: () => void; onConfirm: () => void; danger?: boolean; busy?: boolean; confirmLabel?: string; children?: ReactNode }) {
  return (
    <Modal
      open={open}
      busy={busy}
      onClose={onCancel}
      title={title}
      footer={
        <>
          <Button variant="soft" disabled={busy} onClick={onCancel}>
            Bekor
          </Button>
          <Button variant={danger ? "danger" : "primary"} onClick={onConfirm} busy={busy}>
            {confirmLabel}
          </Button>
        </>
      }
    >
      {text && <div className="text-[14px] text-muted">{text}</div>}
      {children}
    </Modal>
  );
}
