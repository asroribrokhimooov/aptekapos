"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import dynamic from "next/dynamic";
import { useNotices } from "@/components/notices";
import {
  Bell,
  Building2,
  ChevronsUpDown,
  ChevronDown,
  TrendingUp,
  ShoppingBasket,
  Boxes,
  ChartNoAxesCombined,
  BrainCircuit,
} from "lucide-react";
import { Fragment, Suspense, useEffect, useState, useSyncExternalStore } from "react";
import {
  BadgePercent,
  Calculator,
  CalendarClock,
  ChartColumnIncreasing,
  ClipboardCheck,
  Contact,
  Ellipsis,
  FileClock,
  FolderOpen,
  IdCardLanyard,
  LayoutDashboard,
  Lock,
  LogOut,
  Moon,
  Package,
  PackageMinus,
  PackagePlus,
  PanelLeftClose,
  PanelLeftOpen,
  ReceiptText,
  ScanBarcode,
  Settings,
  Sun,
  Truck,
  TriangleAlert,
  Wallet,
  Warehouse,
  Search,
  type LucideIcon,
} from "lucide-react";
import { api, auth, weakFlag } from "@/lib/api";
import { SessionProvider, roleLabel, useSession, type Area } from "@/lib/session";
import { cn } from "@/lib/utils";
import { anyModalOpen, Input, Modal, ToastProvider } from "@/components/ui";

const SettingsDialog = dynamic(() => import("@/components/settings-dialog"));
const spaces = [
  { name: "Savdo", icon: LayoutDashboard, groups: ["Savdo", "Ombor"] },
  { name: "Tahlil", icon: ChartNoAxesCombined, groups: ["Ubox", "Moliya"] },
  { name: "Boshqaruv", icon: Building2, groups: ["Boshqaruv"] },
];
type NavItem = { href: string; label: string; icon: LucideIcon; area: Area; keywords?: string };

const groups: { title: string; items: NavItem[] }[] = [
  {
    title: "Savdo",
    items: [
      { href: "/pos", label: "Kassa", icon: ScanBarcode, area: "pos" },
      { href: "/", label: "Umumiy", icon: LayoutDashboard, area: "dashboard" },
      { href: "/sales", label: "Cheklar", icon: ReceiptText, area: "sales" },
      { href: "/shifts", label: "Smenalar", icon: CalendarClock, area: "shifts" },
      { href: "/customers", label: "Mijozlar va nasiya", icon: Contact, area: "customers" },
    ],
  },
  {
    title: "Ombor",
    items: [
      { href: "/products", label: "Tovarlar", icon: Package, area: "products" },
      { href: "/stock", label: "Qoldiq va muddat", icon: Warehouse, area: "stock" },
      { href: "/purchases", label: "Kirimlar", icon: PackagePlus, area: "purchases" },
      { href: "/writeoffs", label: "Hisobdan chiqarish", icon: PackageMinus, area: "stock-docs" },
      { href: "/counts", label: "Inventarizatsiya", icon: ClipboardCheck, area: "stock-docs" },
      { href: "/suppliers", label: "Yetkazib beruvchilar", icon: Truck, area: "suppliers" },
    ],
  },
  {
    title: "Ubox",
    items: [
      {
        href: "/intelligence",
        label: "Intelligence",
        icon: BrainCircuit,
        area: "reports",
        keywords: "Ubox Intelligence tahlil foyda marja",
      },
      { href: "/inventory", label: "Aqlli ombor", icon: Boxes, area: "purchases", keywords: "Smart Inventory talab zaxira" },
      {
        href: "/finance",
        label: "Moliya rejasi",
        icon: TrendingUp,
        area: "reports",
        keywords: "Ubox Finance budjet byudjet pul oqimi",
      },
      {
        href: "/procurement",
        label: "Xaridlar",
        icon: ShoppingBasket,
        area: "purchases",
        keywords: "Ubox Procurement buyurtma takliflar narxlar",
      },
    ],
  },
  {
    title: "Moliya",
    items: [
      { href: "/cash", label: "Pul va xarajatlar", icon: Wallet, area: "cash" },
      { href: "/reports", label: "Hisobotlar", icon: ChartColumnIncreasing, area: "reports" },
      { href: "/accounting", label: "Buxgalteriya", icon: Calculator, area: "accounting" },
      { href: "/taxes", label: "Soliqlar", icon: BadgePercent, area: "taxes" },
    ],
  },
  {
    title: "Boshqaruv",
    items: [
      { href: "/documents", label: "Hujjatlar", icon: FolderOpen, area: "documents" },
      { href: "/audit", label: "Jurnal", icon: FileClock, area: "audit" },
      { href: "/staff", label: "Xodimlar", icon: IdCardLanyard, area: "staff" },
      { href: "/settings", label: "Sozlamalar", icon: Settings, area: "settings" },
    ],
  },
];

