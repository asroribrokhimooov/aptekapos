"use client";

import { Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Banknote,
  Bell,
  Building2,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  CreditCard,
  DatabaseBackup,
  Download,
  Landmark,
  MonitorDown,
  Package,
  Printer,
  ReceiptText,
  Save,
  ScanBarcode,
  Scale,
  Search,
  Send,
  ShoppingCart,
  Upload,
  UserRound,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { api, auth, download, REGIME_LABELS, weakFlag, type Settings, type TaxRegime, type User } from "@/lib/api";
import { desktop, printError, printPage, type PrinterInfo } from "@/lib/print";
import { roleLabel, useSession } from "@/lib/session";
import { cn, formatDateTime, formatNumber } from "@/lib/utils";
import { quoteAcquiring } from "@/components/acquiring";
import { useData } from "@/lib/use-data";
import { productSorts, productViews } from "@/lib/product-layout";
import { PrintArea } from "@/components/receipt";
import { PharmaVatWarning } from "@/components/tax-notes";
import { TelegramIcon } from "@/components/telegram-icon";
import { telegramConfig, telegramSignIn, type TgConfig } from "@/lib/telegram";
import { Badge, Button, buttonStyles, Card, Confirm, ErrorNote, Field, Input, Loading, MoneyInput, Segmented, Select, Textarea, Toggle, useToast } from "@/components/ui";

type Group = keyof Settings;

export default function SettingsPage() {
  return (
    <Suspense fallback={<Loading />}>
      <SettingsShell />
    </Suspense>
  );
}

type NavItem = { key: string; label: string; hint: string; icon: LucideIcon; color: string; owner?: boolean; detail?: (s: Settings | null | undefined) => string };
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Shaxsiy", items: [{ key: "profile", label: "Profil va xavfsizlik", hint: "Ism, login, parol, PIN, sessiyalar", icon: UserRound, color: "#8e8e93" }] },
  {
    group: "Apteka",
    items: [
      { key: "pharmacy", label: "Rekvizitlar", hint: "Nomi, STIR, manzil, chek matni", icon: Building2, color: "#0a84ff", owner: true },
      { key: "tax", label: "Soliq rejimi", hint: "Aylanma, QQS, stavkalar", icon: Landmark, color: "#30a14e", owner: true, detail: (s) => (s ? (s.tax.regime === "turnover" ? "Aylanma" : s.tax.regime === "vat" ? "QQS" : "Soddalashtirilgan QQS") : "") },
      { key: "acquiring", label: "Karta va Click/Payme", hint: "Ekvayring komissiyasi", icon: CreditCard, color: "#ff9f0a", owner: true },
      { key: "stock", label: "Ombor va nasiya", hint: "Ustama, yaxlitlash, qarz limiti", icon: Package, color: "#a2845e", owner: true },
    ],
  },
  {
    group: "Kassa",
    items: [
      { key: "pos", label: "Kassa", hint: "Chegirma, qaytarish, chek", icon: ShoppingCart, color: "#00a5a0", owner: true },
      { key: "devices", label: "Qurilmalar", hint: "Printer, skaner, terminal, pul qutisi", icon: Printer, color: "#5e5ce6", owner: true },
      { key: "fiscal", label: "Fiskal apparat", hint: "ERA (PAX A930), ixtiyoriy", icon: ReceiptText, color: "#ff375f", owner: true, detail: (s) => (s ? (s.fiscal.mode === "off" ? "Oʻchiq" : s.fiscal.mode === "api" ? "ERA·API" : "Qoʻlda") : "") },
    ],
  },
  {
    group: "Aloqa",
    items: [
      { key: "notify", label: "Telegram bot va hisobotlar", hint: "Kunlik, haftalik, ogohlantirishlar", icon: Bell, color: "#ff453a", owner: true },
      { key: "telegram", label: "Telegram orqali kirish", hint: "OpenID Client ID", icon: Send, color: "#2aabee", owner: true },
    ],
  },
  { group: "Tizim", items: [{ key: "backup", label: "Zaxira va tiklash", hint: "Yuklab olish, qayta tiklash", icon: DatabaseBackup, color: "#636366", owner: true }] },
];

