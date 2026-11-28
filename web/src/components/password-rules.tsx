"use client";

import { Check, X } from "lucide-react";
import { cn } from "@/lib/utils";

/** Backend bilan bir xil talablar (app/config.py WEAK_PASSWORDS va MIN_PASSWORD = 8). */
const COMMON = ["apteka-admin", "admin", "password", "12345678", "123456789", "1234567890", "qwerty123", "parol123", "11111111", "00000000", "admin123", "apteka123"];

export function passwordProblem(password: string, login = ""): string | null {
  if (password.length < 8) return "Kamida 8 belgi";
  if (COMMON.includes(password.toLowerCase())) return "Juda oddiy parol";
  if (login && password.toLowerCase() === login.toLowerCase()) return "Login bilan bir xil boʻlmasin";
  return null;
}

/** Parol talablari — yozilayotganda har biri ✓ / ✗ bilan ko'rinadi. */
export function PasswordRules({ password, login = "" }: { password: string; login?: string }) {
  const rules = [
    { ok: password.length >= 8, text: "Kamida 8 belgi" },
    { ok: /\d/.test(password) && /[A-Za-zА-Яа-яЎўҚқҒғҲҳ]/.test(password), text: "Harf va raqam aralash (tavsiya)" },
    { ok: password.length > 0 && password.toLowerCase() !== login.toLowerCase() && !COMMON.includes(password.toLowerCase()), text: "Oddiy emas va logindan farqli" },
  ];
  return (
    <ul className="-mt-2 flex flex-col gap-1 text-[12.5px]" aria-live="polite">
      {rules.map((r) => (
        <li key={r.text} className={cn("flex items-center gap-1.5 transition-colors", r.ok ? "text-ok" : "text-muted")}>
          {r.ok ? <Check className="size-3.5" /> : <X className="size-3.5 opacity-60" />} {r.text}
        </li>
      ))}
    </ul>
  );
}
