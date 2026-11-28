"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import {
  ArrowLeftRight,
  BarChart3,
  BookOpenCheck,
  Boxes,
  ClipboardList,
  Ellipsis,
  FileText,
  FolderLock,
  Landmark,
  LayoutGrid,
  Lock,
  LogOut,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  PackagePlus,
  Pill,
  Receipt,
  ScrollText,
  Settings,
  ShieldCheck,
  ShoppingCart,
  Sun,
  Timer,
  Truck,
  Users,
  Wallet,
  X,
  type LucideIcon,
} from "lucide-react";
import { auth } from "@/lib/api";
import { SessionProvider, roleLabel, useSession, type Area } from "@/lib/session";
import { cn } from "@/lib/utils";
import { ToastProvider } from "@/components/ui";

type NavItem = { href: string; label: string; icon: LucideIcon; area: Area };

const groups: { title: string; items: NavItem[] }[] = [
  {
    title: "Savdo",
    items: [
      { href: "/pos", label: "Kassa", icon: ShoppingCart, area: "pos" },
      { href: "/", label: "Umumiy", icon: LayoutGrid, area: "dashboard" },
      { href: "/sales", label: "Cheklar", icon: Receipt, area: "sales" },
      { href: "/shifts", label: "Smenalar", icon: Timer, area: "shifts" },
      { href: "/customers", label: "Mijozlar va nasiya", icon: Users, area: "customers" },
    ],
  },
  {
    title: "Ombor",
    items: [
      { href: "/products", label: "Tovarlar", icon: Pill, area: "products" },
      { href: "/stock", label: "Qoldiq va muddat", icon: Boxes, area: "stock" },
      { href: "/purchases", label: "Kirimlar", icon: PackagePlus, area: "purchases" },
      { href: "/writeoffs", label: "Hisobdan chiqarish", icon: ArrowLeftRight, area: "stock-write" },
      { href: "/counts", label: "Inventarizatsiya", icon: ClipboardList, area: "stock-write" },
      { href: "/suppliers", label: "Yetkazib beruvchilar", icon: Truck, area: "suppliers" },
    ],
  },
  {
    title: "Moliya",
    items: [
      { href: "/cash", label: "Pul va xarajatlar", icon: Wallet, area: "cash" },
      { href: "/reports", label: "Hisobotlar", icon: BarChart3, area: "reports" },
      { href: "/accounting", label: "Buxgalteriya", icon: BookOpenCheck, area: "accounting" },
      { href: "/taxes", label: "Soliqlar", icon: Landmark, area: "taxes" },
      { href: "/payroll", label: "Ish haqi", icon: FileText, area: "payroll" },
    ],
  },
  {
    title: "Boshqaruv",
    items: [
      { href: "/documents", label: "Hujjatlar", icon: FolderLock, area: "documents" },
      { href: "/audit", label: "Jurnal", icon: ScrollText, area: "audit" },
      { href: "/staff", label: "Xodimlar", icon: ShieldCheck, area: "staff" },
      { href: "/settings", label: "Sozlamalar", icon: Settings, area: "settings" },
    ],
  },
];

const allItems = groups.flatMap((g) => g.items);
const MOBILE_MAIN = ["/pos", "/", "/products", "/sales"];

const subscribe = () => () => {};
const SIDEBAR_KEY = "aptekapos-sidebar";

type SidebarPref = { main: boolean; pos: boolean }; // true — yig'ilgan (faqat ikonkalar)

function readSidebar(): SidebarPref {
  try {
    const raw = JSON.parse(localStorage.getItem(SIDEBAR_KEY) || "{}");
    return { main: raw.main === true, pos: raw.pos !== false };
  } catch {
    return { main: false, pos: true };
  }
}

function useSignedIn() {
  return useSyncExternalStore(subscribe, () => Boolean(auth.get()), () => false);
}

