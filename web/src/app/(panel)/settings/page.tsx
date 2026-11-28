"use client";

import { useEffect, useState } from "react";
import { DatabaseBackup, Download, MonitorDown, Save, Upload } from "lucide-react";
import Link from "next/link";
import { api, auth, download, type Settings, type User } from "@/lib/api";
import { desktop, printError, printPage, type PrinterInfo } from "@/lib/print";
import { roleLabel, useSession } from "@/lib/session";
import { formatDateTime } from "@/lib/utils";
import { PrintArea } from "@/components/receipt";
import { TelegramIcon } from "@/components/telegram-icon";
import { telegramConfig, telegramSignIn } from "@/lib/telegram";
import { Button, buttonStyles, Card, Confirm, ErrorNote, Field, Input, MoneyInput, PageHeader, Segmented, Select, Textarea, Toggle, useToast } from "@/components/ui";

type Group = keyof Settings;

export default function SettingsPage() {
  const { me, settings, can, reload } = useSession();
  const owner = can("settings-write");
  return (
    <>
      <PageHeader title="Sozlamalar" description={owner ? "Apteka rekvizitlari, soliq rejimi, kassa, ombor, bildirishnomalar va fiskal apparat" : "Profilingiz, parol va PIN kod"} />
      <div className="grid gap-6 xl:grid-cols-2">
        <Profile />
        {owner && settings && (
          <>
            <Pharmacy value={settings.pharmacy} onSaved={reload} />
            <Tax value={settings.tax} onSaved={reload} />
            <Pos value={settings.pos} onSaved={reload} />
            <StockCustomers stock={settings.stock} customers={settings.customers} onSaved={reload} />
            <Notify value={settings.notify} onSaved={reload} />
            <Fiscal value={settings.fiscal} onSaved={reload} />
            {settings.telegram && <TelegramLogin value={settings.telegram} onSaved={reload} />}
            <Backup />
          </>
        )}
      </div>
      {!owner && me && <p className="mt-6 text-[13px] text-muted">Rolingiz: {roleLabel[me.role]}. Apteka sozlamalarini faqat egasi oʻzgartiradi.</p>}
    </>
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

const num = (v: string) => Number(v.replace(",", ".").replace(/[^\d.]/g, "")) || 0;

function Profile() {
  const { me, setMe } = useSession();
  const toast = useToast();
  const [name, setName] = useState(me?.fullName ?? "");
  const [phone, setPhone] = useState(me?.phone ?? "");
  const [login, setLogin] = useState({ username: me?.username ?? "", password: "" });
  const [pw, setPw] = useState({ current: "", next: "" });
  const [pin, setPin] = useState({ password: "", pin: "" });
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
        <div className="grid grid-cols-2 gap-3">
          <Field label="F.I.Sh.">
            <Input value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Telefon">
            <Input value={phone} onChange={(e) => setPhone(e.target.value)} />
          </Field>
        </div>
        <div className="flex justify-end">
          <Button variant="soft" onClick={() => run(async () => setMe(await api.patch<User>("/api/auth/me", { fullName: name, phone })), "Profil saqlandi")}>
            Saqlash
          </Button>
        </div>
        <TelegramLink />
        <p className="mt-2 text-[14px] font-medium">Loginni almashtirish</p>
        <div className="grid grid-cols-2 gap-3">
          <Input placeholder="Yangi login (lotin harf, raqam)" value={login.username} onChange={(e) => setLogin({ ...login, username: e.target.value })} autoComplete="username" />
          <Input type="password" placeholder="Parolingiz" value={login.password} onChange={(e) => setLogin({ ...login, password: e.target.value })} autoComplete="current-password" />
        </div>
        <div className="flex justify-end">
          <Button
            variant="soft"
            disabled={!login.password || !/^[A-Za-z0-9_.-]{3,60}$/.test(login.username.trim()) || login.username.trim() === me?.username}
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
        <div className="grid grid-cols-2 gap-3">
          <Input type="password" placeholder="Joriy parol" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} autoComplete="current-password" />
          <Input type="password" placeholder="Yangi parol (kamida 8 belgi)" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} autoComplete="new-password" />
        </div>
        <div className="flex justify-end">
          <Button
            variant="soft"
            disabled={!pw.current || pw.next.length < 8}
            onClick={() =>
              run(async () => {
                const r = await api.post<{ accessToken: string }>("/api/auth/me/password", { currentPassword: pw.current, newPassword: pw.next });
                auth.set(r.accessToken);
                setPw({ current: "", next: "" });
              }, "Parol almashtirildi")
            }
          >
            Parolni almashtirish
          </Button>
        </div>
        <p className="mt-2 text-[14px] font-medium">PIN kod {me?.hasPin ? "(oʻrnatilgan)" : "(yoʻq)"}</p>
        <div className="grid grid-cols-2 gap-3">
          <Input type="password" placeholder="Parolingiz" value={pin.password} onChange={(e) => setPin({ ...pin, password: e.target.value })} autoComplete="current-password" />
          <Input inputMode="numeric" type="password" placeholder="Yangi PIN (4–8 raqam)" value={pin.pin} onChange={(e) => setPin({ ...pin, pin: e.target.value.replace(/\D/g, "").slice(0, 8) })} autoComplete="off" />
        </div>
        <div className="flex justify-end">
          <Button
            variant="soft"
            disabled={!pin.password || pin.pin.length < 4}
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
        <ErrorNote message={error} />
      </div>
    </Card>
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
  if (!enabled || !me) return null;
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
          <span className="block text-[14px] font-medium">Telegram orqali kirish</span>
          <span className="block text-[12px] text-muted">{me.telegramId ? `Biriktirilgan: ID ${me.telegramId}` : "Biriktirilmagan — parolsiz kirish uchun ulang"}</span>
        </span>
      </span>
      <Button variant="soft" busy={busy} onClick={link}>
        {me.telegramId ? "Boshqa akkaunt" : "Telegram'ni ulash"}
      </Button>
    </div>
  );
}

