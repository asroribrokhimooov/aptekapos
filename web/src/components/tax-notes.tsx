import type { ReactNode } from "react";
import { Info } from "lucide-react";
import { cn } from "@/lib/utils";

/** Sokin eslatma: rangli fon o'rniga — oddiy yuza, kichik belgi, qisqa sarlavha va izoh. */
export function Note({ title, children, className }: { title: string; children: ReactNode; className?: string }) {
  return (
    <div className={cn("flex gap-3 rounded-2xl bg-raised px-4 py-3.5 shadow-soft-sm", className)}>
      <Info className="mt-0.5 size-[18px] shrink-0 text-brass" strokeWidth={2} aria-hidden />
      <div className="min-w-0 text-[13px] leading-relaxed text-muted">
        <p className="mb-0.5 font-medium text-ink">{title}</p>
        {children}
      </div>
    </div>
  );
}

/** Farmatsevtika QQSi bo'yicha eslatma: Sozlamalar va Soliqlar sahifasida (aylanma rejimidagi MChJ uchun). */
export function PharmaVatWarning({ className }: { className?: string }) {
  return (
    <Note title="Farmatsevtika QQSi" className={className ?? "mt-3"}>
      2025-yil 1-apreldan farmatsevtika mahsuloti sotuvchi yuridik shaxslar daromadidan qatʼi nazar QQS toʻlovchi boʻladi (PF-229). Veterinariya preparatlari bunga kiradimi — soliq maslahatchisi bilan aniqlang. Kirsa, rejimni «QQS + foyda soligʻi» yoki «Soddalashtirilgan QQS» ga oʻtkazing.
    </Note>
  );
}
