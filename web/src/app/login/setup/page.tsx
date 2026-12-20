"use client";

import { CheckCircle2, KeyRound, LogOut } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, auth, type User } from "@/lib/api";
import { finishSignIn } from "@/lib/signin";
import type { TokenOut } from "@/lib/telegram";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { TelegramIcon } from "@/components/telegram-icon";
import { PasswordRules, passwordProblem } from "@/components/password-rules";

const LOGIN_RE = /^[A-Za-z0-9_.-]{3,60}$/;

/** Telegram orqali birinchi kirgandan keyin: panel ochilishidan oldin o'z login va parolini yaratadi. */
export default function SetupCredentials() {
  const router = useRouter();
  const [me, setMe] = useState<User | null>(null);
  const [username, setUsername] = useState<string | null>(null);
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!auth.get()) {
      router.replace("/login");
      return;
    }
    api.get<User>("/api/auth/me").then(
      (u) => (u.setupRequired ? setMe(u) : router.replace(u.role === "cashier" ? "/pos" : "/")),
      (e: Error) => setError(e.message),
    );
  }, [router]);

  const login = username ?? me?.username ?? "";
  const loginBad = login.length > 0 && !LOGIN_RE.test(login);
  const problem = passwordProblem(password, login);
  const mismatch = repeat.length > 0 && repeat !== password;
  const ready = LOGIN_RE.test(login) && !problem && repeat === password;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ready || busy || !me) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<TokenOut>("/api/auth/setup", { username: login.trim(), password });
      router.replace(finishSignIn(r, "telegram", sessionStorage.getItem("aptekapos-setup-remember") === "1"));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  };

  const leave = () => {
    sessionStorage.removeItem("aptekapos-setup-remember");
    auth.clear();
    router.replace("/login");
  };

  return (
    <main className="login-bg grid min-h-dvh place-items-center px-4 py-8">
      <form onSubmit={submit} className="neu-lg w-full max-w-md animate-rise rounded-[28px] bg-raised p-7 sm:p-9">
        <div className="flex items-center gap-3">
          <span className="tg-button grid size-11 shrink-0 place-items-center rounded-full text-white">
            <TelegramIcon className="size-5" />
          </span>
          <p className="flex items-center gap-1.5 text-[13px] text-ok">
            <CheckCircle2 className="size-4" /> Telegram tasdiqlandi
          </p>
        </div>
        <h1 className="text-display mt-6 text-[30px]">{me ? `Salom, ${(me.fullName || me.username).split(" ")[0]}!` : "Salom!"}</h1>
        <p className="mt-3 text-[15px] leading-relaxed text-muted">Loginni tekshiring va shaxsiy parol yarating. Keyingi safar Telegram yoki shu parol bilan kirasiz. Parolni Sozlamalar → Profil orqali oʻzgartirasiz.</p>

        <div className="mt-7 flex flex-col gap-5">
          <Field label="Login" hint="Lotin harflari, raqam, nuqta, chiziqcha — kamida 3 belgi" error={loginBad ? "Faqat lotin harflari, raqam va . _ - belgilari" : null}>
            <Input value={login} onChange={(e) => setUsername(e.target.value.replace(/\s/g, ""))} autoComplete="username" autoCapitalize="none" spellCheck={false} required disabled={!me} />
          </Field>
          <Field label="Yangi parol">
            <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" required disabled={!me} />
          </Field>
          <PasswordRules password={password} login={login} />
          <Field label="Parolni takrorlang" error={mismatch ? "Parollar mos emas" : null}>
            <Input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" required disabled={!me} />
          </Field>
          <ErrorNote message={error} />
          <Button type="submit" busy={busy} disabled={!ready || !me} className="h-12 w-full rounded-full">
            {!busy && <KeyRound />}
            {busy ? "Saqlanmoqda…" : "Saqlash va davom etish"}
          </Button>
          {error && !me ? (
            <Link href="/login" className="text-center text-[13px] text-muted underline-offset-4 hover:underline">
              Kirish sahifasiga qaytish
            </Link>
          ) : (
            <button type="button" onClick={leave} className="flex cursor-pointer items-center justify-center gap-1.5 text-[13px] text-muted transition-colors hover:text-ink">
              <LogOut className="size-3.5" /> Bekor qilish va chiqish
            </button>
          )}
        </div>
      </form>
    </main>
  );
}