const allItems = groups.flatMap((g) => g.items);
const MOBILE_MAIN = ["/pos", "/", "/products", "/sales"];
// Rolga birorta asosiy bo'lim ochiq bo'lmasa (masalan, omborchiga Kassa), bo'sh joy shu ro'yxatdan to'ldiriladi
const MOBILE_FALLBACK = ["/purchases", "/writeoffs", "/counts", "/accounting", "/reports", "/cash", "/customers"];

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
  return useSyncExternalStore(
    subscribe,
    () => Boolean(auth.get()),
    () => false,
  );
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

// Shu sahifaning o‘zida boshqa bildirishnoma tanlansa filtr va tafsilotlar ham yangilanadi.
function LinkedPage({ children }: { children: React.ReactNode }) {
  const query = useSearchParams();
  return <Fragment key={query.toString()}>{children}</Fragment>;
}

const linkedPages = ["/stock", "/customers", "/sales", "/inventory", "/purchases", "/settings"];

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
      if (anyModalOpen()) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setMore(true);
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
        e.preventDefault();
        document.getElementById("sidebar-toggle")?.click();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const logout = () => {
    // Sessiya serverda ham yopiladi (token nusxasi qolgan bo'lsa ham ishlamaydi); tarmoq bo'lmasa ham chiqib ketadi
    api.post("/api/auth/logout").catch(() => {});
    auth.clear();
    router.replace("/login");
  };

  // Har bo'limning o'z sarlavhasi: brauzer tablari va tarixda adashmaslik uchun
  useEffect(() => {
    document.title = current ? `${current.label} — Ubox POS` : "Ubox POS — veterinariya aptekasi";
  }, [current]);

  const weak = useSyncExternalStore(weakFlag.subscribe, weakFlag.get, () => false);
  const mustChange = Boolean(me?.mustChangePassword) || weak;

  const mobileHrefs = [...MOBILE_MAIN, ...MOBILE_FALLBACK]
    .filter((h) => allItems.some((i) => i.href === h && visible(i)))
    .slice(0, 4);
  const mobileMain = mobileHrefs.map((h) => allItems.find((i) => i.href === h)!);
  const mobileMore = allItems.filter((i) => !mobileHrefs.includes(i.href) && visible(i));
  // Sidebar tepasida doim dastur nomi; dorixona nomi sozlamalarda va chekda qoladi
  const brand = "Ubox POS";
  const pharmacyName = settings?.pharmacy.name;
  const [config, setConfig] = useState<string | null>(null);
  const [menu, setMenu] = useState<"team" | "person" | null>(null);
  const [choice, setChoice] = useState<{ path: string; index: number } | null>(null);
  const selected =
    choice?.path === pathname
      ? choice.index
      : Math.max(
          0,
          spaces.findIndex((s) => groups.some((g) => s.groups.includes(g.title) && g.items.some((i) => active(i.href)))),
        );
  const notices = useNotices(me?.id, pathname);
  const openSettings = (key: string) => {
    setMenu(null);
    setMore(false);
    setConfig(key);
  };
  useEffect(() => {
    const escape = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMenu(null);
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);
  useEffect(() => {
    const intercept = (e: MouseEvent) => {
      if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || !(e.target instanceof Element)) return;
      const link = e.target.closest("a");
      if (
        !link ||
        link.origin !== location.origin ||
        link.pathname.replace(/\/$/, "") !== "/settings" ||
        pathname.startsWith("/settings")
      )
        return;
      e.preventDefault();
      openSettings(new URL(link.href).searchParams.get("s") || "profile");
    };
    document.addEventListener("click", intercept, true);
    return () => document.removeEventListener("click", intercept, true);
  }, [pathname]);

  return (
    <div className="workspace flex min-h-dvh" data-section={current?.href ?? "/"}>
      <a
        className="sr-only z-50 rounded-lg bg-raised p-3 text-brass focus:not-sr-only focus:fixed focus:top-2 focus:left-2"
        href="#content"
      >
        Asosiy qismga oʻtish
      </a>
      <aside className={cn("ub-rail hidden lg:flex", slim && "ub-slim")} aria-label="Ubox POS">
        {!slim && (
          <div className="ub-switch" role="group" aria-label="Ish maydoni">
            {spaces.map(({ name, icon: Icon }, i) => (
              <button
                type="button"
                key={name}
                title={name}
                aria-label={name}
                aria-pressed={selected === i}
                onClick={() => setChoice({ path: pathname, index: i })}
              >
                <Icon size={17} />
                <span>{name}</span>
              </button>
            ))}
          </div>
        )}
        <div className="ub-person">
          {!slim && me && (
            <button
              type="button"
              onClick={() => setMenu(menu === "person" ? null : "person")}
              aria-expanded={menu === "person"}
            >
              <Avatar name={me.fullName || me.username} small />
              <span className="truncate">{me.fullName || me.username}</span>
              <ChevronsUpDown size={14} />
            </button>
          )}
          <button
            id="sidebar-toggle"
            type="button"
            aria-label={slim ? "Menyuni ochish" : "Menyuni yig‘ish"}
            title="Menyu · Ctrl+B"
            onClick={() => {
              toggleSidebar();
              setMenu(null);
            }}
          >
            {slim ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
          </button>
        </div>
        <button
          type="button"
          className="ub-quick"
          title="Bo‘limni qidirish · Ctrl+K"
          aria-label={slim ? "Tezkor qidiruv" : undefined}
          aria-keyshortcuts="Control+K Meta+K"
          onClick={() => setMore(true)}
        >
          <Search size={17} />
          {!slim && (
            <>
              Tezkor qidiruv<kbd>Ctrl K</kbd>
            </>
          )}
        </button>
        <nav aria-label="Asosiy bo‘limlar" className="ub-nav">
          {groups
            .filter((g) => slim || spaces[selected].groups.includes(g.title))
            .map((g) => {
              const rows = g.items.filter((i) => visible(i) && i.href !== "/settings");
              if (!rows.length) return null;
              const links = rows.map(({ href, label, icon: Icon }) => (
                <Link
                  key={href}
                  href={href}
                  title={label}
                  aria-label={label}
                  aria-current={active(href) ? "page" : undefined}
                  onClick={() => setChoice(null)}
                >
                  <Icon size={18} />
                  {!slim && <span>{label}</span>}
                </Link>
              ));
              return slim ? (
                <div key={g.title}>{links}</div>
              ) : (
                <details key={g.title} open>
                  <summary>
                    {g.title}
                    <ChevronDown size={14} />
                  </summary>
                  {links}
                </details>
              );
            })}
          {!slim && selected === 2 && (
            <details open>
              <summary>
                Shaxsiy
                <ChevronDown size={14} />
              </summary>
              <button onClick={() => openSettings("profile")}>
                <Contact size={18} />
                Profil va xavfsizlik
              </button>
              <button onClick={notices.show}>
                <Bell size={18} />
                Bildirishnomalar
              </button>
              {can("settings-write") && (
                <button onClick={() => openSettings("devices")}>
                  <Settings size={18} />
                  Qurilmalar
                </button>
              )}
            </details>
          )}
        </nav>
        <div className="ub-bottom">
          <button
            type="button"
            title="Bildirishnomalar"
            aria-label={slim ? "Bildirishnomalar" : undefined}
            onClick={notices.show}
          >
            <Bell size={18} />
            {!slim && "Bildirishnomalar"}
            {notices.unread > 0 && <b>{notices.unread}</b>}
          </button>
          <button type="button" title="Sozlamalar" aria-label="Sozlamalar" onClick={() => openSettings("profile")}>
            <Settings size={18} />
            {!slim && "Sozlamalar"}
          </button>
          <button
            type="button"
            className="ub-team"
            aria-expanded={menu === "team"}
            aria-label={slim ? "Apteka menyusi" : undefined}
            title="Apteka menyusi"
            onClick={() => setMenu(menu === "team" ? null : "team")}
          >
            <Image src="/logo.png" alt="" width={32} height={32} className="size-8 shrink-0 rounded-lg object-contain" />
            {!slim && (
              <>
                <span className="min-w-0 flex-1">
                  <strong>{brand}</strong>
                  <small>{pharmacyName || me?.roleLabel}</small>
                </span>
                <ChevronDown size={15} />
              </>
            )}
          </button>
        </div>
        {menu && me && (
          <>
            <button className="ub-away" type="button" aria-label="Menyuni yopish" onClick={() => setMenu(null)} />
            <div className={cn("ub-mini-menu", menu === "team" && "ub-from-bottom")}>
              <strong>{menu === "team" ? pharmacyName || brand : me.fullName || me.username}</strong>
              <small>
                {roleLabel[me.role]} {me.telegramId ? "· Telegram ulangan" : ""}
              </small>
              <button onClick={() => openSettings("profile")}>
                <Contact size={16} />
                Profil
              </button>
              {can("staff") && (
                <Link href="/staff" onClick={() => setMenu(null)}>
                  <IdCardLanyard size={16} />
                  Xodimlar
                </Link>
              )}
              {can("settings-write") && (
                <button onClick={() => openSettings("pharmacy")}>
                  <Building2 size={16} />
                  Rekvizitlar
                </button>
              )}
              <ThemeButton />
              <button onClick={logout}>
                <LogOut size={16} />
                Chiqish
              </button>
            </div>
          </>
        )}
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line bg-raised/95 px-4 backdrop-blur-xl lg:hidden">
          <Link href="/" className="text-display truncate text-[18px] tracking-[-0.03em]">
            {pharmacyName || brand}
          </Link>
          <div className="flex items-center">
            {notices.button}
            <ThemeButton compact />
            {me && (
              <Link
                href="/settings"
                aria-label={initialsOf(me.fullName || me.username) + ", profil"}
                className="grid size-11 place-items-center"
              >
                <Avatar name={me.fullName || me.username} small />
              </Link>
            )}
          </div>
        </header>
        <main
          id="content"
          tabIndex={-1}
          className={cn(
            "outline-none",
            pos
              ? "px-3 pt-3 pb-48 md:px-4 lg:pb-4"
              : "mx-auto max-w-[1480px] px-4 pt-4 pb-28 md:px-7 md:pt-6 lg:pb-12 xl:px-8",
          )}
        >
          {!pos && current && (
            <div className="mb-3 hidden items-center gap-2 text-[13px] text-muted lg:flex">
              <Link href="/" className="ub-crumb">
                {pharmacyName || brand}
              </Link>
              <span aria-hidden className="opacity-60">
                /
              </span>
              <button type="button" className="ub-crumb" onClick={() => setMore(true)}>
                {groups.find((g) => g.items.includes(current))?.title}
              </button>
              <span aria-hidden className="opacity-60">
                /
              </span>
              <span className="flex items-center gap-1.5 font-medium text-brass">
                <current.icon className="size-4" />
                {current.label}
              </span>
            </div>
          )}
          {/* Bo'lim almashganda sahifa yumshoq paydo bo'ladi (kassa ekrani — darhol, harakatsiz) */}
          {mustChange && !pathname.startsWith("/settings") && (
            <Link
              href="/settings"
              className="mb-4 flex items-center gap-3 rounded-2xl border border-warn/40 bg-warn/10 px-4 py-3 text-[14px] text-ink"
            >
              <TriangleAlert className="size-5 shrink-0 text-warn" aria-hidden />
              <span className="min-w-0 flex-1">
                <b>Parol xavfsiz emas.</b> Standart yoki oddiy parol bilan kirdingiz — Sozlamalar → Profil boʻlimida hozir
                almashtiring.
              </span>
              <span className="shrink-0 font-medium text-brass">Almashtirish →</span>
            </Link>
          )}
          <div key={pos ? "pos" : pathname} className={pos ? undefined : "page-enter"}>
            {blocked ? (
              <NoAccess />
            ) : current && linkedPages.includes(current.href) ? (
              <Suspense>
                <LinkedPage>{children}</LinkedPage>
              </Suspense>
            ) : (
              children
            )}
          </div>
        </main>
      </div>

      <nav
        aria-label="Boʻlimlar"
        className="mobile-dock fixed inset-x-0 bottom-0 z-40 border-t border-line bg-raised px-2 pt-1 lg:hidden"
      >
        <div className="mx-auto flex max-w-xl justify-between gap-1">
          {mobileMain.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              aria-current={active(href) ? "page" : undefined}
              className={cn(
                "flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-xl py-2 text-[11px] font-medium text-muted",
                active(href) && "bg-brass/10 text-brass",
              )}
            >
              <Icon className="size-5" />
              <span className="max-w-full truncate">{label}</span>
            </Link>
          ))}
          <button
            type="button"
            onClick={() => setMore(true)}
            aria-expanded={more}
            className={cn(
              "flex min-w-0 flex-1 cursor-pointer flex-col items-center gap-0.5 rounded-xl py-2 text-[11px] font-medium text-muted",
              mobileMore.some((i) => active(i.href)) && "bg-brass/10 text-brass",
            )}
          >
            <Ellipsis className="size-5" />
            Yana
          </button>
        </div>
      </nav>

      {notices.modal}
      {config && <SettingsDialog initial={config} onClose={() => setConfig(null)} />}
      <Modal open={more} onClose={() => setMore(false)} title="Boʻlimga oʻtish">
        <QuickNav
          settings={() => openSettings("profile")}
          items={allItems.filter(visible)}
          close={() => setMore(false)}
          current={current}
        />
        <button
          type="button"
          onClick={logout}
          className="mt-4 flex h-11 w-full cursor-pointer items-center gap-3 rounded-xl border-t border-line px-3 text-sm text-sale hover:bg-sale/5 lg:hidden"
        >
          <LogOut className="size-4" /> Tizimdan chiqish
        </button>
      </Modal>
    </div>
  );
}

