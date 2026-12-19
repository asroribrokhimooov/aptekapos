"use client";

import { useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, auth, type Role, type Settings, type User } from "@/lib/api";

/** Bo'limlar: backenddagi rollar siyosatining panel uchun nusxasi (asosiy tekshiruv backendda). */
export type Area =
  | "dashboard"
  | "pos"
  | "sales"
  | "products"
  | "products-write"
  | "stock"
  | "stock-write"
  | "stock-docs"
  | "purchases"
  | "suppliers"
  | "customers"
  | "shifts"
  | "cash"
  | "payroll"
  | "reports"
  | "accounting"
  | "taxes"
  | "audit"
  | "staff"
  | "settings"
  | "settings-write"
  | "documents";

const ALL: Role[] = ["owner", "manager", "accountant", "storekeeper", "cashier"];
const MANAGE: Role[] = ["owner", "manager"];
const FINANCE: Role[] = ["owner", "manager", "accountant"];
const STOCK: Role[] = ["owner", "manager", "storekeeper"];

const rules: Record<Area, Role[]> = {
  dashboard: ALL,
  pos: ["owner", "manager", "cashier"],
  sales: ["owner", "manager", "cashier", "accountant"],
  products: ALL,
  "products-write": STOCK,
  stock: ALL,
  "stock-write": STOCK,
  "stock-docs": [...STOCK, "accountant"], // ko'rish: buxgalter ham (backend: COSTS)
  purchases: [...STOCK, "accountant"],
  suppliers: [...STOCK, "accountant"],
  customers: ["owner", "manager", "cashier", "accountant"],
  shifts: ["owner", "manager", "accountant", "cashier"],
  cash: [...FINANCE, "cashier"],
  payroll: ["owner", "accountant"],
  reports: FINANCE,
  accounting: ["owner", "accountant"],
  taxes: ["owner", "accountant"],
  audit: MANAGE,
  staff: ["owner"],
  settings: ALL,
  "settings-write": ["owner"],
  documents: FINANCE,
};

export const roleLabel: Record<Role, string> = { owner: "Egasi", manager: "Menejer", accountant: "Buxgalter", storekeeper: "Omborchi", cashier: "Kassir" };
export const roleHint: Record<Role, string> = {
  owner: "Hamma narsa: xodimlar, sozlamalar, buxgalteriya, soliqlar",
  manager: "Kassa, ombor, kirim, hisobotlar, jurnal; chegirma va qaytarishga ruxsat beradi",
  accountant: "Pul, kirimlar, hisobotlar, buxgalteriya, soliqlar, ish haqi",
  storekeeper: "Tovarlar, kirim, ombor, hisobdan chiqarish, inventarizatsiya",
  cashier: "Kassa: sotuv, smena, mijoz qarzini qabul qilish, xarajat",
};

export const allowed = (role: Role | undefined, area: Area) => Boolean(role && rules[area].includes(role));

type SessionValue = {
  me: User | null;
  settings: Settings | null;
  setMe: (me: User) => void;
  can: (area: Area) => boolean;
  reload: () => void;
};

const SessionContext = createContext<SessionValue>({ me: null, settings: null, setMe: () => {}, can: () => false, reload: () => {} });

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [me, setMe] = useState<User | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [version, setVersion] = useState(0);

  // «Eslab qolingan» sessiya: faol foydalanuvchining tokeni o'zi uzayadi (server 12 soatdan keyin yangisini beradi)
  useEffect(() => {
    const switched = (e: StorageEvent) => {
      if ((e.key === auth.key || e.key === null) && !sessionStorage.getItem(auth.key)) window.location.reload();
    };
    window.addEventListener("storage", switched);
    const renew = () => {
      const original = auth.get();
      return api.post<{ refreshed: boolean; accessToken?: string }>("/api/auth/refresh").then(
        (r) => original && auth.get() === original && r.refreshed && r.accessToken && auth.set(r.accessToken),
        () => {},
      );
    };
    renew();
    const t = window.setInterval(renew, 60 * 60 * 1000);
    return () => { window.clearInterval(t); window.removeEventListener("storage", switched); };
  }, []);

  useEffect(() => {
    let alive = true;
    api.get<User>("/api/auth/me").then((data) => {
      if (!alive) return;
      // Telegram orqali birinchi kirish: login va parol yaratilmaguncha panel ochilmaydi
      if (data.setupRequired) router.replace("/login/setup/");
      else { setMe(data); setError(""); }
    }, (e: Error) => { if (alive) setError(e.message); });
    api.get<Settings>("/api/settings").then(
      (data) => alive && setSettings(data),
      (e: Error) => { if (alive) setError(e.message); },
    );
    return () => {
      alive = false;
    };
  }, [version, router]);

  const can = useCallback((area: Area) => allowed(me?.role, area), [me]);
  const reload = useCallback(() => setVersion((v) => v + 1), []);

  if (!me || !settings) return (
    <main className="grid min-h-dvh place-items-center p-6 text-center">
      {error ? <div role="alert"><p>{error}</p><button type="button" className="control-primary mt-4 rounded-xl px-5 py-3" onClick={reload}>Qayta yuklash</button></div>
        : <p role="status">Hisob yuklanmoqda…</p>}
    </main>
  );
  return <SessionContext.Provider value={{ me, settings, setMe, can, reload }}>{children}</SessionContext.Provider>;
}

export const useSession = () => useContext(SessionContext);
