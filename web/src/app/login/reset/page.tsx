"use client";

import { ArrowLeft, CheckCircle2, KeyRound, Loader2, RotateCcw, Send } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { finishSignIn } from "@/lib/signin";
import type { TokenOut } from "@/lib/telegram";
import { cn } from "@/lib/utils";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { TelegramIcon } from "@/components/telegram-icon";
import { PasswordRules, passwordProblem } from "@/components/password-rules";

type Start = { token: string; link: string; expiresIn: number };
type State = "waiting" | "sent" | "unlinked" | "expired";

/** Parolni tiklash: botni ochib Start bosiladi → bot 4 xonali kod va loginni yuboradi → kod + yangi parol. */
export default function ResetPassword() {
  const router = useRouter();
  const [req, setReq] = useState<Start | null>(null);
  const [state, setState] = useState<State>("waiting");
  const [tgId, setTgId] = useState<number | null>(null);
  const [opened, setOpened] = useState(false);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [left, setLeft] = useState(0);
  const [disabled, setDisabled] = useState(false);
  const once = useRef(false);

  const begin = useCallback(async () => {
    setError(null);
    setState("waiting");
    setOpened(false);
    setCode("");
    try {
      const r = await api.post<Start>("/api/auth/reset/start");
      setReq(r);
      setLeft(r.expiresIn);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    if (once.current) return;
    once.current = true;
    // Bot sozlanmagan bo'lsa — so'rov yubormay, tushunarli xabar
    api.get<{ enabled: boolean }>("/api/auth/reset/config").then(
      (c) => (c.enabled ? void begin() : setDisabled(true)),
      () => void begin(),
    );
  }, [begin]);

  // Bot kodni yuborganini bilish: har 2 soniyada (sahifa ochiq va kod hali kelmagan paytda)
  useEffect(() => {
    if (!req || state === "sent" || state === "expired") return;
    const t = window.setInterval(() => {
      api.post<{ state: State; telegramId?: number }>("/api/auth/reset/status", { token: req.token }).then(
        (r) => {
          setState(r.state);
          if (r.telegramId) setTgId(r.telegramId);
        },
        () => {},
      );
    }, 2000);
    return () => window.clearInterval(t);
  }, [req, state]);

  useEffect(() => {
    if (!req) return;
    const t = window.setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => window.clearInterval(t);
  }, [req]);
  const expired = state === "expired" || (req !== null && left === 0);

  const problem = passwordProblem(password);
  const ready = /^\d{4}$/.test(code) && !problem && repeat === password;

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!req || !ready) return;
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<TokenOut>("/api/auth/reset/finish", { token: req.token, code, password });
      router.replace(finishSignIn(r, "password"));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
      setCode("");
    }
  };

  const mmss = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;

  return (
    <main className="login-bg grid min-h-dvh place-items-center px-4 py-8">
      <form onSubmit={submit} className="neu-lg w-full max-w-md animate-rise rounded-[28px] bg-raised p-7 sm:p-9">
        <Link href="/login" className="inline-flex items-center gap-1.5 text-[13px] text-muted transition-colors hover:text-ink">
          <ArrowLeft className="size-3.5" /> Kirish sahifasi
        </Link>
        <h1 className="text-title mt-5 text-[23px]">Parolni tiklash</h1>
        <p className="mt-1.5 text-[14px] text-muted">Telegram botimiz sizga 4 xonali kod va loginingizni yuboradi. Kod faqat hisobingizga bogʻlangan Telegramga keladi.</p>
        {disabled && (
          <p className="mt-5 rounded-2xl bg-warn/10 px-4 py-3 text-[14px]">
            Parolni Telegram orqali tiklash bu aptekada yoqilmagan. Apteka egasiga murojaat qiling: u Xodimlar boʻlimida parolingizni yangilaydi.
          </p>
        )}

        <ol className={cn("mt-6 flex flex-col gap-3", disabled && "hidden")}>
          <Step n={1} done={opened || state !== "waiting"} title="Botni oching va «Start» ni bosing">
            {req && !expired && state !== "sent" && (
              <a href={req.link} target="_blank" rel="noopener noreferrer" onClick={() => setOpened(true)} className="tg-button mt-3 flex h-11 w-full items-center justify-center gap-2 rounded-full text-[14px] font-medium text-white">
                <TelegramIcon className="size-4" /> Telegram botni ochish
              </a>
            )}
          </Step>
          <Step n={2} done={state === "sent"} title="Botdan kelgan kodni kiriting">
            {state === "waiting" && req && !expired && (
              <p className="mt-2 flex items-center gap-2 text-[13px] text-muted">
                <Loader2 className="size-3.5 animate-spin" /> {opened ? "Botda «Start» bosilishini kutyapmiz…" : "Avval botni oching"} · {mmss}
              </p>
            )}
            {state === "unlinked" && (
              <p className="mt-2 text-[13px] text-sale">
                Bu Telegram akkaunt hech bir xodimga bogʻlanmagan{tgId ? ` (ID: ${tgId})` : ""}. Ega Xodimlar boʻlimida shu ID ni kiritsin yoki hisobingizga bogʻlangan Telegramdan qayta «Start» bosing.
              </p>
            )}
            {state === "sent" && !expired && (
              <div className="mt-3 flex flex-col gap-4 animate-fade">
                <p className="flex items-center gap-1.5 text-[13px] text-ok">
                  <Send className="size-3.5" /> Kod Telegramga yuborildi · {mmss}
                </p>
                <Field label="Kod (4 raqam)">
                  <Input
                    value={code}
                    onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 4))}
                    inputMode="numeric"
                    autoComplete="one-time-code"
                    autoFocus
                    placeholder="••••"
                    className="text-price h-14 text-center text-[26px] tracking-[0.6em]"
                  />
                </Field>
                <Field label="Yangi parol">
                  <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" />
                </Field>
                <PasswordRules password={password} />
                <Field label="Parolni takrorlang" error={repeat && repeat !== password ? "Parollar mos emas" : null}>
                  <Input type="password" value={repeat} onChange={(e) => setRepeat(e.target.value)} autoComplete="new-password" />
                </Field>
                <Button type="submit" busy={busy} disabled={!ready} className="h-12 w-full">
                  {!busy && <KeyRound />}
                  {busy ? "Saqlanmoqda…" : "Yangi parolni saqlash va kirish"}
                </Button>
              </div>
            )}
          </Step>
        </ol>

        <div className="mt-4 flex flex-col gap-3">
          <ErrorNote message={error} />
          {(expired || (error && state !== "sent")) && (
            <Button type="button" variant="soft" onClick={() => void begin()} className="h-11 w-full">
              <RotateCcw /> {expired ? "Muddat tugadi — qaytadan boshlash" : "Qaytadan urinish"}
            </Button>
          )}
        </div>
      </form>
    </main>
  );
}

function Step({ n, done, title, children }: { n: number; done: boolean; title: string; children?: React.ReactNode }) {
  return (
    <li className="neu-inset rounded-2xl px-4 py-3.5">
      <p className="flex items-center gap-2.5 text-[14px] font-medium">
        <span className={cn("grid size-6 shrink-0 place-items-center rounded-full text-[12px] transition-colors", done ? "bg-ok text-white" : "bg-sunken text-muted")}>{done ? <CheckCircle2 className="size-4" /> : n}</span>
        {title}
      </p>
      {children}
    </li>
  );
}
