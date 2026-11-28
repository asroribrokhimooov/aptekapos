"use client";

import { api, type User } from "@/lib/api";
import { desktop } from "@/lib/print";

/** Telegram orqali kirish (yangi «Log in with Telegram», OpenID Connect).
 *
 * Brauzerda: Telegram sahifasiga o'tiladi → Telegram ilovasida «Ruxsat berasizmi?» → /login/telegram/ ga qaytiladi.
 * Windows ilovasida: Telegram ilova ichidagi alohida oynada ochiladi va qaytish manzilini ilovaning o'zi ushlaydi.
 */

export type TgConfig = { enabled: boolean; clientId: string; redirectUri: string };
export type TokenOut = { accessToken: string; user: User; weakPassword?: boolean; setupRequired?: boolean };
type Start = { url: string; state: string; redirectUri: string };
type Mode = "login" | "link";

const STATE_KEY = "aptekapos-tg";

export const telegramConfig = () => api.get<TgConfig>("/api/auth/telegram/config");

const startPath = (mode: Mode) => (mode === "link" ? "/api/auth/telegram/link/start" : "/api/auth/telegram/start");

/** Tugallash: kod va state serverga — kirishda token, biriktirishda yangilangan foydalanuvchi qaytadi. */
export async function finishTelegram(code: string, state: string) {
  return api.post<TokenOut & { linked?: boolean }>("/api/auth/telegram/finish", { code, state });
}

function parseCallback(url: string): { code: string; state: string } {
  const q = new URL(url).searchParams;
  const error = q.get("error");
  if (error) throw new Error(error === "access_denied" ? "Telegram'da kirish rad etildi" : `Telegram: ${q.get("error_description") || error}`);
  const code = q.get("code");
  const state = q.get("state");
  if (!code || !state) throw new Error("Telegram javobi toʻliq emas — qayta urinib koʻring");
  return { code, state };
}

/**
 * Windows ilovasida natija shu yerning o'zida qaytadi. Brauzerda sahifa Telegram'ga o'tadi (natija /login/telegram/ da),
 * shuning uchun `null` qaytadi.
 */
export async function telegramSignIn(mode: Mode, back = "/"): Promise<(TokenOut & { linked?: boolean }) | null> {
  const bridge = desktop();
  if (bridge?.telegramLogin) {
    const s = await api.post<Start>(startPath(mode), {});
    const r = await bridge.telegramLogin(s.url, s.redirectUri);
    if (!r.ok || !r.url) throw new Error(r.reason === "closed" ? "Telegram oynasi yopildi" : r.reason || "Telegram orqali kirib boʻlmadi");
    const { code, state } = parseCallback(r.url);
    return finishTelegram(code, state);
  }
  const s = await api.post<Start>(startPath(mode), { redirectUri: `${window.location.origin}/login/telegram/` });
  try {
    sessionStorage.setItem(STATE_KEY, JSON.stringify({ state: s.state, mode, back }));
  } catch {}
  window.location.assign(s.url);
  return null;
}

/** /login/telegram/ sahifasi: Telegram'dan qaytgan manzilni yakunlaydi. */
export async function completeRedirect(): Promise<{ result: TokenOut & { linked?: boolean }; mode: Mode; back: string }> {
  let saved: { state?: string; mode?: Mode; back?: string } = {};
  try {
    saved = JSON.parse(sessionStorage.getItem(STATE_KEY) || "{}");
    sessionStorage.removeItem(STATE_KEY);
  } catch {}
  const { code, state } = parseCallback(window.location.href);
  if (saved.state && saved.state !== state) throw new Error("Kirish soʻrovi mos kelmadi — qayta urinib koʻring");
  const result = await finishTelegram(code, state);
  return { result, mode: saved.mode === "link" ? "link" : "login", back: saved.back || "/" };
}
