"use client";

import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";

export type NavItem<T extends string> = { value: T; label: string; hint?: string; icon: LucideIcon };
export type NavGroup<T extends string> = { group: string; items: NavItem<T>[] };

/**
 * Bo'limlar navigatsiyasi (minimal): katta ekranda — chapda guruhlangan matnli ro'yxat,
 * kichik ekranda — gorizontal aylantiriladigan tugmalar. Tanlangan bo'lim sarlavhasi `SectionTitle` da.
 */
export function SectionNav<T extends string>({ groups, value, onChange, label }: { groups: NavGroup<T>[]; value: T; onChange: (v: T) => void; label: string }) {
  const items = groups.flatMap((g) => g.items);
  return (
    <>
      <nav aria-label={label} className="-mx-1 mb-4 flex gap-1.5 overflow-x-auto px-1 pb-1 lg:hidden">
        {items.map((i) => (
          <button
            key={i.value}
            type="button"
            onClick={() => onChange(i.value)}
            aria-current={value === i.value ? "page" : undefined}
            className={cn("h-9 shrink-0 cursor-pointer rounded-lg px-3.5 text-[13px] whitespace-nowrap transition-colors", value === i.value ? "control-primary font-medium" : "text-muted hover:bg-sunken hover:text-ink")}
          >
            {i.label}
          </button>
        ))}
      </nav>
      <nav aria-label={label} className="neu hidden max-h-[calc(100dvh-3rem)] flex-col gap-4 overflow-y-auto rounded-2xl p-3 lg:sticky lg:top-6 lg:flex">
        {groups.map((g) => (
          <section key={g.group}>
            <h2 className="mb-1 px-3 text-[11.5px] font-medium tracking-[0.06em] text-muted uppercase">{g.group}</h2>
            <ul className="flex flex-col gap-0.5">
              {g.items.map((i) => {
                const on = value === i.value;
                return (
                  <li key={i.value}>
                    <button
                      type="button"
                      onClick={() => onChange(i.value)}
                      aria-current={on ? "page" : undefined}
                      className={cn("flex h-9 w-full cursor-pointer items-center gap-2.5 rounded-xl px-3 text-left text-[14px] transition-colors", on ? "bg-brass/10 font-semibold text-brass" : "text-muted hover:bg-sunken hover:text-ink")}
                    >
                      <i.icon className={cn("size-[17px] shrink-0", on ? "text-brass" : "opacity-70")} strokeWidth={1.9} />
                      <span className="truncate">{i.label}</span>
                    </button>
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
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <span className="min-w-0">
        <h2 className="text-title text-[22px] leading-tight">{item.label}</h2>
        {item.hint && <p className="mt-0.5 text-[13px] text-muted">{item.hint}</p>}
      </span>
      {children}
    </div>
  );
}
