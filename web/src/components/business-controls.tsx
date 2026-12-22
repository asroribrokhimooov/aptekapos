"use client";

import Link from "next/link";
import { ArrowUpRight, Bell, Check, ChevronRight, ChevronsRight, CircleAlert, Plus, Search, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export function LinkButton({ href, children }: { href: string; children: ReactNode }) {
  return (
    <Link className="ub-link" href={href}>
      {children}
      <ArrowUpRight size={15} />
    </Link>
  );
}
export function Divider({ children }: { children?: ReactNode }) {
  return <div className="ub-divider">{children}</div>;
}
export function Seek({ value, onChange, label }: { value: string; onChange: (q: string) => void; label: string }) {
  const [show, setShow] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      className={cn("ub-seek", (show || value) && "ub-expanded")}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setShow(false);
      }}
    >
      <button
        type="button"
        aria-label={show || value ? label : "Qidirish · " + label}
        onClick={() => {
          setShow(true);
          input.current?.focus();
        }}
      >
        <Search size={17} />
        <span>{value || show ? "" : "Qidirish"}</span>
      </button>
      <input
        ref={input}
        value={value}
        onFocus={() => setShow(true)}
        aria-label={label}
        placeholder={label}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            onChange("");
            input.current?.blur();
          }
        }}
      />
      {value && (
        <button
          type="button"
          aria-label="Qidiruvni tozalash"
          onClick={() => {
            onChange("");
            input.current?.focus();
          }}
        >
          <X size={15} />
        </button>
      )}
    </div>
  );
}
export function ActionMenu({ items }: { items: { label: string; href: string }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <div
      className="ub-liquid"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") setOpen(false);
      }}
    >
      <button type="button" aria-label="Tezkor amallar" aria-expanded={open} onClick={() => setOpen(!open)}>
        <Plus size={20} />
      </button>
      {open && (
        <div>
          {items.map((a, i) => (
            <Link key={a.href} href={a.href} onClick={() => setOpen(false)} style={{ animationDelay: i * 45 + "ms" }}>
              {a.label}
              <ChevronRight size={15} />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
export function SlideConfirm({
  label,
  onConfirm,
  danger,
  busy,
  disabled,
}: {
  label: string;
  onConfirm: () => void;
  danger?: boolean;
  busy?: boolean;
  disabled?: boolean;
}) {
  const [x, setX] = useState(0);
  const [armed, setArmed] = useState(false);
  const origin = useRef<number | null>(null);
  const dragged = useRef(false);
  const lock = useRef(false);
  useEffect(() => {
    if (!armed) return;
    const t = setTimeout(() => setArmed(false), 5000);
    return () => clearTimeout(t);
  }, [armed]);
  const commit = () => {
    if (busy || disabled || lock.current) return;
    lock.current = true;
    setArmed(false);
    onConfirm();
    setTimeout(() => {
      lock.current = false;
      setX(0);
    }, 600);
  };
  return (
    <button
      type="button"
      className={cn("ub-slide", danger && "ub-danger")}
      disabled={busy || disabled}
      title="O‘ngga suring yoki ikki marta bosing"
      onBlur={() => setArmed(false)}
      aria-label={busy ? "Bajarilmoqda…" : armed ? "Yana bosing · " + label : label + " · suring yoki ikki marta bosing"}
      onPointerDown={(e) => {
        if (e.button !== 0) return;
        dragged.current = false;
        origin.current = e.clientX;
        e.currentTarget.setPointerCapture(e.pointerId);
      }}
      onPointerMove={(e) => {
        if (origin.current !== null)
          setX(Math.max(0, Math.min(1, (e.clientX - origin.current) / (e.currentTarget.clientWidth - 46))));
      }}
      onPointerCancel={() => {
        origin.current = null;
        dragged.current = true;
        setArmed(false);
        setX(0);
      }}
      onPointerUp={(e) => {
        const start = origin.current;
        origin.current = null;
        dragged.current = start !== null && Math.abs(e.clientX - start) > 6;
        if (start !== null && e.clientX - start >= (e.currentTarget.clientWidth - 46) * 0.86) {
          setX(1);
          commit();
        } else {
          setX(0);
          if (dragged.current) setArmed(false);
        }
      }}
      onClick={(e) => {
        if (lock.current) return;
        if (e.detail && dragged.current) return;
        if (armed) commit();
        else setArmed(true);
      }}
    >
      <span aria-live="polite">{busy ? "Bajarilmoqda…" : armed ? "Yana bosing" : label}</span>
      <i style={{ left: "calc(" + x * 100 + "% + " + (4 - x * 46) + "px)" }}>
        {armed ? <Check size={18} /> : <ChevronsRight size={18} />}
      </i>
    </button>
  );
}
export function Banner({ tone, text, close }: { tone: "ok" | "info" | "bad"; text: string; close: () => void }) {
  const Icon = tone === "bad" ? CircleAlert : tone === "ok" ? Check : Bell;
  return (
    <div className="ub-banner" role={tone === "bad" ? "alert" : "status"}>
      <i className={"ub-" + tone}>
        <Icon size={19} />
      </i>
      <div className="min-w-0 flex-1">
        <strong>{tone === "bad" ? "Diqqat" : tone === "ok" ? "Bajarildi" : "Ubox POS"}</strong>
        <p className="break-words">{text}</p>
      </div>
      <button type="button" onClick={close} aria-label="Xabarni yopish">
        <X size={15} />
      </button>
    </div>
  );
}
