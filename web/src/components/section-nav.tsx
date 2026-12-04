"use client";

import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type NavItem<T extends string> = { value: T; label: string; hint?: string; icon: LucideIcon; color: string };
export type NavGroup<T extends string> = { group: string; items: NavItem<T>[] };

/**
 * Bo'limlar navigatsiyasi: katta ekranda — chapda guruhlangan ro'yxat (rangli belgi, nom, izoh),
 * kichik ekranda — gorizontal aylantiriladigan tugmalar. Tanlangan bo'lim sarlavhasi `SectionTitle` da.
 */
export function SectionNav<T extends string>({ groups, value, onChange, label }: { groups: NavGroup<T>[]; value: T; onChange: (v: T) => void; label: string }) {
  const items = groups.flatMap((g) => g.items);
  return (
    <>
      <nav aria-label={label} className="-mx-1 mb-4 flex gap-2 overflow-x-auto px-1 pb-1 lg:hidden">
        {items.map((i) => (
          <button
            key={i.value}
            type="button"
            onClick={() => onChange(i.value)}
            aria-current={value === i.value ? "page" : undefined}
            className={cn("flex h-10 shrink-0 cursor-pointer items-center gap-2 rounded-full px-3.5 text-[13px] font-medium whitespace-nowrap transition-colors", value === i.value ? "bg-ink text-inverse" : "bg-raised text-muted shadow-soft-sm hover:text-ink")}
          >
            <i.icon className="size-4" style={value === i.value ? undefined : { color: i.color }} />
            {i.label}
          </button>
        ))}
      </nav>
      <nav aria-label={label} className="hidden flex-col gap-4 lg:sticky lg:top-4 lg:flex">
        {groups.map((g) => (
          <section key={g.group}>
            <h2 className="mb-1.5 px-3 text-[11.5px] font-medium tracking-[0.07em] text-muted uppercase">{g.group}</h2>
            <ul className="overflow-hidden rounded-2xl bg-raised shadow-soft-sm">
              {g.items.map((i, idx) => {
                const on = value === i.value;
                return (
                  <li key={i.value}>
                    <button type="button" onClick={() => onChange(i.value)} aria-current={on ? "page" : undefined} className={cn("flex w-full cursor-pointer items-center gap-3 px-3 py-2.5 text-left transition-colors", on ? "bg-brass/12" : "hover:bg-sunken")}>
                      <span className="grid size-8 shrink-0 place-items-center rounded-[9px] text-white" style={{ background: i.color }}>
                        <i.icon className="size-[17px]" strokeWidth={2.1} />
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className={cn("block truncate text-[14px]", on && "font-medium")}>{i.label}</span>
                        {i.hint && <span className="block truncate text-[11.5px] text-muted">{i.hint}</span>}
                      </span>
                    </button>
                    {idx < g.items.length - 1 && <div className="ml-[56px] border-b border-line/60" />}
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </nav>
    </>
  );
}

export function SectionTitle<T extends string>({ item, children }: { item: NavItem<T> | undefined; children?: React.ReactNode }) {
  if (!item) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-3">
      <span className="grid size-10 place-items-center rounded-[11px] text-white" style={{ background: item.color }}>
        <item.icon className="size-5" strokeWidth={2.1} />
      </span>
      <span className="min-w-0 flex-1">
        <h2 className="font-display text-[21px] leading-tight font-semibold">{item.label}</h2>
        {item.hint && <p className="text-[13px] text-muted">{item.hint}</p>}
      </span>
      {children}
    </div>
  );
}