function QuickNav({
  items,
  close,
  current,
  settings,
}: {
  settings: () => void;
  items: NavItem[];
  close: () => void;
  current?: NavItem;
}) {
  const [term, setTerm] = useState("");
  const router = useRouter();
  const clean = (s: string) => s.toLowerCase().replace(/[‘’ʻ'ʼ]/g, "");
  const matches = items.filter((item) => clean(item.label + " " + (item.keywords ?? "")).includes(clean(term.trim())));
  return (
    <>
      <Input
        autoFocus
        aria-label="Boʻlim nomi"
        placeholder="Boʻlimni qidiring…"
        value={term}
        onChange={(e) => setTerm(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && matches[0]) {
            e.preventDefault();
            if (matches[0].href === "/settings") settings();
            else router.push(matches[0].href);
            close();
          }
        }}
      />
      <nav aria-label="Tezkor oʻtish" className="mt-3 grid gap-1 sm:grid-cols-2">
        {matches.map(({ href, label, icon: Icon }) => (
          <Link
            key={href}
            href={href}
            onClick={close}
            aria-current={current?.href === href ? "page" : undefined}
            className="flex min-h-11 items-center gap-2.5 rounded-xl px-3 text-sm hover:bg-sunken aria-[current=page]:bg-brass/10 aria-[current=page]:text-brass"
          >
            <Icon className="size-4 shrink-0" />
            {label}
          </Link>
        ))}
      </nav>
      {!matches.length && (
        <p role="status" className="py-4 text-center text-sm text-muted">
          Boʻlim topilmadi. Boshqa nom kiriting.
        </p>
      )}
    </>
  );
}

function initialsOf(name: string) {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((w) => w[0]?.toUpperCase())
      .join("") || "?"
  );
}

