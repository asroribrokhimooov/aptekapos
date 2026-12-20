"use client";

export type PrintResult = { ok: boolean; reason?: string; printer?: string };
export type PrinterInfo = { name: string; displayName: string; isDefault: boolean; virtual: boolean };

type DesktopBridge = {
  /** Telegram orqali kirish oynasi: qaytish manziliga yetganda to'liq manzilni qaytaradi */
  telegramLogin?: (url: string, redirectUri: string) => Promise<{ ok: boolean; url?: string; reason?: string }>;
  print: () => Promise<PrintResult>;
  printers?: () => Promise<{ printers: PrinterInfo[]; selected: string }>;
  setPrinter?: (name: string) => Promise<{ ok: boolean }>;
  savePdf?: (name: string) => Promise<{ ok: boolean; path?: string; canceled?: boolean }>;
};

/** Windows ilovasida ishlayaptimi (desktop/preload.js ko'prigi bor). */
export function desktop(): DesktopBridge | null {
  if (typeof window === "undefined") return null;
  return (window as unknown as { aptekaDesktop?: DesktopBridge }).aptekaDesktop ?? null;
}

const REASONS: Record<string, string> = {
  "no-printer": "Chek printeri topilmadi. Sozlamalar → Kassa → «Chek printeri» da printerni tanlang",
  forbidden: "Chop etishga ruxsat yoʻq",
};

/**
 * Sahifani (chek/hisobotni) chop etish.
 * Windows ilovasida — so'rov oynasisiz tanlangan chek printeriga (PDF/XPS kabi «faylga saqlovchi» printerlarga
 * hech qachon yubormaydi — chek kompyuterga fayl bo'lib saqlanmaydi). Xato bo'lsa — sababi qaytadi.
 * Brauzerda — oddiy window.print() (Kassa.bat dagi --kiosk-printing bilan u ham so'rovsiz chiqadi).
 */
export async function printPage(): Promise<PrintResult> {
  const d = desktop();
  if (!d) {
    window.print();
    return { ok: true };
  }
  try {
    return await d.print();
  } catch {
    return { ok: false, reason: "error" };
  }
}

export function printError(r: PrintResult): string | null {
  if (r.ok) return null;
  return REASONS[r.reason ?? ""] ?? `Chek chop etilmadi${r.reason ? `: ${r.reason}` : ""}`;
}

/**
 * Chekni PDF qilib saqlash — faqat foydalanuvchi o'zi bosganda (qayerga saqlashni o'zi tanlaydi).
 * Brauzerda chop etish oynasi ochiladi: u yerda «PDF sifatida saqlash» tanlanadi.
 */
export async function savePdf(name: string): Promise<boolean> {
  const d = desktop();
  if (d?.savePdf) {
    try {
      const r = await d.savePdf(name);
      if (!r.ok && !r.canceled) window.alert("PDF saqlanmadi. Boshqa jildni tanlang.");
      return r.ok;
    } catch {
      window.alert("PDF saqlanmadi. Fayl ochiq bo‘lsa, uni yoping va qayta urining.");
      return false;
    }
  }
  window.print();
  return true;
}