export default function PanelLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const signedIn = useSignedIn();
  useEffect(() => {
    if (!auth.get()) router.replace("/login");
  }, [router]);

  if (!signedIn) return <div className="min-h-dvh" />;
  return (
    <SessionProvider>
      <ToastProvider>
        <Shell>{children}</Shell>
      </ToastProvider>
    </SessionProvider>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { me, can, settings } = useSession();
  const [more, setMore] = useState(false);
  const [sidebar, setSidebar] = useState<SidebarPref>(readSidebar);

  const active = (href: string) => (href === "/" ? pathname === "/" : pathname.startsWith(href));
  // Rol aniqlanmaguncha menyu ko'rsatilmaydi (kassirga bir lahzaga barcha bo'limlar ko'rinib qolmasin)
  const visible = (item: NavItem) => !!me && can(item.area);
  const current = allItems.filter((i) => active(i.href)).sort((a, b) => b.href.length - a.href.length)[0];
  const blocked = Boolean(me && current && !can(current.area));
  const pos = pathname.startsWith("/pos");
  const slim = pos ? sidebar.pos : sidebar.main;
  const toggleSidebar = () =>
    setSidebar((prev) => {
      const next = { ...prev, [pos ? "pos" : "main"]: !slim };
      try {
        localStorage.setItem(SIDEBAR_KEY, JSON.stringify(next));
      } catch {}
      return next;
    });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        document.getElementById("sidebar-toggle")?.click();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const logout = () => {
    auth.clear();
    router.replace("/login");
  };

  const mobileMain = allItems.filter((i) => MOBILE_MAIN.includes(i.href) && visible(i));
  const mobileMore = allItems.filter((i) => !MOBILE_MAIN.includes(i.href) && visible(i));
  // Sidebar tepasida doim dastur nomi; dorixona nomi sozlamalarda va chekda qoladi
  const brand = "Ubox POS";
  const pharmacyName = settings?.pharmacy.name;

  return (
    <div className={cn("mx-auto flex min-h-dvh", pos ? "max-w-none" : "max-w-[1560px]")}>
      <aside className={cn("sticky top-0 hidden h-dvh shrink-0 flex-col p-5 transition-[width] duration-200 ease-[var(--ease-calm)] lg:flex", slim ? "w-[76px] items-center px-2" : "w-[256px]")}>
        <div className={cn("flex items-center gap-2", slim ? "flex-col" : "justify-between")}>
          <Link href="/" className={cn("text-display min-w-0 truncate px-3 text-[21px] tracking-[-0.03em]", slim && "px-0")} title={pharmacyName ? `${brand} · ${pharmacyName}` : brand}>
            {slim ? <Image src="/logo.png" alt="Ubox POS" width={44} height={44} className="size-11 object-contain" /> : (
              <span className="flex min-w-0 items-center gap-2">
                <Image src="/logo.png" alt="" width={32} height={32} className="size-8 shrink-0 object-contain" />
                <span className="truncate">{brand}</span>
              </span>
            )}
          </Link>
          <button
            id="sidebar-toggle"
            type="button"
            onClick={toggleSidebar}
            aria-label={slim ? "Menyuni ochish" : "Menyuni yigʻish"}
            aria-expanded={!slim}
            title={`${slim ? "Menyuni ochish" : "Menyuni yigʻish"} (Ctrl+B)`}
            className="neu-press grid size-9 shrink-0 cursor-pointer place-items-center rounded-full text-muted hover:text-ink"
          >
            {slim ? <PanelLeftOpen className="size-[18px]" /> : <PanelLeftClose className="size-[18px]" />}
          </button>
        </div>
        {!slim && <p className="mt-1 px-3 text-[12px] text-muted">Savdo, ombor va buxgalteriya</p>}
        <nav className="scrollbar-none -mx-1 mt-6 flex flex-1 flex-col gap-4 overflow-y-auto px-1 pb-4" aria-label="Boʻlimlar">
          {groups.map((g) => {
            const items = g.items.filter(visible);
            if (!items.length) return null;
            return (
              <div key={g.title}>
                {!slim && <p className="mb-1 px-4 text-[11px] font-medium tracking-[0.06em] text-muted/80 uppercase">{g.title}</p>}
                <div className="flex flex-col gap-0.5">
                  {items.map(({ href, label, icon: Icon }) => (
                    <Link
                      key={href}
                      href={href}
                      title={label}
                      aria-current={active(href) ? "page" : undefined}
                      className={cn(
                        "group relative flex h-10 items-center gap-3 rounded-full text-[14px] font-medium text-muted transition-[color,background-color,box-shadow] duration-200 hover:bg-sunken/70 hover:text-ink",
                        slim ? "w-11 justify-center" : "px-4",
                        active(href) && "neu-inset text-ink",
                      )}
                    >
                      <Icon className={cn("size-[18px] shrink-0 transition-transform duration-200 group-hover:scale-110", active(href) && "text-brass")} />
                      {!slim && label}
                    </Link>
                  ))}
                </div>
              </div>
            );
          })}
        </nav>
        <div className={cn("flex flex-col gap-0.5 border-t border-line pt-3", slim && "items-center")}>
          {me && !slim && (
            <Link href="/settings" className="mb-1 flex items-center gap-3 rounded-2xl px-3 py-2 hover:bg-sunken">
              <Avatar name={me.fullName || me.username} />
              <span className="min-w-0">
                <span className="block truncate text-[13px] font-medium">{me.fullName || me.username}</span>
                <span className="block text-[12px] text-muted">{roleLabel[me.role]}</span>
              </span>
            </Link>
          )}
          <ThemeButton compact={slim} />
          <button type="button" onClick={logout} title="Chiqish" className={cn("flex h-10 cursor-pointer items-center gap-3 rounded-full text-[14px] text-muted hover:text-ink", slim ? "w-11 justify-center" : "px-4")}>
            <LogOut className="size-[18px]" /> {!slim && "Chiqish"}
          </button>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between bg-surface/85 px-4 backdrop-blur-xl lg:hidden">
          <Link href="/" className="text-display truncate text-[18px] tracking-[-0.03em]">
            {brand}
          </Link>
          <div className="flex items-center">
            <ThemeButton compact />
            {me && (
              <Link href="/settings" aria-label="Profil" className="grid size-11 place-items-center">
                <Avatar name={me.fullName || me.username} small />
              </Link>
            )}
          </div>
        </header>
        <main className={cn(pos ? "px-3 pt-3 pb-28 md:px-4 lg:pb-4" : "px-4 pt-4 pb-28 md:px-8 md:pt-8 lg:pb-12")}>
          {/* Bo'lim almashganda sahifa yumshoq paydo bo'ladi (kassa ekrani — darhol, harakatsiz) */}
          <div key={pos ? "pos" : pathname} className={pos ? undefined : "page-enter"}>
            {blocked ? <NoAccess /> : children}
          </div>
        </main>
      </div>

      <nav aria-label="Boʻlimlar" className="fixed inset-x-0 bottom-0 z-40 px-3 pb-[max(env(safe-area-inset-bottom),12px)] lg:hidden">
        <div className="neu-lg mx-auto flex max-w-md justify-between rounded-[26px] p-1.5">
          {mobileMain.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              aria-current={active(href) ? "page" : undefined}
              className={cn("flex flex-1 flex-col items-center gap-0.5 rounded-[20px] py-2 text-[10.5px] font-medium text-muted", active(href) && "neu-inset text-ink")}
            >
              <Icon className="size-5" />
              {label}
            </Link>
          ))}
          <button
            type="button"
            onClick={() => setMore(true)}
            aria-expanded={more}
            className={cn("flex flex-1 cursor-pointer flex-col items-center gap-0.5 rounded-[20px] py-2 text-[10.5px] font-medium text-muted", mobileMore.some((i) => active(i.href)) && "neu-inset text-ink")}
          >
            <Ellipsis className="size-5" />
            Yana
          </button>
        </div>
      </nav>

      {more && (
        <div className="fixed inset-0 z-50 lg:hidden" role="dialog" aria-modal="true" aria-label="Barcha boʻlimlar">
          <button type="button" aria-label="Yopish" onClick={() => setMore(false)} className="absolute inset-0 cursor-default bg-scrim" />
          <div className="absolute inset-x-0 bottom-0 max-h-[85dvh] overflow-y-auto rounded-t-[28px] bg-surface p-5 pb-[max(env(safe-area-inset-bottom),20px)]">
            <div className="mb-4 flex items-center justify-between">
              <p className="text-title text-[18px]">Boʻlimlar</p>
              <button type="button" onClick={() => setMore(false)} aria-label="Yopish" className="neu-press grid size-10 cursor-pointer place-items-center rounded-full">
                <X className="size-4" />
              </button>
            </div>
            <div className="grid grid-cols-3 gap-2">
              {mobileMore.map(({ href, label, icon: Icon }) => (
                <Link key={href} href={href} onClick={() => setMore(false)} className={cn("neu flex flex-col items-center gap-2 rounded-[20px] px-2 py-4 text-center text-[12px] font-medium", active(href) && "neu-inset")}>
                  <Icon className="size-5" />
                  {label}
                </Link>
              ))}
            </div>
            <div className="mt-4 border-t border-line pt-3">
              <button type="button" onClick={logout} className="flex h-11 cursor-pointer items-center gap-3 rounded-full px-3 text-[14px] text-sale">
                <LogOut className="size-[18px]" /> Chiqish
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function Avatar({ name, small }: { name: string; small?: boolean }) {
  const initials = name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join("");
  return (
    <span className={cn("neu-inset grid shrink-0 place-items-center rounded-full font-semibold", small ? "size-8 text-[12px]" : "size-9 text-[13px]")} aria-hidden>
      {initials || "?"}
    </span>
  );
}

function NoAccess() {
  const { me } = useSession();
  return (
    <div className="mx-auto mt-16 max-w-sm text-center">
      <span className="neu-inset mx-auto grid size-14 place-items-center rounded-full text-muted">
        <Lock className="size-6" />
      </span>
      <h1 className="text-title mt-5 text-[22px]">Bu boʻlimga ruxsat yoʻq</h1>
      <p className="mt-2 text-[14px] text-muted">Sizning rolingiz — {me ? roleLabel[me.role] : "—"}. Kerak boʻlsa, apteka egasidan ruxsat soʻrang.</p>
      <Link href={me?.role === "cashier" ? "/pos" : "/"} className="mt-6 inline-flex h-11 items-center rounded-full bg-ink px-5 text-[14px] font-medium text-inverse">
        Bosh sahifaga
      </Link>
    </div>
  );
}

function ThemeButton({ compact }: { compact?: boolean }) {
  const toggle = () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("aptekapos-theme", next);
    } catch {}
  };
  if (compact) {
    return (
      <button type="button" onClick={toggle} aria-label="Mavzuni almashtirish" className="grid size-11 cursor-pointer place-items-center text-muted">
        <Moon className="size-[18px] dark:hidden" />
        <Sun className="hidden size-[18px] dark:block" />
      </button>
    );
  }
  return (
    <button type="button" onClick={toggle} className="flex h-10 cursor-pointer items-center gap-3 rounded-full px-4 text-[14px] text-muted hover:text-ink">
      <Moon className="size-[18px] dark:hidden" />
      <Sun className="hidden size-[18px] dark:block" />
      Mavzu
    </button>
  );
}