function TelegramLogin({ value, onSaved }: { value: Settings["telegram"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("telegram", value, onSaved);
  return (
    <Card title="Telegram orqali kirish (OpenID)">
      <p className="-mt-2 mb-4 text-[13px] text-muted">
        @BotFather → botingiz → <b>Login Widget</b>: Client ID va Client Secret shu yerga. «Allowed URLs» ga panel manzili va qaytish manzili (<code className="text-[12px]">…/login/telegram/</code>) qoʻshilgan boʻlsin. Server .env dagi TELEGRAM_CLIENT_ID / TELEGRAM_CLIENT_SECRET ustun turadi.
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Client ID (bot ID)">
          <Input value={f.clientId} onChange={(e) => set("clientId", e.target.value.replace(/\D/g, ""))} inputMode="numeric" placeholder="9078925086" />
        </Field>
        <Field label="Client Secret">
          <Input type="password" value={f.clientSecret} onChange={(e) => set("clientSecret", e.target.value)} autoComplete="off" />
        </Field>
      </div>
      {footer}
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
      <Segmented
        label="Rejim"
        value={f.regime}
        onChange={(v) => set("regime", v)}
        options={[
          { value: "turnover", label: "Aylanma soliq" },
          { value: "vat", label: "QQS + foyda soligʻi" },
        ]}
      />
      <p className="mt-3 text-[13px] text-muted">
        {f.regime === "turnover"
          ? "Kichik biznes: tushumdan foiz. QQS va foyda soligʻi toʻlanmaydi."
          : "Umumbelgilangan tartib: sotuvdagi QQS − kirimdagi QQS byudjetga; foydadan foyda soligʻi."}
      </p>
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3">
        {f.regime === "turnover" ? (
          <Field label="Aylanma soliq, %">
            <Input inputMode="decimal" value={f.turnoverRate} onChange={(e) => set("turnoverRate", num(e.target.value))} />
          </Field>
        ) : (
          <>
            <Field label="QQS, %">
              <Input inputMode="decimal" value={f.vatRate} onChange={(e) => set("vatRate", num(e.target.value))} />
            </Field>
            <Field label="Foyda soligʻi, %">
              <Input inputMode="decimal" value={f.profitRate} onChange={(e) => set("profitRate", num(e.target.value))} />
            </Field>
          </>
        )}
        <Field label="JShDS, %">
          <Input inputMode="decimal" value={f.pitRate} onChange={(e) => set("pitRate", num(e.target.value))} />
        </Field>
        <Field label="Ijtimoiy soliq, %">
          <Input inputMode="decimal" value={f.socialRate} onChange={(e) => set("socialRate", num(e.target.value))} />
        </Field>
      </div>
      <p className="mt-3 text-[12px] text-muted">Stavkalar qonunchilikka qarab oʻzgarishi mumkin — buxgalteringiz bilan tekshiring. Rejim oʻzgarsa, keyingi hisob-kitoblar yangi rejim boʻyicha boʻladi.</p>
      {footer}
    </Card>
  );
}

function Pos({ value, onSaved }: { value: Settings["pos"]; onSaved: () => void }) {
  const { f, set, footer } = useGroup("pos", value, onSaved);
  return (
    <Card title="Kassa">
      <div className="flex flex-col gap-4">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Kassir chegirmasi limiti, %" hint="Undan oshsa — ega/menejer PIN kodi">
            <Input inputMode="numeric" value={f.cashierMaxDiscountPct} onChange={(e) => set("cashierMaxDiscountPct", num(e.target.value))} />
          </Field>
          <Field label="Qaytarish muddati, kun" hint="Keyin faqat ega qaytara oladi">
            <Input inputMode="numeric" value={f.returnDays} onChange={(e) => set("returnDays", num(e.target.value))} />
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
        {desktop() ? (
          <ReceiptPrinter />
        ) : (
          <div className="rounded-2xl bg-raised p-4 text-[13px] shadow-soft-sm">
            <p className="font-medium">Chek printerini ulash (brauzer)</p>
            <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted">
              <li>Printerni (58 yoki 80 mm termoprinter) kompyuterga ulang va drayverini oʻrnating.</li>
              <li>Windows sozlamalarida uni <b className="text-ink">asosiy (default) printer</b> qilib belgilang.</li>
              <li>Kassani <b className="text-ink">«Kassa.bat»</b> fayli orqali oching yoki Windows ilovasini oʻrnating: shunda chek soʻrovsiz, darhol printerdan chiqadi.</li>
            </ol>
          </div>
        )}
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
          <Input inputMode="numeric" value={s.f.expiryWarnDays} onChange={(e) => s.set("expiryWarnDays", num(e.target.value))} />
        </Field>
        <Field label="Standart ustama, %" hint="Kirimda narx taklifi">
          <Input inputMode="numeric" value={s.f.defaultMarkupPct} onChange={(e) => s.set("defaultMarkupPct", num(e.target.value))} />
        </Field>
        <Field label="Narxni yaxlitlash, soʻm">
          <Input inputMode="numeric" value={s.f.priceRound} onChange={(e) => s.set("priceRound", num(e.target.value))} />
        </Field>
      </div>
      {s.footer}
      <div className="mt-2 grid grid-cols-2 gap-3 border-t border-line pt-5">
        <Field label="Umumiy nasiya limiti" hint="0 — cheklanmagan">
          <MoneyInput value={c.f.defaultCreditLimit} onValue={(v) => c.set("defaultCreditLimit", v)} />
        </Field>
        <Field label="Qarz muddati, kun" hint="Oʻtsa — «muddati oʻtgan»">
          <Input inputMode="numeric" value={c.f.overdueDays} onChange={(e) => c.set("overdueDays", num(e.target.value))} />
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

type RestoreCheck = { products: number; sales: number; customers: number; documents: number; lastSale: string | null };

function Backup() {
  const toast = useToast();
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
      toast("Tayyor — fayl yuklab olindi");
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(null);
    }
  };

  const pick = async (f: File | null) => {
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
    if (!file) return;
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
    <Card title="Zaxira: yuklab olish va tiklash" className="xl:col-span-2">
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <div className="rounded-2xl bg-raised p-4 shadow-soft-sm">
            <p className="text-[14px] font-medium">Bitta tugma — toʻliq zaxira</p>
            <p className="mt-1 text-[13px] text-muted">Hamma boʻlim (Excel, PDF, CSV) va bazaning toʻliq nusxasi — bitta ZIP faylda. Shu faylni yangi kompyuterdagi Ubox POS’ga «Zaxiradan tiklash» orqali yuklasangiz, ish qayerda toʻxtagan boʻlsa — oʻsha yerdan davom etadi.</p>
            <div className="mt-3 flex justify-end">
              <Button busy={busy === "full"} disabled={!!busy} onClick={() => run("full", { db: true, formats: "xlsx,pdf,csv" })}>
                <DatabaseBackup /> Toʻliq zaxirani yuklab olish
              </Button>
            </div>
          </div>
          <div>
            <p className="mb-2 text-[12px] font-medium tracking-[0.06em] text-muted uppercase">Yoki tanlab: boʻlimlar</p>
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
          <Toggle checked={withDb} onChange={setWithDb} label="Bazaning toʻliq nusxasini ham qoʻshish" hint="Tiklash va boshqa kompyuterga koʻchirish uchun kerak" />
          <div className="flex justify-end">
            <Button
              variant="soft"
              busy={busy === "custom"}
              disabled={!!busy || !sections.length || (!formats.length && !withDb)}
              onClick={() => run("custom", { sections: sections.join(","), formats: formats.join(","), db: withDb })}
            >
              <Download /> Tanlanganlarni yuklab olish
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-4">
          <div className="rounded-2xl bg-raised p-4 shadow-soft-sm">
            <p className="text-[14px] font-medium">Zaxiradan tiklash (import)</p>
            <p className="mt-1 text-[13px] text-muted">Toʻliq zaxira paketini (.zip) yoki baza faylini (.db) tanlang. Hozirgi maʼlumotlar tanlangan nusxa bilan almashtiriladi — oldin ular avtomatik «oldin-tiklash» nusxasi boʻlib saqlanadi. Tiklangach hamma qayta kiradi (login va parollar nusxadagidek).</p>
            <label className={buttonStyles("soft", "mt-3 cursor-pointer")}>
              <Upload /> Faylni tanlash
              <input type="file" accept=".zip,.db" className="hidden" onChange={(e) => void pick(e.target.files?.[0] ?? null)} />
            </label>
            {file && <p className="mt-2 truncate text-[13px]">{file.name}</p>}
            {busy === "check" && <p className="mt-2 text-[13px] text-muted">Tekshirilmoqda…</p>}
            {check && (
              <div className="mt-3 rounded-xl border border-line p-3 text-[13px]">
                <p className="font-medium text-ok">Nusxa butun va yaroqli</p>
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
          </div>
          <p className="text-[13px] text-muted">Server har kuni avtomatik nusxa oladi (oxirgi 30 kun). Shunga qaramay haftasiga bir marta toʻliq zaxirani flesh yoki bulutga saqlab qoʻying.</p>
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
