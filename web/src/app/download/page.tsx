"use client";

import { CheckCircle2, Download, HardDrive, Monitor, Printer, ScanLine, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Badge, buttonStyles, Card } from "@/components/ui";
import { api, API_URL } from "@/lib/api";
import { desktop } from "@/lib/print";

type Info = { available: false } | { available: true; fileName: string | null; version: string | null; size: number | null; updatedAt: string | null; url: string; external: boolean };

const size = (bytes: number) => (bytes >= 1024 * 1024 ? `${Math.round(bytes / 1024 / 1024)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`);
const day = (iso: string) => {
  const d = new Date(iso);
  return `${String(d.getDate()).padStart(2, "0")}.${String(d.getMonth() + 1).padStart(2, "0")}.${d.getFullYear()}`;
};

const STEPS = [
  "«Yuklab olish» tugmasini bosing va faylni saqlang.",
  "Faylni ikki marta bosing → «Keyingi» → «O'rnatish». Administrator huquqi shart emas.",
  "Windows «Kompyuteringiz himoyalangan» desa: «Qo'shimcha ma'lumot» → «Baribir ishga tushirish».",
  "Ish stolidagi «AptekaPOS» belgisini oching. Birinchi ochilishda login va parol ko'rsatiladi — yozib oling.",
  "Kirgandan keyin Sozlamalar → Profil'da parolni almashtiring, Sozlamalar → Fiskal apparat'da FM ID ni yozing.",
];

export default function DownloadPage() {
  const [info, setInfo] = useState<Info | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Windows ilovasi ichida ochilganmi (statik sahifada server tomonida — yo'q)
  const inApp = useSyncExternalStore(
    () => () => {},
    () => Boolean(desktop()),
    () => false,
  );

  useEffect(() => {
    api
      .get<Info>("/api/download/windows/info")
      .then(setInfo)
      .catch((e: Error) => setError(e.message));
  }, []);

  const href = info?.available ? (info.external ? info.url : `${API_URL}${info.url}`) : undefined;

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-8 md:py-12">
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <Link href="/" className="text-display text-[22px] tracking-[-0.03em]">
          AptekaPOS
        </Link>
        <Link href="/" className="text-[14px] text-muted underline underline-offset-4">
          Panelga qaytish
        </Link>
      </div>

      <h1 className="text-display text-[30px] md:text-[38px]">Windows ilovasi</h1>
      <p className="mt-2 max-w-xl text-[15px] text-muted">
        Kassa kompyuteriga o&apos;rnatiladi: server, panel va Telegram bot ilovaning ichida. Python, Node.js yoki brauzer sozlash shart emas — chek so&apos;rovsiz to&apos;g&apos;ridan-to&apos;g&apos;ri printerga chiqadi.
      </p>

      <Card className="mt-6">
        {inApp && (
          <p className="mb-4 flex items-center gap-2 text-[14px] text-ok">
            <CheckCircle2 className="size-4" /> Siz allaqachon AptekaPOS ilovasidasiz.
          </p>
        )}
        {!info && !error && <p className="text-[14px] text-muted">Tekshirilmoqda…</p>}
        {error && (
          <div className="flex flex-wrap items-center justify-between gap-4 text-[14px]">
            <p className="text-muted">Ma&apos;lumotni olib bo&apos;lmadi ({error}). To&apos;g&apos;ridan-to&apos;g&apos;ri yuklab ko&apos;ring:</p>
            <a href={`${API_URL}/api/download/windows`} className={buttonStyles("primary", "h-12 gap-2 px-6 text-[15px]")}>
              <Download className="size-5" /> Yuklab olish
            </a>
          </div>
        )}
        {info && !info.available && (
          <div className="text-[14px]">
            <p className="font-medium">O&apos;rnatuvchi hali serverga qo&apos;yilmagan.</p>
            <p className="mt-1 text-muted">
              Dasturchi uchun: <code>desktop\build.ps1</code> ni ishga tushiring — tayyor <code>AptekaPOS-Setup-*.exe</code> avtomatik ravishda <code>backend\downloads</code> papkasiga qo&apos;yiladi va shu sahifada paydo bo&apos;ladi. Yoki
              server <code>.env</code> faylida <code>DESKTOP_DOWNLOAD_URL</code> ga yuklab olish havolasini yozing.
            </p>
          </div>
        )}
        {info?.available && (
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-title text-[18px]">AptekaPOS uchun Windows</span>
                {info.version && <Badge tone="ink">v{info.version}</Badge>}
              </div>
              <p className="mt-1 text-[13px] text-muted">
                Windows 10/11, 64-bit
                {info.size ? ` · ${size(info.size)}` : ""}
                {info.updatedAt ? ` · ${day(info.updatedAt)}` : ""}
              </p>
            </div>
            <a href={href} download={info.fileName ?? undefined} className={buttonStyles("primary", "h-12 gap-2 px-6 text-[15px]")}>
              <Download className="size-5" /> Yuklab olish
            </a>
          </div>
        )}
      </Card>

      <Card className="mt-4" title="O'rnatish">
        <ol className="flex flex-col gap-3 text-[14px]">
          {STEPS.map((s, i) => (
            <li key={i} className="flex gap-3">
              <span className="neu-inset text-price grid size-7 shrink-0 place-items-center rounded-full text-[13px]">{i + 1}</span>
              <span className="pt-1">{s}</span>
            </li>
          ))}
        </ol>
      </Card>

      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Card title="Kerak bo'ladi">
          <ul className="flex flex-col gap-2.5 text-[14px]">
            <li className="flex gap-2">
              <Monitor className="mt-0.5 size-4 shrink-0 text-muted" /> Windows 10 yoki 11 (64-bit)
            </li>
            <li className="flex gap-2">
              <Printer className="mt-0.5 size-4 shrink-0 text-muted" /> Chek printeri Windows&apos;da asosiy (default) printer qilib belgilangan
            </li>
            <li className="flex gap-2">
              <ScanLine className="mt-0.5 size-4 shrink-0 text-muted" /> QR-kod o&apos;qiy oladigan 2D skaner (ERA cheki uchun)
            </li>
          </ul>
        </Card>
        <Card title="Ma'lumotlar">
          <ul className="flex flex-col gap-2.5 text-[14px]">
            <li className="flex gap-2">
              <HardDrive className="mt-0.5 size-4 shrink-0 text-muted" />
              <span>
                Baza, kunlik zaxiralar va sozlamalar <code>%APPDATA%\AptekaPOS</code> da — yangilasangiz yoki qayta o&apos;rnatsangiz ham saqlanadi.
              </span>
            </li>
            <li className="flex gap-2">
              <ShieldAlert className="mt-0.5 size-4 shrink-0 text-muted" />
              <span>
                Avval boshqa usulda ishlagan bo&apos;lsangiz: ilovada <b>Alt → Fayl → Zaxira nusxadan tiklash</b> orqali eski <code>aptekapos.db</code> ni tanlang.
              </span>
            </li>
          </ul>
        </Card>
      </div>

      <p className="mt-6 text-[13px] text-muted">Yangilash: yangi o&apos;rnatuvchini yuklab, eski ilova ustidan o&apos;rnating — ma&apos;lumotlar joyida qoladi.</p>
    </main>
  );
}
