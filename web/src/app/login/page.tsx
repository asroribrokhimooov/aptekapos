"use client";

import Image from "next/image";
import { Download, KeyRound, ShieldCheck, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { api, auth, lastLogin, type LastLogin, type User } from "@/lib/api";
import { finishSignIn } from "@/lib/signin";
import { telegramConfig, telegramSignIn, type TgConfig, type TokenOut } from "@/lib/telegram";
import { Button, ErrorNote, Field, Input, Segmented } from "@/components/ui";
import { TelegramIcon } from "@/components/telegram-icon";

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"password" | "pin">("password");
  const lastRaw = useSyncExternalStore(
    () => () => {},
    () => lastLogin.raw(),
    () => null,
  );
  const last = useMemo(() => lastLogin.parse(lastRaw), [lastRaw]);
  const [typed, setUsername] = useState<string | null>(null);
  const username = typed ?? (last && last.method !== "telegram" ? last.username : "");
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tg, setTg] = useState<TgConfig | null>(null);
  const [tgBusy, setTgBusy] = useState(false);
  const [resetOn, setResetOn] = useState(false);
  const [remember, setRemember] = useState(true);

  useEffect(() => {
    telegramConfig().then(setTg, () => setTg(null));
    api.get<{ enabled: boolean }>("/api/auth/reset/config").then(
      (r) => setResetOn(r.enabled),
      () => setResetOn(false),
    );
    // Token hali amal qilsa — kirish sahifasini ko'rsatmay, to'g'ri panelga
    if (auth.get())
      api.get<User>("/api/auth/me").then(
        (u) => router.replace(u.setupRequired ? "/login/setup/" : u.role === "cashier" ? "/pos" : "/"),
        () => {},
      );
  }, [router]);

  const done = (r: TokenOut, method: LastLogin["method"]) => router.replace(finishSignIn(r, method));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "pin") done(await api.post<TokenOut>("/api/auth/pin", { username: username.trim(), pin }), "pin");
      else done(await api.post<TokenOut>("/api/auth/login", { username: username.trim(), password, remember }), "password");
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
      if (mode === "pin") setPin("");
    }
  };

  const viaTelegram = async () => {
    setTgBusy(true);
    setError(null);
    try {
      const r = await telegramSignIn("login");
      if (r) done(r, "telegram");
    } catch (err) {
      setError((err as Error).message);
      setTgBusy(false);
    }
  };

  const press = (d: string) => setPin((p) => (d === "⌫" ? p.slice(0, -1) : p.length < 8 ? p + d : p));

  return (
    <main className="login-bg relative grid min-h-dvh place-items-center overflow-hidden px-4 py-8">
      <div className="grid w-full max-w-4xl overflow-hidden rounded-[32px] neu-lg animate-rise md:grid-cols-[1.05fr_1fr]">
        <aside className="relative hidden flex-col justify-between overflow-hidden bg-brass p-9 text-white md:flex dark:text-[#0f1f1d]">
          <div className="login-orb" aria-hidden />
          <div className="relative">
            <div className="flex items-center gap-3">
              <span className="grid size-12 place-items-center rounded-2xl bg-white/90 shadow-sm">
                <Image src="/logo.png" alt="" width={36} height={36} priority className="size-9 object-contain" />
              </span>
              <span className="text-display text-[24px]">Ubox POS</span>
            </div>
            <h2 className="text-display mt-10 text-[34px] leading-[1.08]">Kassa, ombor va buxgalteriya — bitta joyda</h2>
            <p className="mt-4 max-w-sm text-[15px] opacity-85">Har bir sotuv, kirim va xarajat buxgalteriyaga oʻzi yoziladi. Hisobotlar buxgaltersiz tayyor turadi.</p>
          </div>
          <ul className="relative mt-10 space-y-3 text-[14px]">
            <li className="flex items-center gap-3">
              <Sparkles className="size-4 shrink-0 opacity-90" /> Avtomatik provodka, balans va 2-shakl
            </li>
            <li className="flex items-center gap-3">
              <TelegramIcon className="size-4 shrink-0 opacity-90" /> Hisobotlar Telegram botda — PDF va Excel
            </li>
            <li className="flex items-center gap-3">
              <ShieldCheck className="size-4 shrink-0 opacity-90" /> Kamomad va qarzlar nazorati
            </li>
          </ul>
        </aside>

        <form onSubmit={submit} className="bg-raised p-7 sm:p-9">
          <div className="flex items-center gap-3 md:hidden">
            <Image src="/logo.png" alt="" width={44} height={44} priority className="size-11 object-contain" />
            <span className="text-display text-[22px]">Ubox POS</span>
          </div>
          <h1 className="text-title mt-6 text-[24px] md:mt-0">{last ? `Qaytganingiz bilan, ${last.name.split(" ")[0]}` : "Xush kelibsiz"}</h1>
          <p className="mt-1 text-[14px] text-muted">{last?.method === "telegram" && tg?.enabled ? "Telegram orqali bir bosishda davom eting" : "Veterinariya aptekasi boshqaruviga kiring"}</p>

          {tg?.enabled && (
            <>
              <button type="button" onClick={viaTelegram} disabled={tgBusy} className="tg-button mt-6 flex h-12 w-full cursor-pointer items-center justify-center gap-2.5 rounded-full text-[15px] font-medium text-white disabled:opacity-60">
                <TelegramIcon className={tgBusy ? "size-5 animate-pulse" : "size-5"} />
                {tgBusy ? "Telegram'da tasdiqlang…" : last?.method === "telegram" ? `${last.name} sifatida davom etish` : "Telegram orqali kirish"}
              </button>
              <p className="mt-2 text-center text-[12px] text-muted">{last ? "Telegram ilovangizga «Kirishga ruxsat berasizmi?» soʻrovi keladi" : "Birinchi marta? Telegram orqali kiring — keyin oʻzingizga login va parol yaratasiz"}</p>
              <div className="my-5 flex items-center gap-3 text-[12px] text-muted">
                <span className="h-px flex-1 bg-line" /> yoki <span className="h-px flex-1 bg-line" />
              </div>
            </>
          )}

          <Segmented
            className={tg?.enabled ? "" : "mt-6"}
            label="Kirish usuli"
            value={mode}
            onChange={(v) => {
              setMode(v);
              setError(null);
            }}
            options={[
              { value: "password", label: "Login va parol" },
              { value: "pin", label: "Kassir PIN" },
            ]}
          />
          <div key={mode} className="mt-5 flex flex-col gap-4 animate-fade">
            {mode === "password" ? (
              <>
                <Field label="Login">
                  <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus={!username} required />
                </Field>
                <Field label="Parol">
                  <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" autoFocus={!!username} required />
                </Field>
                <div className="-mt-1 flex flex-wrap items-center justify-between gap-2">
                  <label className="flex min-h-10 cursor-pointer items-center gap-2.5 text-[13px] text-muted select-none">
                    <input type="checkbox" className="size-5 accent-[var(--brass)]" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                    Shu qurilmada eslab qolish (30 kun)
                  </label>
                  {resetOn && (
                    <Link href="/login/reset/" className="text-[13px] text-brass underline-offset-4 hover:underline">
                      Parolni unutdingizmi?
                    </Link>
                  )}
                </div>
              </>
            ) : (
              <>
                <Field label="Login">
                  <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus={!username} required />
                </Field>
                <Input
                  type="password"
                  inputMode="numeric"
                  autoFocus={!!username}
                  value={pin}
                  onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 8))}
                  className="text-price h-14 text-center text-[24px] tracking-[0.4em]"
                  aria-label="PIN kod"
                  placeholder="••••"
                />
                <div className="grid grid-cols-3 gap-2">
                  {["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "⌫"].map((d, i) =>
                    d ? (
                      <button key={i} type="button" onClick={() => press(d)} className="neu-press text-price h-14 cursor-pointer rounded-2xl text-[20px] font-medium">
                        {d}
                      </button>
                    ) : (
                      <span key={i} />
                    ),
                  )}
                </div>
              </>
            )}
            <ErrorNote message={error} />
            <Button type="submit" busy={busy} disabled={mode === "pin" && (pin.length < 4 || !username.trim())} className="mt-1 h-12 w-full">
              {!busy && <KeyRound />}
              {busy ? "Tekshirilmoqda…" : "Kirish"}
            </Button>
          </div>
          <Link href="/download" className="mt-6 flex items-center justify-center gap-1.5 text-[13px] text-muted underline-offset-4 transition-colors hover:text-ink hover:underline">
            <Download className="size-3.5" /> Windows ilovasini yuklab olish
          </Link>
        </form>
      </div>
    </main>
  );
}