function SettingsShell() {
  const { me, settings, can, reload } = useSession();
  const owner = can("settings-write");
  const router = useRouter();
  const params = useSearchParams();
  const [q, setQ] = useState("");
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((i) => (!i.owner || owner) && (i.key !== "telegram" || settings?.telegram)) })).filter((g) => g.items.length);
  const all = groups.flatMap((g) => g.items);
  const param = params.get("s");
  const active = all.find((i) => i.key === param) ?? null;
  // Bo'limga kirish tarixga yoziladi — brauzerning «orqaga» tugmasi ham ro'yxatga qaytaradi
  const go = (key: string | null) => router.push(key ? `/settings?s=${key}` : "/settings");
  const needle = q.trim().toLowerCase();

  const panel = (key: string) => {
    if (key === "profile") return <Profile />;
    if (!owner || !settings) return null;
    switch (key) {
      case "pharmacy":
        return <Pharmacy value={settings.pharmacy} onSaved={reload} />;
      case "tax":
        return <Tax value={settings.tax} onSaved={reload} />;
      case "acquiring":
        return <Acquiring value={settings.acquiring} onSaved={reload} />;
      case "stock":
        return <StockCustomers stock={settings.stock} customers={settings.customers} onSaved={reload} />;
      case "pos":
        return <Pos value={settings.pos} onSaved={reload} />;
      case "devices":
        return <Devices value={settings.devices} onSaved={reload} onFiscal={() => go("fiscal")} />;
      case "fiscal":
        return <Fiscal value={settings.fiscal} onSaved={reload} />;
      case "notify":
        return <Notify value={settings.notify} onSaved={reload} />;
      case "telegram":
        return settings.telegram ? <TelegramLogin value={settings.telegram} onSaved={reload} /> : null;
      case "backup":
        return <Backup />;
    }
    return null;
  };

  const initial = (me?.fullName || me?.username || "?").trim().charAt(0).toUpperCase();

  // Bo'lim sahifasi: yumaloq «orqaga» tugmasi, yo'l (Sozlamalar / bo'lim), rangli belgi va sarlavha
  if (active) {
    return (
      <div key={active.key} className="animate-push mx-auto w-full max-w-[720px]">
        <div className="mb-5 flex items-center gap-2 text-[13px] text-muted">
          <button type="button" onClick={() => go(null)} aria-label="Sozlamalarga qaytish" className="neu-press grid size-9 shrink-0 cursor-pointer place-items-center rounded-full text-ink">
            <ChevronLeft className="size-[18px]" strokeWidth={2.2} />
          </button>
          <button type="button" onClick={() => go(null)} className="cursor-pointer hover:text-ink">
            Sozlamalar
          </button>
          <span aria-hidden>/</span>
          <span className="truncate text-ink">{active.label}</span>
        </div>
        <div className="mb-6 flex items-center gap-4">
          <SettingIcon item={active} large />
          <div className="min-w-0">
            <h1 className="text-display text-[26px] leading-tight">{active.label}</h1>
            <p className="mt-0.5 text-[14px] text-muted">{active.hint}</p>
          </div>
        </div>
        <div className="settings-pane flex flex-col gap-6">{panel(active.key)}</div>
      </div>
    );
  }

  // Bosh ro'yxat: guruh sarlavhalari, ichida ikki qatorli kafel-qatorlar
  return (
    <div className="animate-pop-back mx-auto w-full max-w-[720px]">
      <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-display text-[30px] leading-tight">Sozlamalar</h1>
        {all.length > 4 && (
          <div className="relative w-full sm:w-64">
            <Search className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Sozlamani qidirish" aria-label="Sozlamani qidirish" className="h-10 rounded-full pl-10 text-[14px]" />
          </div>
        )}
      </div>

      {!needle && (
        <button type="button" onClick={() => go("profile")} className="neu-press group mb-7 flex w-full cursor-pointer items-center gap-4 rounded-[26px] p-4 text-left">
          <span className="grid size-14 shrink-0 place-items-center rounded-[18px] bg-gradient-to-br from-brass to-brass/70 text-[22px] font-semibold text-white shadow-soft-sm">{initial}</span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[17px] font-semibold">{me?.fullName || me?.username}</span>
            <span className="block truncate text-[13px] text-muted">
              {me ? roleLabel[me.role] : ""}
              {settings?.pharmacy.name ? ` · ${settings.pharmacy.name}` : ""}
            </span>
            <span className="mt-1 inline-flex rounded-full bg-sunken px-2.5 py-0.5 text-[11.5px] text-muted">login · parol · PIN · sessiyalar</span>
          </span>
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-sunken text-muted transition-transform duration-200 group-hover:translate-x-0.5">
            <ChevronRight className="size-4" />
          </span>
        </button>
      )}

      <div className="flex flex-col gap-6">
        {groups.map((g) => {
          const items = g.items.filter((i) => (needle ? `${i.label} ${i.hint}`.toLowerCase().includes(needle) : i.key !== "profile"));
          if (!items.length) return null;
          return (
            <section key={g.group} aria-labelledby={`sg-${g.group}`}>
              <h2 id={`sg-${g.group}`} className="mb-2 flex items-center gap-2 px-2 text-[11.5px] font-semibold tracking-[0.08em] text-muted uppercase">
                <span className="h-px w-3 bg-line" aria-hidden />
                {g.group}
              </h2>
              <ul className="neu flex flex-col gap-1 rounded-[24px] p-1.5">
                {items.map((i) => (
                  <li key={i.key}>
                    <button type="button" onClick={() => go(i.key)} className="group flex w-full cursor-pointer items-center gap-3.5 rounded-[18px] px-3 py-2.5 text-left transition-colors hover:bg-sunken active:bg-sunken">
                      <SettingIcon item={i} />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[15px] font-medium">{i.label}</span>
                        <span className="block truncate text-[12.5px] text-muted">{i.hint}</span>
                      </span>
                      {i.detail?.(settings) && <span className="max-w-[35%] shrink-0 truncate rounded-full bg-sunken px-2.5 py-1 text-[12px] font-medium text-muted">{i.detail(settings)}</span>}
                      <ChevronRight className="size-4 shrink-0 text-muted/60 transition-transform duration-200 group-hover:translate-x-0.5" />
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
        {needle && !groups.some((g) => g.items.some((i) => `${i.label} ${i.hint}`.toLowerCase().includes(needle))) && <p className="py-8 text-center text-[15px] text-muted">Hech narsa topilmadi</p>}
      </div>
      {!owner && me && <p className="mt-6 px-2 text-[13px] text-muted">Apteka sozlamalarini faqat egasi oʻzgartiradi.</p>}
    </div>
  );
}

/** Bo'lim belgisi: och rangli fon ustida rangli chiziq (to'q to'ldirilgan kvadrat emas). */
function SettingIcon({ item, large }: { item: NavItem; large?: boolean }) {
  return (
    <span
      className={cn("grid shrink-0 place-items-center", large ? "size-14 rounded-[18px]" : "size-10 rounded-[14px]")}
      style={{ color: item.color, background: `color-mix(in srgb, ${item.color} 14%, transparent)` }}
      aria-hidden
    >
      <item.icon className={large ? "size-7" : "size-5"} strokeWidth={1.9} />
    </span>
  );
}

function useGroup<T extends object>(group: Group, value: T, onSaved: () => void) {
  const toast = useToast();
  const [f, setF] = useState<T>(value);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setF(value), [value]); // eslint-disable-line react-hooks/set-state-in-effect
  const dirty = JSON.stringify(f) !== JSON.stringify(value);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.patch(`/api/settings/${group}`, f);
      toast("Saqlandi");
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const set = <K extends keyof T>(k: K, v: T[K]) => setF((s) => ({ ...s, [k]: v }));
  const footer = (
    <div className="mt-5 flex items-center justify-end gap-3">
      <ErrorNote message={error} />
      <Button busy={busy} disabled={!dirty} onClick={save}>
        <Save /> Saqlash
      </Button>
    </div>
  );
  return { f, set, footer };
}

/** Vergul yoki nuqta yozilayotgan paytda kasr qismi yoʻqolmasin. */
function SettingNumber({ value, decimal, onValue }: { value: number; decimal?: boolean; onValue: (n: number) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  return <Input
    inputMode={decimal ? "decimal" : "numeric"}
    value={draft ?? value}
    onFocus={(e) => e.currentTarget.select()}
    onBlur={() => setDraft(null)}
    onChange={(e) => {
      const raw = e.currentTarget.value;
      if (!(decimal ? /^\d*(?:[.,]\d*)?$/ : /^\d*$/).test(raw)) {
        e.currentTarget.setCustomValidity(decimal ? "Musbat son kiriting" : "Butun son kiriting");
        e.currentTarget.reportValidity();
        e.currentTarget.setCustomValidity("");
        return;
      }
      const next = Number(raw.replace(",", ".") || "0");
      if (Number.isFinite(next) && next <= 1e12) {
        setDraft(raw);
        if (raw && raw !== "." && raw !== ",") onValue(next);
      }
    }}
  />;
}

function Profile() {
  const { me, setMe } = useSession();
  const toast = useToast();
  const [name, setName] = useState(me?.fullName ?? "");
  const [phone, setPhone] = useState(me?.phone ?? "");
  const [login, setLogin] = useState({ username: me?.username ?? "", password: "" });
  // Sessiya keyinroq yuklansa (sahifa to'g'ridan-to'g'ri ochilganda) — maydonlar bo'sh qolmasin va
  // «Saqlash» mavjud ism/telefonni o'chirib yubormasin
  const [synced, setSynced] = useState(me?.id ?? null);
  if (me && synced !== me.id) {
    setSynced(me.id);
    setName(me.fullName ?? "");
    setPhone(me.phone ?? "");
    setLogin({ username: me.username, password: "" });
  }
  const profileDirty = !!me && (name.trim() !== (me.fullName ?? "") || phone.trim() !== (me.phone ?? ""));
  const [pw, setPw] = useState({ current: "", next: "" });
  const [pin, setPin] = useState({ password: "", pin: "" });
  // O'chiq tugma yonida sababi yoziladi: nima yetishmayotgani ko'rinib tursin
  const loginWhy = !login.username.trim()
    ? "Yangi loginni yozing"
    : !/^[A-Za-z0-9_.-]{3,60}$/.test(login.username.trim())
      ? "Login: 3–60 ta lotin harf, raqam yoki _ . -"
      : login.username.trim() === me?.username
        ? "Bu hozirgi loginingiz"
        : !login.password
          ? "Tasdiqlash uchun parolingizni kiriting"
          : null;
  const pwWhy = !pw.current ? "Joriy parolni kiriting" : pw.next.length < 8 ? `Yangi parol kamida 8 belgi (${pw.next.length}/8)` : null;
  const pinWhy = pin.pin.length < 4 ? "PIN — 4–8 ta raqam" : !pin.password ? "Tasdiqlash uchun parolingizni kiriting" : null;
  const [error, setError] = useState<string | null>(null);
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setError(null);
    try {
      await fn();
      toast(ok);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Card title="Profil">
      <div className="flex flex-col gap-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="F.I.Sh.">
            <Input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
          </Field>
          <Field label="Telefon">
            <Input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" autoComplete="tel" />
          </Field>
        </div>
        <div className="flex justify-end">
          <Button
            variant="soft"
            disabled={!profileDirty || !name.trim()}
            onClick={() => run(async () => setMe(await api.patch<User>("/api/auth/me", { fullName: name.trim(), phone: phone.trim() })), "Profil saqlandi")}
          >
            Saqlash
          </Button>
        </div>
        <TelegramLink />
        <p className="mt-2 text-[14px] font-medium">Loginni almashtirish</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input aria-label="Yangi login" placeholder="Yangi login (lotin harf, raqam)" value={login.username} onChange={(e) => setLogin({ ...login, username: e.target.value })} autoComplete="username" />
          <Input type="password" aria-label="Parolingiz (loginni tasdiqlash)" placeholder="Parolingiz" value={login.password} onChange={(e) => setLogin({ ...login, password: e.target.value })} autoComplete="current-password" />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
          {loginWhy && (login.password || login.username.trim() !== me?.username) && <span className="text-[12.5px] text-muted">{loginWhy}</span>}
          <Button
            variant="soft"
            title={loginWhy ?? undefined}
            disabled={Boolean(loginWhy)}
            onClick={() =>
              run(async () => {
                const u = await api.post<User>("/api/auth/me/username", { username: login.username.trim(), password: login.password });
                setMe(u);
                setLogin({ username: u.username, password: "" });
              }, "Login almashtirildi")
            }
          >
            Loginni almashtirish
          </Button>
        </div>
        <p className="mt-2 text-[14px] font-medium">Parolni almashtirish</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input type="password" aria-label="Joriy parol" placeholder="Joriy parol" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} autoComplete="current-password" />
          <Input type="password" aria-label="Yangi parol" placeholder="Yangi parol (kamida 8 belgi)" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} autoComplete="new-password" />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
          {pwWhy && (pw.current || pw.next) && <span className="text-[12.5px] text-muted">{pwWhy}</span>}
          <Button
            variant="soft"
            title={pwWhy ?? undefined}
            disabled={Boolean(pwWhy)}
            onClick={() =>
              run(async () => {
                const r = await api.post<{ accessToken: string; user: User }>("/api/auth/me/password", { currentPassword: pw.current, newPassword: pw.next });
                auth.set(r.accessToken);
                weakFlag.set(false);
                setMe(r.user);
                setPw({ current: "", next: "" });
              }, "Parol almashtirildi")
            }
          >
            Parolni almashtirish
          </Button>
        </div>
        <p className="mt-2 text-[14px] font-medium">PIN kod {me?.hasPin ? "(oʻrnatilgan)" : "(yoʻq)"}</p>
        <p className="-mt-1 text-[12px] text-muted">Kassada tezkor kirish: login + PIN. Ega va menejer PIN kodi chegirma va qaytarishni tasdiqlaydi.</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <Input type="password" aria-label="Parolingiz (PINni tasdiqlash)" placeholder="Parolingiz" value={pin.password} onChange={(e) => setPin({ ...pin, password: e.target.value })} autoComplete="current-password" />
          <Input inputMode="numeric" type="password" aria-label="Yangi PIN" placeholder="Yangi PIN (4–8 raqam)" value={pin.pin} onChange={(e) => setPin({ ...pin, pin: e.target.value.replace(/\D/g, "").slice(0, 8) })} autoComplete="off" />
        </div>
        <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
          {pinWhy && (pin.password || pin.pin) && <span className="text-[12.5px] text-muted">{pinWhy}</span>}
          <Button
            variant="soft"
            title={pinWhy ?? undefined}
            disabled={Boolean(pinWhy)}
            onClick={() =>
              run(async () => {
                setMe(await api.post<User>("/api/auth/me/pin", pin));
                setPin({ password: "", pin: "" });
              }, "PIN oʻrnatildi")
            }
          >
            PIN oʻrnatish
          </Button>
        </div>
        <ActiveSessions />
        <div className="neu-inset mt-2 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3">
          <span className="min-w-0">
            <span className="block text-[14px] font-medium">Boshqa qurilmalardan chiqish</span>
            <span className="block text-[12px] text-muted">Telefon yoki kompyuter yoʻqolsa: u yerdagi sessiyalar yopiladi, shu qurilma qoladi</span>
          </span>
          <Button
            variant="soft"
            onClick={() =>
              run(async () => {
                const r = await api.post<{ accessToken: string }>("/api/auth/logout-others");
                auth.set(r.accessToken);
              }, "Boshqa qurilmalardagi sessiyalar yopildi")
            }
          >
            Chiqarish
          </Button>
        </div>
        <ErrorNote message={error} />
      </div>
    </Card>
  );
}

type AuthSession = { id: string; device: string; ip: string; kind: string; createdAt: string; lastSeenAt: string; remember: boolean; current: boolean };

/** Faol kirishlar: qaysi qurilmada, qachon va qanday kirilgan — begonasini shu yerdan yopish mumkin. */
function ActiveSessions() {
  const toast = useToast();
  const list = useData(() => api.get<AuthSession[]>("/api/auth/sessions"), []);
  const [busy, setBusy] = useState<string | null>(null);
  return (
    <div className="mt-2">
      <p className="text-[14px] font-medium">Faol sessiyalar</p>
      <p className="mb-2 text-[12px] text-muted">Tanimagan qurilmani koʻrsangiz — «Chiqarish»ni bosing va parolni almashtiring.</p>
      <ErrorNote message={list.error} />
      <ul className="flex flex-col gap-1.5">
        {(list.data ?? []).map((s) => (
          <li key={s.id} className="neu-inset flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-2xl px-4 py-2.5">
            <span className="min-w-0">
              <span className="flex flex-wrap items-center gap-2 text-[14px] font-medium">
                {s.device}
                {s.current && <Badge tone="ok">shu qurilma</Badge>}
              </span>
              <span className="block text-[12px] text-muted">
                {s.kind} · {s.ip || "IP nomaʼlum"} · kirgan {formatDateTime(s.createdAt)} · oxirgi faollik {formatDateTime(s.lastSeenAt)}
              </span>
            </span>
            {!s.current && (
              <Button
                variant="soft"
                className="h-9 px-4 text-[13px]"
                busy={busy === s.id}
                onClick={async () => {
                  setBusy(s.id);
                  try {
                    await api.del(`/api/auth/sessions/${s.id}`);
                    toast("Qurilma chiqarildi", "ok");
                    list.reload();
                  } catch (e) {
                    toast((e as Error).message, "bad");
                  } finally {
                    setBusy(null);
                  }
                }}
              >
                Chiqarish
              </Button>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function TelegramLink() {
  const { me, setMe } = useSession();
  const toast = useToast();
  const [enabled, setEnabled] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    telegramConfig().then(
      (c) => setEnabled(c.enabled),
      () => setEnabled(false),
    );
  }, []);
  if (!me || (!enabled && !me.telegramId)) return null;
  const link = async () => {
    setBusy(true);
    try {
      const r = await telegramSignIn("link", "/settings");
      if (r?.user) {
        setMe(r.user);
        toast("Telegram akkaunt biriktirildi — endi Telegram orqali kira olasiz");
      }
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="neu-inset mt-2 flex flex-wrap items-center justify-between gap-3 rounded-2xl px-4 py-3">
      <span className="flex min-w-0 items-center gap-3">
        <span className="tg-button grid size-9 shrink-0 place-items-center rounded-full text-white">
          <TelegramIcon className="size-4" />
        </span>
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-2 text-[14px] font-medium">
            Telegram:
            {me.telegramId ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-ok/12 px-2.5 py-0.5 text-[13px] font-semibold text-ok">
                <CircleCheck className="size-4" aria-hidden /> Ulangan
              </span>
            ) : (
              <span className="rounded-full bg-sunken px-2.5 py-0.5 text-[13px] text-muted">Ulanmagan</span>
            )}
          </span>
          <span className="mt-0.5 block text-[12px] text-muted">
            {me.telegramId ? `ID ${me.telegramId}${enabled ? " · Telegram orqali parolsiz kirasiz" : " · bildirishnomalar va hisobotlar shu akkauntga"}` : "Parolsiz kirish va bildirishnomalar uchun ulang"}
          </span>
        </span>
      </span>
      {enabled && (
        <Button variant="soft" busy={busy} onClick={link}>
          {me.telegramId ? "Boshqa akkaunt" : "Telegram'ni ulash"}
        </Button>
      )}
    </div>
  );
}

function TelegramLogin({ value, onSaved }: { value: Settings["telegram"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("telegram", value, onSaved);
  const state = useData<TgConfig>(telegramConfig, [value]);
  const cfg = state.data;
  return (
    <Card title="Telegram orqali kirish">
      <ErrorNote message={state.error} />
      <p className="text-[16px] font-semibold">{cfg?.enabled ? "Telegram sozlangan" : "Telegramni ulash"}</p>
      <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-muted">Har bir xodimga Xodimlar boʻlimida oʻz Telegram ID raqamini biriktiring. Birinchi kirishda xodim shaxsiy parol yaratadi. Keyinchalik uni Profil boʻlimida oʻzgartiradi.</p>
      <div className="my-5 rounded-2xl bg-sunken p-5 text-sm leading-relaxed">
        <p>BotFather sozlamalarida ruxsat berilgan qaytish manzilini tekshiring.</p>
        {cfg?.redirectUri && <code className="mt-2 block break-all select-all text-brass">{cfg.redirectUri}</code>}
      </div>
      {cfg?.managed ? (
        <p className="text-sm text-muted">Client ID {cfg.clientId} · Kalitlar server sozlamalarida boshqariladi.</p>
      ) : cfg && (
        <>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Client ID (bot ID)">
              <Input value={f.clientId} onChange={(e) => set("clientId", e.target.value.replace(/\D/g, ""))} inputMode="numeric" />
            </Field>
            <Field label="Client Secret">
              <Input type="password" value={f.clientSecret} onFocus={(e) => e.currentTarget.select()} onChange={(e) => set("clientSecret", e.target.value)} autoComplete="new-password" />
            </Field>
          </div>
          {footer}
        </>
      )}
    </Card>
  );
}

function Pharmacy({ value, onSaved }: { value: Settings["pharmacy"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("pharmacy", value, onSaved);
  return (
    <Card title="Apteka rekvizitlari">
      <div className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Nomi (chekda)">
            <Input value={f.name} onChange={(e) => set("name", e.target.value)} />
          </Field>
          <Field label="Yuridik nomi">
            <Input value={f.legalName} onChange={(e) => set("legalName", e.target.value)} placeholder="«…» MChJ / YaTT" />
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="STIR (INN)">
            <Input inputMode="numeric" value={f.inn} onChange={(e) => set("inn", e.target.value.replace(/\D/g, "").slice(0, 14))} />
          </Field>
          <Field label="Telefon">
            <Input value={f.phone} onChange={(e) => set("phone", e.target.value)} />
          </Field>
        </div>
        <Field label="Manzil">
          <Input value={f.address} onChange={(e) => set("address", e.target.value)} />
        </Field>
        <Field label="Chek pastidagi matn 1">
          <Input value={f.receiptHeader} onChange={(e) => set("receiptHeader", e.target.value)} />
        </Field>
        <Field label="Chek pastidagi matn 2">
          <Textarea rows={2} value={f.receiptFooter} onChange={(e) => set("receiptFooter", e.target.value)} />
        </Field>
      </div>
      {footer}
    </Card>
  );
}

function Tax({ value, onSaved }: { value: Settings["tax"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("tax", value, onSaved);
  return (
    <Card title="Soliq rejimi">
      <Field label="Tadbirkorlik shakli" className="mb-3">
        <Segmented
          label="Tadbirkorlik shakli"
          value={f.entity}
          onChange={(v) => set("entity", v)}
          options={[
            { value: "llc", label: "MChJ (yuridik shaxs)" },
            { value: "sole", label: "YaTT" },
          ]}
        />
      </Field>
      <Segmented
        label="Rejim"
        value={f.regime}
        onChange={(v) => set("regime", v)}
        options={(Object.keys(REGIME_LABELS) as TaxRegime[]).map((value) => ({ value, label: REGIME_LABELS[value] }))}
      />
      <p className="mt-3 text-[13px] text-muted">
        {f.regime === "turnover"
          ? "Kichik biznes: tushumdan foiz. QQS va foyda soligʻi toʻlanmaydi."
          : f.regime === "vat"
            ? "Umumbelgilangan tartib: sotuvdagi QQS − kirimdagi QQS byudjetga; foydadan foyda soligʻi."
            : "Soddalashtirilgan QQS (savdo uchun, ixtiyoriy): QQS solinadigan tovarlarga bitta pasaytirilgan stavka, kirim QQS ayirilmaydi — xarid QQSi tovar tannarxiga qoʻshiladi. Foyda soligʻi umumiy tartibda."}
      </p>
      {f.regime === "turnover" && f.entity === "llc" && <PharmaVatWarning />}
      {f.regime === "turnover" && (
        <div className="mt-3">
          <p className="mb-1.5 text-[12px] text-muted">Aylanma soligʻi stavkasi (tanlang yoki pastda qoʻlda kiriting):</p>
          <div className="flex flex-wrap gap-2">
            {TURNOVER_PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => set("turnoverRate", p.rate)}
                className={cn("min-h-10 rounded-full px-3.5 py-1.5 text-left text-[12.5px] shadow-soft-sm", f.turnoverRate === p.rate ? "bg-ink text-inverse" : "bg-raised hover:bg-sunken")}
              >
                <b>{p.rate}%</b> — {p.label}
              </button>
            ))}
          </div>
        </div>
      )}
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3">
        {f.regime === "turnover" ? (
          <Field label="Aylanma soliq, %">
            <SettingNumber decimal value={f.turnoverRate} onValue={(n) => set("turnoverRate", n)} />
          </Field>
        ) : (
          <>
            {f.regime === "vat" ? (
              <Field label="QQS, %">
                <SettingNumber value={f.vatRate} onValue={(n) => set("vatRate", n)} />
              </Field>
            ) : (
              <Field label="Soddalashtirilgan QQS, %">
                <SettingNumber value={f.simpleVatRate} onValue={(n) => set("simpleVatRate", n)} />
              </Field>
            )}
            <Field label="Foyda soligʻi, %">
              <SettingNumber decimal value={f.profitRate} onValue={(n) => set("profitRate", n)} />
            </Field>
          </>
        )}
        {f.entity === "llc" ? (
          <Field label="Dividend soligʻi, %" hint="«Egasi oldi» — dividend, soliq ushlanadi">
            <SettingNumber decimal value={f.dividendRate} onValue={(n) => set("dividendRate", n)} />
          </Field>
        ) : (
          <Field label="YaTT ijtimoiy soligʻi, soʻm/oy" hint="Oʻzingiz uchun qatʼiy summa; 0 — hisoblanmaydi">
            <MoneyInput value={f.soleSocialMonthly} onValue={(v) => set("soleSocialMonthly", v)} />
          </Field>
        )}
      </div>
      <div className="mt-4 grid grid-cols-2 gap-3">
        <Field label="Aylanma soligʻi chegarasi, BHM" hint="Yil boshidan daromad shundan oshsa — QQS toʻlovchiga oʻtiladi">
          <SettingNumber value={f.thresholdBhm} onValue={(n) => set("thresholdBhm", n)} />
        </Field>
        <Field label="1 BHM qiymati, soʻm" hint={`Chegara: ${formatNumber((f.thresholdBhm || 0) * (f.bhmValue || 0))} soʻm`}>
          <MoneyInput value={f.bhmValue} onValue={(v) => set("bhmValue", v)} />
        </Field>
      </div>
      {f.entity === "sole" && f.regime === "turnover" && <p className="mt-3 rounded-xl bg-warn/10 px-3 py-2 text-[12px]">YaTT uchun aylanma soligʻi stavkasi MChJ dan farq qilishi mumkin — soliq maslahatchingiz bilan aniqlab, yuqoridagi foizni moslang.</p>}
      <p className="mt-3 text-[12px] text-muted">Stavkalar, chegara va BHM qiymati qonunchilikka qarab oʻzgaradi — buxgalteringiz bilan tekshiring. Rejim yoki stavka oʻzgarsa, joriy oydan boshlab yangisi qoʻllanadi; oʻtgan oylar eski qoida boʻyicha qoladi.</p>
      {footer}
    </Card>
  );
}

/** Aptekalar uchun hududga qarab pasaytirilgan aylanma soligʻi (soliq qoʻmitasi, 2024) va umumiy stavka. */
const TURNOVER_PRESETS = [
  { rate: 4, label: "umumiy stavka" },
  { rate: 3, label: "apteka: aholisi 100 mingdan ortiq shahar" },
  { rate: 2, label: "apteka: boshqa aholi punktlari" },
  { rate: 1, label: "apteka: chekka va togʻli hudud / YaTT (2026)" },
];

function Acquiring({ value, onSaved }: { value: Settings["acquiring"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("acquiring", value, onSaved);
  const highest = Math.max(f.cardFee, f.transferFee);
  const valid = f.feePayer === "customer" ? highest < 100 : highest <= 100;
  const examples = valid ? quoteAcquiring(100000, 100000, f).filter((r) => r.rate > 0) : [];
  return (
    <Card title="Karta va Click/Payme (ekvayring)">
      <p className="mb-3 text-[13px] text-muted">Karta yoki oʻtkazma bilan tushgan pul avval «yoʻlda» (5710) turadi, bankka tushganda hisob-kitob schyotiga (5110) oʻtadi — bank koʻchirmasi bilan solishtirish oson. Komissiya sotish xarajatiga (9410) yoziladi.</p>
      <fieldset className="my-5 space-y-3">
        <legend className="text-[17px] font-semibold">Sotuvda komissiyani kim to‘laydi?</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          {([
            ["pharmacy", "Apteka", "Mijoz tovar narxini to‘laydi. Bank komissiyani tushumdan ushlab qoladi."],
            ["customer", "Mijoz", "Kassa komissiyani qo‘shadi. Bank ushlanmasidan keyin tovar puli to‘liq qoladi."],
          ] as const).map(([key, title, hint]) => (
            <label key={key} className={cn("flex cursor-pointer items-start gap-3 rounded-2xl border p-4", f.feePayer === key ? "border-brass bg-brass/5" : "border-line")}>
              <input type="radio" name="feePayer" checked={f.feePayer === key} onChange={() => set("feePayer", key)} className="mt-1 size-4 shrink-0 accent-brass" />
              <span><strong>{title}</strong><span className="mt-1 block text-[13px] leading-relaxed text-muted">{hint}</span></span>
            </label>
          ))}
        </div>
        <p className="text-[13px] text-muted">Faqat yangi savdolarning karta va o‘tkazma qismiga tegishli. Naqd, nasiya va eski qarz to‘lovlari o‘zgarmaydi.</p>
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Karta komissiyasi, %">
          <SettingNumber decimal value={f.cardFee} onValue={(n) => set("cardFee", n)} />
        </Field>
        <Field label="Click/Payme komissiyasi, %">
          <SettingNumber decimal value={f.transferFee} onValue={(n) => set("transferFee", n)} />
        </Field>
      </div>
      {!valid && <ErrorNote message={f.feePayer === "customer" ? "Stavka 100% dan kichik bo‘lishi kerak" : "Stavka 100% dan oshmasin"} />}
      {examples.length > 0 && (
        <div className="mt-4 space-y-2 rounded-2xl bg-sunken p-4 text-sm tabular-nums" aria-live="polite">
          <p className="font-semibold">100 000 so‘mlik savdo misolida</p>
          {examples.map((r) => <p key={r.method} className="wrap-anywhere">
            {r.method === "card" ? "Karta" : "Click / Payme"} · Mijoz {formatNumber(r.amount)} so‘m to‘laydi, bankka {formatNumber(r.amount - r.fee)} so‘m tushadi.
          </p>)}
        </div>
      )}
      <div className="mt-4">
        <Toggle checked={f.autoSettle} onChange={(v) => set("autoSettle", v)} label="Smena yopilganda yoʻldagi pul avtomatik bankka oʻtsin (komissiya bilan)" />
      </div>
      <p className="mt-2 text-[12px] text-muted">Oʻchirilsa — «Pul» boʻlimida «Bankka tushdi» tugmasi bilan bank koʻchirmasidagi summani kiritasiz.</p>
      {valid && footer}
    </Card>
  );
}

function Pos({ value, onSaved }: { value: Settings["pos"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("pos", value, onSaved);
  return (
    <Card title="Kassa">
      <div className="flex flex-col gap-4">
        <div className="space-y-4 rounded-2xl border border-line p-5">
          <h3 className="text-lg font-semibold">Tovarlarni tez tanlash</h3>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Tovarlar ko‘rinishi" hint="Tor oynada ustunlar ekranga moslashadi">
              <Select value={f.productColumns} onChange={(e) => set("productColumns", Number(e.target.value))}>
                {productViews.map((v,i) => <option key={v} value={i}>{v}</option>)}
              </Select>
            </Field>
            <Field label="Saralash">
              <Select value={f.productSort} onChange={(e) => set("productSort", e.target.value)}>
                {productSorts.map(([v,label]) => <option key={v} value={v}>{label}</option>)}
              </Select>
            </Field>
            <Field label="Bir sahifada">
              <Select value={f.productPageSize} onChange={(e) => set("productPageSize", Number(e.target.value))}>
                {[12,24,48,96].map((n) => <option key={n} value={n}>{n} ta tovar</option>)}
              </Select>
            </Field>
            <Toggle checked={f.productImages} onChange={(v) => set("productImages", v)} label="Rasmlarni ko‘rsatish" />
          </div>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Kassir chegirmasi limiti, %" hint="Undan oshsa — ega/menejer PIN kodi">
            <SettingNumber value={f.cashierMaxDiscountPct} onValue={(n) => set("cashierMaxDiscountPct", n)} />
          </Field>
          <Field label="Qaytarish muddati, kun" hint="Keyin faqat ega qaytara oladi">
            <SettingNumber value={f.returnDays} onValue={(n) => set("returnDays", n)} />
          </Field>
        </div>
        <Field label="Chek kengligi">
          <Segmented
            label="Kenglik"
            value={String(f.receiptWidth)}
            onChange={(v) => set("receiptWidth", Number(v) as 58 | 80)}
            options={[
              { value: "58", label: "58 mm" },
              { value: "80", label: "80 mm" },
            ]}
          />
        </Field>
        <Toggle checked={f.autoPrint} onChange={(v) => set("autoPrint", v)} label="Sotuvdan keyin chekni avtomatik chop etish" hint="Windows ilovasida — soʻrovsiz, tanlangan chek printeriga. Chek kompyuterga fayl boʻlib saqlanmaydi" />
        <Toggle checked={f.autoClose} onChange={(v) => set("autoClose", v)} label="Chek oynasi oʻzi yopilsin (3 soniyada)" hint="Kassa darhol yangi sotuvga tayyor. Nasiya sotuvda oyna ochiq qoladi" />
        <Toggle checked={f.allowPriceEdit} onChange={(v) => set("allowPriceEdit", v)} label="Kassirga narxni oʻzgartirishga ruxsat" hint="Oʻchiq boʻlsa, faqat ega/menejer oʻzgartiradi; har oʻzgarish jurnalga yoziladi" />
        <Toggle checked={f.markingRequired} onChange={(v) => set("markingRequired", v)} label="Markirovka kodini skanerlash majburiy" hint="Markirovkalangan tovarni kodsiz sotib boʻlmaydi" />
      </div>
      {footer}
    </Card>
  );
}

function StockCustomers({ stock, customers, onSaved }: { stock: Settings["stock"]; customers: Settings["customers"]; onSaved: () => void }) {
  const s = useGroup("stock", stock, onSaved);
  const c = useGroup("customers", customers, onSaved);
  return (
    <Card title="Ombor va nasiya">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        <Field label="Muddat ogohlantirishi, kun">
          <SettingNumber value={s.f.expiryWarnDays} onValue={(n) => s.set("expiryWarnDays", n)} />
        </Field>
        <Field label="Standart ustama, %" hint="Kirimda narx taklifi">
          <SettingNumber value={s.f.defaultMarkupPct} onValue={(n) => s.set("defaultMarkupPct", n)} />
        </Field>
        <Field label="Narxni yaxlitlash, soʻm">
          <SettingNumber value={s.f.priceRound} onValue={(n) => s.set("priceRound", n)} />
        </Field>
      </div>
      {s.footer}
      <div className="mt-2 grid grid-cols-2 gap-3 border-t border-line pt-5">
        <Field label="Umumiy nasiya limiti" hint="0 — cheklanmagan">
          <MoneyInput value={c.f.defaultCreditLimit} onValue={(v) => c.set("defaultCreditLimit", v)} />
        </Field>
        <Field label="Qarz muddati, kun" hint="Oʻtsa — «muddati oʻtgan»">
          <SettingNumber value={c.f.overdueDays} onValue={(n) => c.set("overdueDays", n)} />
        </Field>
      </div>
      {c.footer}
    </Card>
  );
}

const WEEKDAYS = ["Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba"];

function Notify({ value, onSaved }: { value: Settings["notify"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("notify", value, onSaved);
  const time = (key: "dailyReportTime" | "morningReportTime" | "weeklyReportTime" | "monthlyReportTime", on: boolean) => (
    <Input type="time" value={f[key]} onChange={(e) => set(key, e.target.value)} className="h-10 w-32" disabled={!on} aria-label="Vaqt" />
  );
  return (
    <Card title="Telegram bot va hisobotlar">
      <p className="mb-4 text-[13px] text-muted">Bot hisobotlarni shu vaqtlarda oʻzi yuboradi. Xabarlar ega va «Xodimlar» boʻlimida Telegram ID kiritilgan, bildirishnomasi yoqilgan menejerlarga boradi. Qolgan istalgan hisobot (matn, PDF, Excel) botdagi tugmalar orqali olinadi.</p>
      <div className="flex flex-col gap-4">
        <p className="text-[12px] font-medium tracking-[0.06em] text-muted uppercase">Jadval boʻyicha</p>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Toggle checked={f.morningReport} onChange={(v) => set("morningReport", v)} label="Ertalabgi xabar" hint="Kechagi natija, muddati yaqin va kam qolgan dorilar, eski qarzlar" />
          {time("morningReportTime", f.morningReport)}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Toggle checked={f.dailyReport} onChange={(v) => set("dailyReport", v)} label="Kunlik hisobot" hint="Kassa, buxgalteriya, soliqlar, ombor, qarzlar. Kompyuter oʻchiq boʻlsa — yonganda yetkaziladi" />
          {time("dailyReportTime", f.dailyReport)}
        </div>
        <div className="pl-1">
          <Toggle checked={f.attachExcel} onChange={(v) => set("attachExcel", v)} label="Kunlik hisobotga PDF va Excel fayl qoʻshish" />
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Toggle checked={f.weeklyReport} onChange={(v) => set("weeklyReport", v)} label="Haftalik hisobot" hint="Oxirgi 7 kun, oldingi hafta bilan solishtirish, PDF va Excel" />
          <span className="flex gap-2">
            <Select value={String(f.weeklyReportDay)} onChange={(e) => set("weeklyReportDay", Number(e.target.value))} className="h-10 w-40" disabled={!f.weeklyReport} aria-label="Hafta kuni">
              {WEEKDAYS.map((d, i) => (
                <option key={d} value={i}>
                  {d}
                </option>
              ))}
            </Select>
            {time("weeklyReportTime", f.weeklyReport)}
          </span>
        </div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Toggle checked={f.monthlyReport} onChange={(v) => set("monthlyReport", v)} label="Oylik hisobot" hint="Har oyning 1-kuni: oʻtgan oy natijasi, PDF va Excel" />
          {time("monthlyReportTime", f.monthlyReport)}
        </div>
        <p className="mt-2 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">Darhol</p>
        <Toggle checked={f.onShiftOpen} onChange={(v) => set("onShiftOpen", v)} label="Smena ochilganda" />
        <Toggle checked={f.onShiftClose} onChange={(v) => set("onShiftClose", v)} label="Smena yopilganda" hint="Savdo, toʻlov turlari, kassadagi pul va sotilgan tovarlar roʻyxati" />
        <Toggle checked={f.onShiftDiff} onChange={(v) => set("onShiftDiff", v)} label="Smena kamomad yoki ortiqcha bilan yopilganda" hint="«Smena yopilganda» oʻchiq boʻlsa ham yuboriladi" />
        <Toggle checked={f.onVoid} onChange={(v) => set("onVoid", v)} label="Chek bekor qilinganda" />
        <Toggle checked={f.onLowStock} onChange={(v) => set("onLowStock", v)} label="Kam qolgan tovarlar (kunlik hisobot bilan)" />
        <Field label="Katta qaytarish chegarasi, soʻm" hint="Shundan katta qaytarishda xabar">
          <MoneyInput value={f.bigReturn} onValue={(v) => set("bigReturn", v)} />
        </Field>
      </div>
      {footer}
    </Card>
  );
}

function Fiscal({ value, onSaved }: { value: Settings["fiscal"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("fiscal", value, onSaved);
  return (
    <Card title="Fiskal apparat (onlayn-NKM)">
      <Segmented
        label="Rejim"
        value={f.mode}
        onChange={(v) => set("mode", v)}
        options={[
          { value: "manual", label: "ERA terminali (QR skaner)" },
          ...(f.mode === "api" ? [{ value: "api" as const, label: "ERA·API" }] : []),
          { value: "off", label: "Oʻchiq" },
        ]}
      />
      <div className="mt-3 text-[13px] text-muted">
        {f.mode === "manual" && (
          <div className="flex flex-col gap-3">
            <Toggle
              checked={f.requireScan}
              onChange={(v) => set("requireScan", v)}
              label="ERA chekidagi QR-kodni kassada skanerlash"
              hint={f.requireScan ? "Har chekdan keyin QR soʻraladi; skanerlanmagan cheklar «urilmagan» roʻyxatida turadi" : "Oʻchiq: chek urilgach oyna oʻzi yopiladi, QR soʻralmaydi. Fiskal chekni ERA terminali chiqaradi"}
            />
            {f.requireScan && (
              <ol className="list-decimal space-y-1 pl-5">
                <li>Sotuvni kassada yakunlang — ekranda ERA uchun roʻyxat (tovar, MXIK, toʻlov turi) chiqadi.</li>
                <li>PAX A930 dagi ERA ilovasida «Savdo» qilib, xuddi shu tovar va summani uring.</li>
                <li>ERA chiqargan chekdagi QR-kodni skaner bilan oʻqiting — chek raqami va fiskal imzo avtomatik biriktiriladi.</li>
              </ol>
            )}
          </div>
        )}
        {f.mode === "api" && "ERA·API: sotuv avtomatik ERA serveriga yuboriladi (ERA hujjati asosida sozlanadi)."}
        {f.mode === "off" && "Fiskal chek bilan bogʻlanmaydi (faqat sinov uchun — haqiqiy savdoda ishlatmang)."}
      </div>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <Field label="Apparat modeli">
          <Input value={f.deviceModel} onChange={(e) => set("deviceModel", e.target.value)} placeholder="PAX A930 (ERA)" />
        </Field>
        <Field label="FM ID (chekdagi fiskal modul raqami)" hint="Toʻldirilsa, boshqa apparat cheki biriktirilmaydi">
          <Input value={f.fmId} onChange={(e) => set("fmId", e.target.value.trim().toUpperCase())} placeholder="UZ…" />
        </Field>
        {f.mode === "api" && (
          <>
            <Field label="ERA API manzili">
              <Input value={f.apiUrl} onChange={(e) => set("apiUrl", e.target.value)} placeholder="https://…" />
            </Field>
            <Field label="API token / kalit">
              <Input type="password" value={f.apiKey} onChange={(e) => set("apiKey", e.target.value)} autoComplete="off" />
            </Field>
          </>
        )}
      </div>
      {footer}
    </Card>
  );
}

const TERMINAL_MODELS = ["PAX A930", "PAX S300", "Verifone VX520", "Ingenico iCT250", "Ingenico Move/5000", "Sunmi P2", "Boshqa"];
const CONNECTIONS = [
  { value: "manual", label: "Alohida (summa qoʻlda)" },
  { value: "usb", label: "USB / COM" },
  { value: "lan", label: "LAN (IP)" },
  { value: "wifi", label: "Wi-Fi" },
  { value: "bluetooth", label: "Bluetooth" },
] as const;

/** Qurilmalar: chek printeri, shtrix-kod skaneri, bank terminali, pul qutisi, tarozi, mijoz displeyi. */
function Devices({ value, onSaved, onFiscal }: { value: Settings["devices"]; onSaved: () => void; onFiscal: () => void }) {
  const { settings } = useSession();
  const { f, set, footer } = useGroup("devices", value, onSaved);
  const desk = !!desktop();
  const fiscal = settings?.fiscal;
  const tiles = [
    { icon: Printer, label: "Chek printeri", on: true, state: desk ? "Windows ilovasi orqali" : "Brauzer (asosiy printer)" },
    { icon: ScanBarcode, label: "Skaner", on: true, state: "Klaviatura rejimi" },
    { icon: CreditCard, label: "Bank terminali", on: f.terminalEnabled, state: f.terminalEnabled ? [f.terminalBank, f.terminalModel].filter(Boolean).join(" · ") || "Ulangan" : "Ulanmagan" },
    { icon: Banknote, label: "Pul qutisi", on: f.drawerEnabled, state: f.drawerEnabled ? "Printer orqali" : "Ulanmagan" },
    { icon: Scale, label: "Tarozi", on: f.scaleEnabled, state: f.scaleEnabled ? `Prefiks ${f.scalePrefix}` : "Ulanmagan" },
    { icon: ReceiptText, label: "Fiskal apparat", on: fiscal?.mode !== "off", state: fiscal?.mode === "api" ? "ERA·API" : fiscal?.mode === "manual" ? (fiscal.deviceModel || "Qoʻlda") : "Oʻchiq", onClick: onFiscal },
  ];
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {tiles.map((t) => {
          const body = (
            <>
              <span className="flex items-center justify-between">
                <span className={cn("grid size-9 place-items-center rounded-xl", t.on ? "bg-ok/15 text-ok" : "bg-sunken text-muted")}>
                  <t.icon className="size-5" />
                </span>
                <span className={cn("size-2.5 rounded-full", t.on ? "bg-ok" : "bg-line")} aria-hidden />
              </span>
              <span className="mt-3 block text-[14px] font-medium">{t.label}</span>
              <span className="block truncate text-[12px] text-muted">{t.state}</span>
            </>
          );
          return t.onClick ? (
            <button key={t.label} type="button" onClick={t.onClick} className="cursor-pointer rounded-2xl bg-raised p-4 text-left shadow-soft-sm transition-colors hover:bg-sunken">
              {body}
            </button>
          ) : (
            <div key={t.label} className="rounded-2xl bg-raised p-4 shadow-soft-sm">
              {body}
            </div>
          );
        })}
      </div>

      <Card title="Chek printeri">
        {desk ? (
          <ReceiptPrinter />
        ) : (
          <div className="text-[13px]">
            <p className="text-muted">Brauzerda chek kompyuterning asosiy (default) printeridan chiqadi.</p>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted">
              <li>Printerni (58 yoki 80 mm termoprinter) USB orqali ulang va drayverini oʻrnating.</li>
              <li>Windows sozlamalarida uni <b className="text-ink">asosiy (default) printer</b> qilib belgilang.</li>
              <li>Kassani <b className="text-ink">«Kassa.bat»</b> orqali oching yoki Windows ilovasini oʻrnating — chek soʻrovsiz chiqadi va printerni shu yerda tanlash mumkin boʻladi.</li>
            </ol>
          </div>
        )}
        <p className="mt-3 text-[12.5px] text-muted">Chek kengligi (58/80 mm) — «Kassa» boʻlimida.</p>
      </Card>

      <Card title="Shtrix-kod skaneri">
        <p className="text-[13px] text-muted">USB yoki Bluetooth skaner klaviatura kabi ishlaydi — alohida drayver kerak emas. Pastdagi maydonga bosing va istalgan tovarni skanerlang: tizim kodni va skaner ishlayotganini koʻrsatadi.</p>
        <ScannerTest suffix={f.scannerSuffix} />
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <Field label="Kod oxirida skaner yuboradigan tugma">
            <Segmented
              label="Suffiks"
              value={f.scannerSuffix}
              onChange={(v) => set("scannerSuffix", v)}
              options={[
                { value: "enter", label: "Enter" },
                { value: "tab", label: "Tab" },
                { value: "none", label: "Hech narsa" },
              ]}
            />
          </Field>
          <Field label="Prefiks (boʻlsa)" hint="Skaner kod oldidan qoʻshadigan belgilar — kassada olib tashlanadi">
            <Input value={f.scannerPrefix} onChange={(e) => set("scannerPrefix", e.target.value.slice(0, 10))} placeholder="masalan ]C1" />
          </Field>
        </div>
      </Card>

      <Card title="Bank (karta) terminali">
        <Toggle checked={f.terminalEnabled} onChange={(v) => set("terminalEnabled", v)} label="Kassada bank terminali bor" hint="Karta bilan toʻlovda kassirga qaysi terminalga summa kiritishi koʻrsatiladi" />
        {f.terminalEnabled && (
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Field label="Bank">
              <Input value={f.terminalBank} onChange={(e) => set("terminalBank", e.target.value)} placeholder="Kapitalbank, Hamkorbank, Uzcard…" />
            </Field>
            <Field label="Terminal modeli">
              <Select value={f.terminalModel} onChange={(e) => set("terminalModel", e.target.value)}>
                <option value="">Tanlang</option>
                {TERMINAL_MODELS.map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Terminal ID (TID)">
              <Input value={f.terminalId} onChange={(e) => set("terminalId", e.target.value.slice(0, 40))} placeholder="Chekdagi TID" />
            </Field>
            <Field label="Ulanish">
              <Select value={f.terminalConnection} onChange={(e) => set("terminalConnection", e.target.value as Settings["devices"]["terminalConnection"])}>
                {CONNECTIONS.map((c) => (
                  <option key={c.value} value={c.value}>
                    {c.label}
                  </option>
                ))}
              </Select>
            </Field>
            {f.terminalConnection !== "manual" && (
              <Field label={f.terminalConnection === "usb" ? "Port" : "Manzil (IP:port)"} className="sm:col-span-2" hint="Toʻgʻridan-toʻgʻri ulanish (summani avtomatik yuborish) bank API si ulanganda ishlaydi — hozircha summa terminalga qoʻlda kiritiladi">
                <Input value={f.terminalAddress} onChange={(e) => set("terminalAddress", e.target.value.slice(0, 80))} placeholder={f.terminalConnection === "usb" ? "COM3" : "192.168.1.50:8080"} />
              </Field>
            )}
          </div>
        )}
      </Card>

      <Card title="Pul qutisi">
        <Toggle checked={f.drawerEnabled} onChange={(v) => set("drawerEnabled", v)} label="Pul qutisi chek printeriga ulangan" hint="RJ-11 kabel bilan printerga ulanadi. Printer drayveri sozlamasida «Cash drawer: open on print» ni yoqing — chek chiqqanda quti ochiladi" />
        {f.drawerEnabled && <Toggle className="mt-3" checked={f.drawerOnCash} onChange={(v) => set("drawerOnCash", v)} label="Faqat naqd toʻlovda ochilsin" hint="Karta va oʻtkazmada chek chiqsa ham quti ochilmasligi uchun drayverda alohida chek shabloni kerak boʻlishi mumkin" />}
      </Card>

      <Card title="Tarozi va mijoz displeyi">
        <Toggle checked={f.scaleEnabled} onChange={(v) => set("scaleEnabled", v)} label="Yorliq chiqaradigan tarozi (vaznli tovar)" hint="Tarozi yorligʻidagi shtrix-kod: prefiks + tovar kodi + vazn (gramm). Masalan 21 00123 01250 → kod 00123, 1,250 kg" />
        {f.scaleEnabled && (
          <Field label="Tarozi shtrix-kodi prefiksi" className="mt-3 max-w-60" hint="Odatda 20–29">
            <Input inputMode="numeric" value={f.scalePrefix} onChange={(e) => set("scalePrefix", e.target.value.replace(/\D/g, "").slice(0, 2))} />
          </Field>
        )}
        <Toggle className="mt-4" checked={f.displayEnabled} onChange={(v) => set("displayEnabled", v)} label="Mijoz displeyi (ikkinchi monitor)" hint="Kassaga ikkinchi monitor ulangan boʻlsa — mijozga savat va jami summa koʻrsatiladi" />
      </Card>
      {footer}
    </>
  );
}

/** Skanerni sinash: kod qanchalik tez kiritilganiga qarab skaner yoki qo'lda yozilganini aniqlaydi. */
function ScannerTest({ suffix }: { suffix: Settings["devices"]["scannerSuffix"] }) {
  const [code, setCode] = useState("");
  const [result, setResult] = useState<{ code: string; ms: number; scanner: boolean } | null>(null);
  const times = useRef<number[]>([]);
  const finish = (value: string) => {
    const t = times.current;
    const per = t.length > 1 ? (t[t.length - 1] - t[0]) / (t.length - 1) : 999;
    if (value.trim()) setResult({ code: value.trim(), ms: Math.round(per), scanner: per < 35 && value.trim().length >= 6 });
    setCode("");
    times.current = [];
  };
  return (
    <div className="mt-3">
      <Input
        value={code}
        onChange={(e) => {
          times.current.push(performance.now());
          setCode(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" || e.key === "Tab") {
            e.preventDefault();
            finish(code);
          }
        }}
        onBlur={() => suffix === "none" && code && finish(code)}
        placeholder="Shu yerga bosing va tovarni skanerlang"
        aria-label="Skaner sinovi"
        className="font-mono"
      />
      {result && (
        <div className={cn("mt-2 flex flex-wrap items-center gap-2 rounded-2xl px-4 py-2.5 text-[13px]", result.scanner ? "bg-ok/10" : "bg-warn/10")}>
          {result.scanner ? <CircleCheck className="size-4 text-ok" /> : <ScanBarcode className="size-4 text-warn" />}
          <b className="font-mono">{result.code}</b>
          <span className="text-muted">
            · {result.code.length} belgi · {result.scanner ? `skaner ishlayapti (${result.ms} ms/belgi)` : "qoʻlda yozilganga oʻxshaydi — skanerni ulab qayta urining"}
          </span>
        </div>
      )}
    </div>
  );
}

function ReceiptPrinter() {
  const toast = useToast();
  const { settings } = useSession();
  const [test, setTest] = useState(false);
  const [list, setList] = useState<PrinterInfo[] | null>(null);
  const [selected, setSelected] = useState("");
  const load = async () => {
    const d = desktop();
    if (!d?.printers) return setList([]);
    const r = await d.printers();
    setList(r.printers);
    setSelected(r.selected);
  };
  useEffect(() => {
    void load(); // eslint-disable-line react-hooks/set-state-in-effect
  }, []);
  const real = (list ?? []).filter((p) => !p.virtual);
  return (
    <div className="rounded-2xl bg-raised p-4 text-[13px] shadow-soft-sm">
      <p className="font-medium">Chek printeri</p>
      <p className="mt-1 text-muted">Chek shu printerdan soʻrovsiz chiqadi. «PDF», «XPS», «OneNote» kabi faylga saqlovchi printerlar ishlatilmaydi — chekni PDF qilib saqlash kerak boʻlsa, chek oynasidagi «PDF saqlash» tugmasini bosing.</p>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Select
          value={selected}
          onChange={async (e) => {
            setSelected(e.target.value);
            await desktop()?.setPrinter?.(e.target.value);
            toast("Chek printeri saqlandi");
          }}
          className="h-10 min-w-60 flex-1"
          aria-label="Chek printeri"
        >
          <option value="">Avtomatik (asosiy printer, faylga saqlovchilarsiz)</option>
          {real.map((p) => (
            <option key={p.name} value={p.name}>
              {p.displayName || p.name}
              {p.isDefault ? " (asosiy)" : ""}
            </option>
          ))}
        </Select>
        <Button variant="soft" onClick={() => void load()}>
          Yangilash
        </Button>
        <Button
          variant="soft"
          onClick={() => {
            setTest(true);
            window.setTimeout(async () => {
              const r = await printPage();
              setTest(false);
              const err = printError(r);
              toast(err ?? `Sinov cheki: ${r.printer ?? "printer"}`, err ? "bad" : "ok");
            }, 150);
          }}
        >
          Sinov chop etish
        </Button>
      </div>
      {test && (
        <PrintArea width={settings?.pos.receiptWidth ?? 80}>
          <div style={{ textAlign: "center", fontWeight: 700 }}>{settings?.pharmacy.name}</div>
          <div style={{ textAlign: "center" }}>Sinov cheki — printer ishlayapti</div>
          <div style={{ textAlign: "center" }}>{new Date().toLocaleString("uz-UZ")}</div>
          <div style={{ height: 12 }} />
        </PrintArea>
      )}
      {list && real.length === 0 && <p className="mt-2 text-sale">Haqiqiy printer topilmadi: printerni ulang va drayverini oʻrnating.</p>}
    </div>
  );
}

const SECTIONS: { key: string; label: string; hint: string }[] = [
  { key: "kassa", label: "Kassa", hint: "Cheklar, qatorlar, qaytarishlar, smenalar, pul harakatlari" },
  { key: "klientlar", label: "Klientlar", hint: "Mijozlar, nasiya va toʻlovlar, yetkazib beruvchilar" },
  { key: "ombor", label: "Ombor", hint: "Tovarlar, narxlar, partiyalar va muddatlar, kirimlar, inventarizatsiya" },
  { key: "hisobotlar", label: "Hisobotlar", hint: "Umumiy, buxgalteriya (balans, moliyaviy natijalar), soliqlar" },
  { key: "hujjatlar", label: "Hujjatlar", hint: "Ustav, shartnomalar, litsenziyalar — fayllari bilan" },
];
const FORMATS = [
  ["xlsx", "Excel"],
  ["pdf", "PDF"],
  ["csv", "CSV"],
  ["html", "HTML"],
  ["json", "JSON"],
] as const;

type Snapshot = { name: string; size: number; at: string };
type BackupMeta = { restore: boolean; history: Snapshot[]; keep: number };
const backupSize = (size: number) => (size / 1048576).toFixed(2) + " MB";
type RestoreCheck = { bytes: number; localFiles: number; products: number; sales: number; customers: number; documents: number; lastSale: string | null };

function Backup() {
  const toast = useToast();
  const meta = useData(() => api.get<BackupMeta>("/api/backup/meta"), []);
  const local = meta.data?.restore === true;
  const latest = meta.data?.history[0];
  const [sections, setSections] = useState<string[]>(SECTIONS.map((s) => s.key));
  const [formats, setFormats] = useState<string[]>(["xlsx", "pdf", "csv"]);
  const [withDb, setWithDb] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [check, setCheck] = useState<RestoreCheck | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  const run = async (key: string, params: Record<string, string | boolean>) => {
    setBusy(key);
    try {
      await download("/api/backup/export", params, "zaxira.zip");
      if (params.db) meta.reload();
      toast("Tayyor — fayl yuklab olindi");
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };

  const snapshot = async (item?: Snapshot) => {
    if (busy) return;
    setBusy(item?.name || "snapshot");
    try {
      if (item) {
        await download("/api/backup/archive", {name: item.name}, item.name.replace(/\.db$/, ".zip"));
        toast("Nusxa yuklab olindi");
      } else {
        await api.post("/api/backup/snapshot", {});
        toast("Nusxa yaratildi va tekshirildi");
        meta.reload();
      }
    } catch(e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };

  const pick = async (f: File | null) => {
    if (busy) return;
    setFile(f);
    setCheck(null);
    setError(null);
    if (!f) return;
    setBusy("check");
    try {
      const body = new FormData();
      body.append("file", f);
      setCheck(await api.post<RestoreCheck>("/api/backup/restore/check", body));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const restore = async () => {
    if (!file || !check || busy) return;
    setBusy("restore");
    setError(null);
    try {
      const body = new FormData();
      body.append("file", file);
      await api.post("/api/backup/restore", body);
      auth.clear();
      // To'liq qayta yuklash: tiklangan bazadagi sozlama va foydalanuvchilar bilan noldan
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/login");
    } catch (e) {
      setConfirm(false);
      setError((e as Error).message);
      setBusy(null);
    }
  };

  return (
    <Card title="Zaxira va tiklash" className="xl:col-span-2">
      <ErrorNote message={meta.error} />
      {meta.loading && <Loading />}
      {meta.data && !local && <p className="mb-5 text-sm text-muted">Ushbu serverda bo‘limlar eksporti mavjud. Baza zaxirasi server orqali boshqariladi.</p>}
      {local && <section className="mb-6 space-y-4 rounded-2xl border border-line p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <p className="text-sm text-muted">Oxirgi mahalliy nusxa</p>
            <p className="mt-2 text-xl font-semibold">{latest ? formatDateTime(latest.at) : "Nusxa hali yo‘q"}</p>
            {latest && <p className="mt-1 text-sm text-muted">{backupSize(latest.size)} · baza hajmi</p>}
          </div>
          <Button disabled={!!busy} busy={busy === "snapshot"} onClick={() => snapshot()}><DatabaseBackup /> Hozir nusxa olish</Button>
        </div>
        <p className="text-sm leading-relaxed text-muted">Har kuni avtomatik nusxa olinadi. Oxirgi {meta.data?.keep} ta avtomatik nusxa saqlanadi. ZIP faylni boshqa qurilmada ham saqlang.</p>
        {latest && <details>
          <summary className="cursor-pointer font-semibold text-brass">Nusxalar tarixi ({meta.data?.history.length})</summary>
          <ul className="mt-3 max-h-72 overflow-auto" tabIndex={0}>
          {meta.data?.history.map(item => <li key={item.name} className="flex flex-wrap items-center justify-between gap-3 border-t border-line py-3">
            <div><p className="font-medium">{formatDateTime(item.at)} · {backupSize(item.size)}</p>
              <p className="mt-1 text-sm text-muted">{item.name.startsWith("auto-") ? "Avtomatik" : item.name.startsWith("oldin-tiklash") ? "Tiklashdan oldin" : "Mahalliy nusxa"}</p></div>
            <Button variant="soft" disabled={!!busy} busy={busy === item.name} onClick={() => snapshot(item)} aria-label={"ZIP nusxani yuklash " + item.name}><Download /> ZIP</Button>
          </li>)}
          </ul>
        </details>}
      </section>}
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="flex flex-col gap-4">
          {local && <div className="rounded-2xl bg-raised p-4 shadow-soft-sm">
            <p className="text-[14px] font-medium">Bitta tugma — toʻliq zaxira</p>
            <p className="mt-1 text-[13px] text-muted">Hamma boʻlim (Excel, PDF, CSV) va bazaning toʻliq nusxasi — bitta ZIP faylda. Shu faylni yangi kompyuterdagi Ubox POS’ga «Zaxiradan tiklash» orqali yuklasangiz, ish qayerda toʻxtagan boʻlsa — oʻsha yerdan davom etadi.</p>
            <div className="mt-3 flex justify-end">
              <Button busy={busy === "full"} disabled={!!busy} onClick={() => run("full", { db: true, formats: "xlsx,pdf,csv" })}>
                <DatabaseBackup /> Toʻliq zaxirani yuklab olish
              </Button>
            </div>
          </div>}
          <div>
            <p className="mb-2 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">Eksport bo‘limlari</p>
            <div className="flex flex-col gap-2.5">
              {SECTIONS.map((sec) => (
                <div key={sec.key} className="flex items-center justify-between gap-3">
                  <Toggle checked={sections.includes(sec.key)} onChange={() => setSections((s) => toggle(s, sec.key))} label={sec.label} hint={sec.hint} />
                  <Button variant="ghost" className="h-9 shrink-0 px-3 text-[13px]" busy={busy === sec.key} disabled={!!busy || !formats.length} onClick={() => run(sec.key, { sections: sec.key, formats: formats.join(",") })}>
                    Faqat shu
                  </Button>
                </div>
              ))}
            </div>
          </div>
          <div>
            <p className="mb-2 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">Formatlar</p>
            <div className="flex flex-wrap gap-x-5 gap-y-2.5">
              {FORMATS.map(([k, label]) => (
                <Toggle key={k} checked={formats.includes(k)} onChange={() => setFormats((s) => toggle(s, k))} label={label} />
              ))}
            </div>
          </div>
          {local && <Toggle checked={withDb} onChange={setWithDb} label="Bazaning toʻliq nusxasini ham qoʻshish" hint="Tiklash va boshqa kompyuterga koʻchirish uchun kerak" />}
          <div className="flex justify-end">
            <Button
              variant="soft"
              busy={busy === "custom"}
              disabled={!!busy || !sections.length || !formats.length}
              onClick={() => run("custom", { sections: sections.join(","), formats: formats.join(","), db: local && withDb })}
            >
              <Download /> Tanlanganlarni yuklab olish
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-4">
          {local && <div className="rounded-2xl bg-raised p-4 shadow-soft-sm">
            <p className="text-[14px] font-medium">Zaxiradan tiklash (import)</p>
            <p className="mt-1 text-[13px] text-muted">Toʻliq zaxira paketini (.zip) yoki baza faylini (.db) tanlang. Hozirgi maʼlumotlar tanlangan nusxa bilan almashtiriladi — oldin ular avtomatik «oldin-tiklash» nusxasi boʻlib saqlanadi. Tiklangach hamma qayta kiradi (login va parollar nusxadagidek).</p>
            <label className={buttonStyles("soft", "mt-3 cursor-pointer")}>
              <Upload /> Faylni tanlash
              <input type="file" disabled={!!busy} accept=".zip,.db" className="sr-only" onChange={(e) => { void pick(e.target.files?.[0] ?? null); e.target.value = ""; }} />
            </label>
            {file && <p className="mt-2 truncate text-[13px]">{file.name}</p>}
            {busy === "check" && <p className="mt-2 text-[13px] text-muted">Tekshirilmoqda…</p>}
            {check && (
              <div className="mt-3 rounded-xl border border-line p-3 text-[13px]">
                <p className="font-medium text-ok">Baza tekshirildi · {backupSize(check.bytes)}</p>
                {check.localFiles > 0 && <p className="mt-2 text-warn">{check.localFiles} ta fayl shu qurilmadan olinadi. Boshqa qurilmaga to‘liq ZIP kerak.</p>}
                <p className="mt-1 text-muted">
                  {check.products} ta tovar · {check.sales} ta chek · {check.customers} ta mijoz · {check.documents} ta hujjat
                  {check.lastSale ? ` · oxirgi sotuv ${formatDateTime(check.lastSale)}` : ""}
                </p>
                <div className="mt-3 flex justify-end">
                  <Button variant="danger" disabled={!!busy} onClick={() => setConfirm(true)}>
                    Shu nusxadan tiklash
                  </Button>
                </div>
              </div>
            )}
            <div className="mt-2">
              <ErrorNote message={error} />
            </div>
          </div>}
          <div className="flex justify-end">
            <Link href="/download" className={buttonStyles("ghost")}>
              <MonitorDown /> Windows ilovasini yuklab olish
            </Link>
          </div>
        </div>
      </div>
      <Confirm
        open={confirm}
        danger
        busy={busy === "restore"}
        title="Maʼlumotlar zaxiradagi bilan almashtirilsinmi?"
        text="Hozirgi baza avval «oldin-tiklash» nusxasi boʻlib saqlanadi. Tiklangach barcha foydalanuvchilar qayta kiradi."
        confirmLabel="Tiklash"
        onCancel={() => setConfirm(false)}
        onConfirm={restore}
      />
    </Card>
  );
}
