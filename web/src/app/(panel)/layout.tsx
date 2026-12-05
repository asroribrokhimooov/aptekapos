"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import {
  BadgePercent,
  Calculator,
  CalendarClock,
  ChartColumnIncreasing,
  CircleCheck,
  ClipboardCheck,
  Contact,
  Ellipsis,
  FileClock,
  FolderOpen,
  HandCoins,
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
  X,
  type LucideIcon,
} from "lucide-react";
import { api, auth, weakFlag } from "@/lib/api";
import { SessionProvider, roleLabel, useSession, type Area } from "@/lib/session";
import { cn } from "@/lib/utils";
import { ToastProvider } from "@/components/ui";

type NavItem = { href: string; label: string; icon: LucideIcon; area: Area };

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
    title: "Moliya",
    items: [
      { href: "/cash", label: "Pul va xarajatlar", icon: Wallet, area: "cash" },
      { href: "/reports", label: "Hisobotlar", icon: ChartColumnIncreasing, area: "reports" },
      { href: "/accounting", label: "Buxgalteriya", icon: Calculator, area: "accounting" },
      { href: "/taxes", label: "Soliqlar", icon: BadgePercent, area: "taxes" },
      { href: "/payroll", label: "Ish haqi", icon: HandCoins, area: "payroll" },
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

  const mobileHrefs = [...MOBILE_MAIN, ...MOBILE_FALLBACK].filter((h) => allItems.some((i) => i.href === h && visible(i))).slice(0, 4);
  const mobileMain = mobileHrefs.map((h) => allItems.find((i) => i.href === h)!);
  const mobileMore = allItems.filter((i) => !mobileHrefs.includes(i.href) && visible(i));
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
        <ScrollNav>
          {groups.map((g) => {
            const items = g.items.filter(visible);
            if (!items.length) return null;
            return (
              <div key={g.title}>
                {slim ? <span className="mx-auto mb-1 block h-px w-6 bg-line" aria-hidden /> : <p className="mb-1 px-4 text-[11.5px] font-medium tracking-[0.06em] text-muted uppercase">{g.title}</p>}
                <div className="flex flex-col gap-0.5">
                  {items.map(({ href, label, icon: Icon }) => (
                    <Link
                      key={href}
                      href={href}
                      title={label}
                      aria-current={active(href) ? "page" : undefined}
                      className={cn(
                        "group relative flex h-9 shrink-0 items-center gap-3 rounded-full text-[14px] font-medium text-muted transition-[color,background-color,box-shadow] duration-200 hover:bg-sunken/70 hover:text-ink",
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
        </ScrollNav>
        {/* Pastki blok bitta qatorda: profil, mavzu, chiqish — menyuga ko'proq joy qoladi */}
        <div className={cn("flex shrink-0 items-center gap-1 border-t border-line pt-3", slim ? "flex-col" : "justify-between")}>
          {me && (
            <Link
              href="/settings"
              title={`${me.fullName || me.username} · ${roleLabel[me.role]}${me.telegramId ? " · Telegram ulangan" : ""}`}
              className={cn("flex min-w-0 items-center gap-2.5 rounded-2xl hover:bg-sunken", slim ? "p-1" : "flex-1 px-2 py-1.5")}
            >
              <Avatar name={me.fullName || me.username} />
              {!slim && (
                <span className="min-w-0">
                  <span className="block truncate text-[13px] font-medium">{me.fullName || me.username}</span>
                  <span className="flex items-center gap-1 truncate text-[12px] text-muted">
                    {roleLabel[me.role]}
                    {me.telegramId && <TelegramMark />}
                  </span>
                </span>
              )}
            </Link>
          )}
          <ThemeButton compact />
          <button type="button" onClick={logout} title="Chiqish" aria-label="Chiqish" className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full text-muted hover:bg-sunken hover:text-sale">
            <LogOut className="size-[18px]" />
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
        <main className={cn(pos ? "px-3 pt-3 pb-48 md:px-4 lg:pb-4" : "px-4 pt-4 pb-28 md:px-8 md:pt-8 lg:pb-12")}>
          {/* Bo'lim almashganda sahifa yumshoq paydo bo'ladi (kassa ekrani — darhol, harakatsiz) */}
          {mustChange && !pathname.startsWith("/settings") && (
            <Link href="/settings" className="mb-4 flex items-center gap-3 rounded-2xl border border-warn/40 bg-warn/10 px-4 py-3 text-[14px] text-ink">
              <TriangleAlert className="size-5 shrink-0 text-warn" aria-hidden />
              <span className="min-w-0 flex-1">
                <b>Parol xavfsiz emas.</b> Standart yoki oddiy parol bilan kirdingiz — Sozlamalar → Profil boʻlimida hozir almashtiring.
              </span>
              <span className="shrink-0 font-medium text-brass">Almashtirish →</span>
            </Link>
          )}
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
              className={cn("flex min-w-0 flex-1 flex-col items-center gap-0.5 rounded-[20px] py-2 text-[12px] font-medium text-muted", active(href) && "neu-inset text-ink")}
            >
              <Icon className="size-5" />
              {label}
            </Link>
          ))}
          <button
            type="button"
            onClick={() => setMore(true)}
            aria-expanded={more}
            className={cn("flex min-w-0 flex-1 cursor-pointer flex-col items-center gap-0.5 rounded-[20px] py-2 text-[12px] font-medium text-muted", mobileMore.some((i) => active(i.href)) && "neu-inset text-ink")}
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
      <button type="button" onClick={toggle} aria-label="Mavzuni almashtirish" title="Yorugʻ / qorongʻi mavzu" className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-full text-muted hover:bg-sunken hover:text-ink">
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

/** Menyu: sig'masa aylanadi, tepa/pastida yumshoq soya — «yana bo'limlar bor»ligi ko'rinib turadi. */
function ScrollNav({ children }: { children: React.ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const [edges, setEdges] = useState({ top: false, bottom: false });
  const update = useCallback(() => {
    const el = ref.current;
    if (!el) return;
    const top = el.scrollTop > 2;
    const bottom = el.scrollTop + el.clientHeight < el.scrollHeight - 2;
    setEdges((e) => (e.top === top && e.bottom === bottom ? e : { top, bottom }));
  }, []);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    for (const child of Array.from(el.children)) ro.observe(child);
    return () => ro.disconnect();
  }, [update, children]);
  const pathname = usePathname();
  useEffect(() => {
    // Faqat sahifa almashganda: faol bo'lim ko'rinmay qolsa — unga aylantiriladi.
    // Har renderda emas, aks holda foydalanuvchi aylantirgan menyu orqaga sakraydi.
    const el = ref.current;
    const active = el?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!el || !active) return;
    const box = el.getBoundingClientRect();
    const r = active.getBoundingClientRect();
    if (r.top < box.top || r.bottom > box.bottom) el.scrollTop += r.top - box.top - (box.height - r.height) / 2;
  }, [pathname]);
  return (
    <nav
      ref={ref}
      onScroll={update}
      aria-label="Boʻlimlar"
      className={cn("nav-scroll -mx-1 mt-5 flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto px-1 pb-3", edges.top && "fade-top", edges.bottom && "fade-bottom")}
    >
      {children}
    </nav>
  );
}

function TelegramMark() {
  return (
    <span className="inline-flex items-center gap-0.5 text-ok" title="Telegram ulangan">
      · <CircleCheck className="size-3" aria-hidden /> TG
    </span>
  );
}
