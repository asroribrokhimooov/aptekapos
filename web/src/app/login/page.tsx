"use client";

import Image from "next/image";
import { Download, Eye, EyeOff, ArrowRight } from "lucide-react";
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
  const [tgFailed, setTgFailed] = useState(false);
  const [tgBusy, setTgBusy] = useState(false);
  const [resetOn, setResetOn] = useState(false);
  const [remember, setRemember] = useState(false);
  const [show, setShow] = useState(false);

  useEffect(() => {
    telegramConfig().then(setTg, () => setTgFailed(true));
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

  const done = (r: TokenOut, method: LastLogin["method"]) => router.replace(finishSignIn(r, method, method !== "pin" && remember));

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || tgBusy) return;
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
      const r = await telegramSignIn("login", "/", remember);
      if (r) done(r, "telegram");
    } catch (err) {
      setError((err as Error).message);
      setTgBusy(false);
    }
  };

  const press = (d: string) => setPin((p) => (d === "⌫" ? p.slice(0, -1) : p.length < 8 ? p + d : p));

  return (
    <main className="login-bg relative grid min-h-dvh place-items-center overflow-hidden px-4 py-8">
      <div className="grid w-full max-w-[940px] overflow-hidden rounded-[22px] neu-lg animate-rise md:grid-cols-[.92fr_1.08fr]">
        <aside className="login-cover relative hidden flex-col justify-between gap-7 overflow-hidden p-10 md:flex">
          <div className="flex items-center gap-3">
            <Image src="/logo.png" alt="" width={44} height={44} priority className="size-11 rounded-xl bg-white p-1.5" />
            <span className="text-display text-[24px]" translate="no">Ubox POS</span>
          </div>
          <svg viewBox="0 0 360 224" aria-hidden="true" className="mx-auto w-full max-w-[340px]" fill="none">
            <circle cx="182" cy="112" r="105" fill="#fff" opacity=".055"/>
            <circle cx="182" cy="112" r="89" stroke="#A3CBFF" strokeOpacity=".32" strokeDasharray="3 6"/>
            <ellipse cx="182" cy="196" rx="142" ry="11" fill="#06163D" opacity=".35"/>
            <path d="M36 89h14m-7-7v14m234-54h14m-7-7v14M72 35h8m-4-4v8" stroke="#99CCFF" strokeWidth="5" strokeLinecap="round"/>
            <path d="M146 62V46q0-11 11-11h46q11 0 11 11v16" stroke="#C4EBFF" strokeWidth="12"/>
            <rect x="80" y="58" width="202" height="135" rx="22" fill="#78B7F5"/>
            <rect x="80" y="54" width="193" height="132" rx="20" fill="#F1F8FF"/>
            <path d="M106 54v132m141-132v132" stroke="#D6E9FF" strokeWidth="8"/>
            <circle cx="177" cy="119" r="49" fill="#2161CD"/>
            <g fill="#F1F8FF">
              <ellipse cx="151" cy="112" rx="6" ry="9" transform="rotate(-25 151 112)"/>
              <ellipse cx="167" cy="100" rx="7" ry="10" transform="rotate(-10 167 100)"/>
              <ellipse cx="187" cy="100" rx="7" ry="10" transform="rotate(10 187 100)"/>
              <ellipse cx="203" cy="112" rx="6" ry="9" transform="rotate(25 203 112)"/>
              <path d="M156 137c0-8 13-23 21-23s21 15 21 23c0 14-14 6-21 6s-21 8-21-6"/>
            </g>
            <path d="M47 138q0-8 10-12v-10h28v10q11 4 11 12v49q0 10-10 10H57q-10 0-10-10z" fill="#7CE3D4"/>
            <rect x="52" y="107" width="38" height="14" rx="4" fill="#0B285C"/>
            <path d="M47 144h49v35H47z" fill="white"/>
            <path d="M71 152v19m-10-10h20" stroke="#158671" strokeWidth="6"/>
            <g transform="rotate(-39 275 170)">
              <rect x="231" y="151" width="90" height="38" rx="19" fill="#FFD78C"/>
              <path d="M276 151h26a19 19 0 0 1 0 38h-26z" fill="#FFF9E8"/>
              <path d="M247 160h19" stroke="#FFF9E8" strokeLinecap="round" strokeWidth="5"/>
            </g>
          </svg>
          <div>
            <p className="text-display text-[30px] leading-tight">Veterinariya aptekasi</p>
            <p className="mt-3 text-[15px] leading-relaxed text-blue-100">Sotuv, ombor qoldigʻi va moliyaviy hisobotlarni bitta joydan boshqaring.</p>
          </div>
        </aside>

        <form onSubmit={submit} className="flex min-w-0 flex-col justify-center bg-raised p-6 sm:p-10 lg:p-12">
          <div className="flex items-center gap-3 md:hidden">
            <Image src="/logo.png" alt="" width={44} height={44} priority className="size-11 object-contain" />
            <span className="text-display text-[22px]">Ubox POS</span>
          </div>
          <h1 className="text-display mt-6 text-[32px] md:mt-0">{last ? `Salom, ${last.name.split(" ")[0]}` : "Tizimga kirish"}</h1>
          <p className="mt-1 text-[14px] text-muted">{last?.method === "telegram" && tg?.enabled ? "Telegram orqali bir bosishda davom eting" : "Kirish usulini tanlang va hisobingizga kiring."}</p>

          <div className="my-5">
            {tg?.enabled ? (
              <>
                <button type="button" onClick={viaTelegram} disabled={tgBusy || busy} className="tg-button flex h-12 w-full cursor-pointer items-center justify-center gap-2.5 rounded-full text-[16px] font-semibold text-white disabled:opacity-60">
                  <TelegramIcon className={tgBusy ? "size-5 animate-pulse" : "size-5"} />
                  {tgBusy ? "Telegramda tasdiqlang…" : "Telegram orqali kirish"}
                </button>
                <p className="mt-3 text-center text-[13px] leading-5 text-muted">Birinchi kirishda Telegram ID tasdiqlangach, shaxsiy parol yaratasiz.</p>
                <div className="mt-4 flex items-center gap-3 text-[13px] text-muted">
                  <span className="h-px flex-1 bg-line" /> yoki <span className="h-px flex-1 bg-line" />
                </div>
              </>
            ) : tgFailed ? (
              <button type="button" className="w-full rounded-2xl bg-sunken p-3 text-sm text-brass" onClick={() => telegramConfig().then((c) => { setTg(c); setTgFailed(false); }, () => setError("Serverga ulanib boʻlmadi"))}>
                Telegram holatini qayta tekshirish
              </button>
            ) : tg ? (
              <details className="rounded-2xl bg-sunken px-4 py-3 text-[14px]">
                <summary className="cursor-pointer font-semibold text-brass">Telegram orqali kirish</summary>
                <p className="mt-2 text-muted">Hali ulanmagan. Apteka egasi Sozlamalar → Telegram orqali kirish bo‘limida ulashi mumkin.</p>
              </details>
            ) : <p role="status" className="text-sm text-muted">Kirish usullari yuklanmoqda…</p>}
          </div>

          <Segmented
            label="Kirish usuli"
            value={mode}
            onChange={(v) => {
              if (busy || tgBusy) return;
              setMode(v);
              setShow(false);
              setPin("");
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
                  <Input name="username" spellCheck={false} placeholder="Loginni kiriting…" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus={!username} required />
                </Field>
                <div>
                  <label htmlFor="password" className="mb-1.5 block text-[13px] font-medium">Parol</label>
                  <div className="relative">
                    <Input id="password" name="password" type={show ? "text" : "password"} value={password} placeholder="Parolni kiriting…" className="pr-12"
                      onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" autoFocus={!!username} required />
                    <button type="button" className="absolute inset-y-0 right-1 grid w-11 cursor-pointer place-items-center rounded-lg text-muted hover:text-brass" aria-label={show ? "Parolni yashirish" : "Parolni koʻrsatish"} onClick={() => setShow(!show)}>
                      {show ? <EyeOff className="size-5"/> : <Eye className="size-5"/>}
                    </button>
                  </div>
                </div>
                <div className="-mt-1 flex flex-wrap items-center justify-between gap-2">
                  <label className="flex min-h-10 cursor-pointer items-center gap-2.5 text-[13px] text-muted select-none">
                    <input type="checkbox" className="size-5 accent-[var(--brass)]" checked={remember} onChange={(e) => setRemember(e.target.checked)} />
                    Bu qurilmada eslab qolish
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
                  <Input name="username" spellCheck={false} placeholder="Loginni kiriting…" value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus={!username} required />
                </Field>
                <Input
                  type="password"
                  inputMode="numeric" name="pin" autoComplete="off" required minLength={4} maxLength={8}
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
                      <button key={i} type="button" aria-label={d === "⌫" ? "Oxirgi raqamni oʻchirish" : d} onClick={() => press(d)} className="neu-press text-price h-14 cursor-pointer rounded-2xl text-[20px] font-medium">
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
            <Button type="submit" busy={busy} disabled={tgBusy} className="mt-1 h-12 w-full rounded-full text-[16px]">
              {busy ? "Tekshirilmoqda…" : "Kirish"}
              {!busy && <ArrowRight />}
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
