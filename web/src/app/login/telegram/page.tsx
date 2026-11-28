"use client";

import { Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { auth, lastLogin } from "@/lib/api";
import { completeRedirect } from "@/lib/telegram";
import { TelegramIcon } from "@/components/telegram-icon";

/** Telegram kirishni tasdiqlagach shu sahifaga qaytaradi (?code=…&state=…). */
export default function TelegramCallback() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const once = useRef(false);

  useEffect(() => {
    if (once.current) return;
    once.current = true;
    completeRedirect().then(
      ({ result, mode, back }) => {
        if (mode === "link") {
          router.replace(back.startsWith("/") ? back : "/settings");
          return;
        }
        auth.set(result.accessToken);
        lastLogin.set({ username: result.user.username, name: result.user.fullName || result.user.username, method: "telegram" });
        router.replace(result.user.role === "cashier" ? "/pos" : "/");
      },
      (e: Error) => setError(e.message),
    );
  }, [router]);

  return (
    <main className="login-bg grid min-h-dvh place-items-center px-4">
      <div className="neu-lg w-full max-w-sm animate-rise rounded-[28px] p-8 text-center">
        <span className="tg-button mx-auto grid size-14 place-items-center rounded-full text-white">
          <TelegramIcon className="size-7" />
        </span>
        {error ? (
          <>
            <h1 className="text-title mt-5 text-[20px]">Kirib boʻlmadi</h1>
            <p className="mt-2 text-[14px] text-sale">{error}</p>
            <Link href="/login" className="mt-6 inline-flex h-11 items-center rounded-full bg-ink px-6 text-[14px] font-medium text-inverse">
              Kirish sahifasiga qaytish
            </Link>
          </>
        ) : (
          <>
            <h1 className="text-title mt-5 text-[20px]">Telegram tasdiqlandi</h1>
            <p className="mt-2 flex items-center justify-center gap-2 text-[14px] text-muted">
              <Loader2 className="size-4 animate-spin" /> Kirilmoqda…
            </p>
          </>
        )}
      </div>
    </main>
  );
}
