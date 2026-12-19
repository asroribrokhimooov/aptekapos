"use client";

import { auth, lastLogin, weakFlag, type LastLogin } from "@/lib/api";
import type { TokenOut } from "@/lib/telegram";

/** Kirish tugadi: tokenni saqlaydi va qayerga o'tishni aytadi.
 * Telegram orqali birinchi kirganda (login/parol hali yaratilmagan) — avval /login/setup/, panel keyin ochiladi. */
export function finishSignIn(r: TokenOut, method: LastLogin["method"], remember = false): string {
  auth.set(r.accessToken, remember);
  weakFlag.set(Boolean(r.weakPassword));
  lastLogin.set({ username: r.user.username, name: r.user.fullName || r.user.username, method });
  if (r.setupRequired) return "/login/setup/";
  return r.user.role === "cashier" ? "/pos" : "/";
}
