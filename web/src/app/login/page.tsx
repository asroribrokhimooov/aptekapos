"use client";

import Image from "next/image";
import { Download } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { api, auth, type User } from "@/lib/api";
import { Button, ErrorNote, Field, Input, Segmented } from "@/components/ui";

type TokenOut = { accessToken: string; user: User };

export default function LoginPage() {
  const router = useRouter();
  const [mode, setMode] = useState<"password" | "pin">("password");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const done = ({ accessToken, user }: TokenOut) => {
    auth.set(accessToken);
    router.replace(user.role === "cashier" ? "/pos" : "/");
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      done(mode === "pin" ? await api.post<TokenOut>("/api/auth/pin", { pin }) : await api.post<TokenOut>("/api/auth/login", { username: username.trim(), password }));
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
      if (mode === "pin") setPin("");
    }
  };

  const press = (d: string) => setPin((p) => (d === "⌫" ? p.slice(0, -1) : p.length < 8 ? p + d : p));

  return (
    <main className="grid min-h-dvh place-items-center px-4 py-8">
      <form onSubmit={submit} className="neu w-full max-w-sm rounded-[28px] p-7">
        <Image src="/logo.png" alt="" width={64} height={64} priority className="mx-auto mb-2 size-16 object-contain" />
        <p className="text-display text-[24px] tracking-[-0.03em]">Ubox POS</p>
        <h1 className="text-title mt-5 text-[20px]">Veterinariya aptekasi</h1>
        <p className="mt-1 text-[14px] text-muted">Davom etish uchun kiring</p>
        <Segmented
          className="mt-5"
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
        <div className="mt-5 flex flex-col gap-4">
          {mode === "password" ? (
            <>
              <Field label="Login">
                <Input value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username" autoFocus required />
              </Field>
              <Field label="Parol">
                <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
              </Field>
            </>
          ) : (
            <>
              <Input
                type="password"
                inputMode="numeric"
                autoFocus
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
          <Button type="submit" busy={busy} disabled={mode === "pin" && pin.length < 4} className="mt-1 h-12 w-full">
            {busy ? "Tekshirilmoqda…" : "Kirish"}
          </Button>
        </div>
        <Link href="/download" className="mt-5 flex items-center justify-center gap-1.5 text-[13px] text-muted underline-offset-4 hover:underline">
          <Download className="size-3.5" /> Windows ilovasini yuklab olish
        </Link>
      </form>
    </main>
  );
}