function Avatar({ name, small }: { name: string; small?: boolean }) {
  const initials = initialsOf(name);
  return (
    <span
      className={cn(
        "grid shrink-0 place-items-center rounded-full bg-[#dcebff] font-semibold text-[#174492]",
        small ? "size-8 text-[12px]" : "size-9 text-[13px]",
      )}
      aria-hidden
    >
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
      <p className="mt-2 text-[14px] text-muted">
        Sizning rolingiz — {me ? roleLabel[me.role] : "—"}. Kerak boʻlsa, apteka egasidan ruxsat soʻrang.
      </p>
      <Link
        href={me?.role === "cashier" ? "/pos" : "/"}
        className="mt-6 inline-flex h-11 items-center rounded-full bg-ink px-5 text-[14px] font-medium text-inverse"
      >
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
      <button
        type="button"
        onClick={toggle}
        aria-label="Mavzuni almashtirish"
        title="Yorugʻ / qorongʻi mavzu"
        className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full hover:bg-brass/10"
      >
        <Moon className="size-[18px] dark:hidden" />
        <Sun className="hidden size-[18px] dark:block" />
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={toggle}
      className="flex h-10 cursor-pointer items-center gap-3 rounded-full px-4 text-[14px] text-muted hover:text-ink"
    >
      <Moon className="size-[18px] dark:hidden" />
      <Sun className="hidden size-[18px] dark:block" />
      Mavzu
    </button>
  );
}
