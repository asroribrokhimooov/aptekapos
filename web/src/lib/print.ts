"use client";

type DesktopBridge = { print: () => Promise<{ ok: boolean; reason?: string }> };

/** Windows ilovasida ishlayaptimi (desktop/preload.js ko'prigi bor). */
export function desktop(): DesktopBridge | null {
  if (typeof window === "undefined") return null;
  return (window as unknown as { aptekaDesktop?: DesktopBridge }).aptekaDesktop ?? null;
}

/**
 * Sahifani (chek/hisobotni) chop etish.
 * Windows ilovasida — so'rov oynasisiz asosiy (default) printerga; printer topilmasa ilova o'zi tanlash oynasini ochadi.
 * Brauzerda — oddiy window.print() (Kassa.bat dagi --kiosk-printing bilan u ham so'rovsiz chiqadi).
 */
export function printPage() {
  const d = desktop();
  if (d) void d.print();
  else window.print();
}
