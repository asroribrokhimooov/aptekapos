"use client";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

const TOKEN_KEY = "aptekapos-token";

export const auth = {
  key: TOKEN_KEY,
  get(): string | null {
    try {
      return sessionStorage.getItem(TOKEN_KEY) ?? localStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  },
  set(token: string, remember?: boolean) {
    try {
      const persist = remember ?? (!sessionStorage.getItem(TOKEN_KEY) && !!localStorage.getItem(TOKEN_KEY));
      if (persist) {
        localStorage.setItem(TOKEN_KEY, token);
        sessionStorage.removeItem(TOKEN_KEY);
      } else {
        sessionStorage.setItem(TOKEN_KEY, token);
        if (remember === false) localStorage.removeItem(TOKEN_KEY);
      }
    } catch {
      throw new Error("Kirish uchun brauzer xotirasiga ruxsat bering");
    }
  },
  clear() {
    try {
      if (sessionStorage.getItem(TOKEN_KEY)) sessionStorage.removeItem(TOKEN_KEY);
      else localStorage.removeItem(TOKEN_KEY);
    } catch {}
  },
};

/** Oddiy/standart parol bilan kirilgan: panelda «parolni almashtiring» ogohlantiruvi (shu sessiya davomida). */
const WEAK_KEY = "aptekapos-weak-password";
const weakListeners = new Set<() => void>();
export const weakFlag = {
  get(): boolean {
    try {
      return sessionStorage.getItem(WEAK_KEY) === "1";
    } catch {
      return false;
    }
  },
  set(on: boolean) {
    try {
      if (on) sessionStorage.setItem(WEAK_KEY, "1");
      else sessionStorage.removeItem(WEAK_KEY);
    } catch {}
    weakListeners.forEach((f) => f());
  },
  subscribe(f: () => void) {
    weakListeners.add(f);
    return () => {
      weakListeners.delete(f);
    };
  },
};

/** Shu qurilmada oxirgi kirgan foydalanuvchi (parol emas!) — chiqqandan keyin bir bosishda qaytish uchun. */
export type LastLogin = { username: string; name: string; method: "telegram" | "password" | "pin" };
const LAST_KEY = "aptekapos-last-login";

export const lastLogin = {
  raw(): string | null {
    try {
      return localStorage.getItem(LAST_KEY);
    } catch {
      return null;
    }
  },
  parse(raw: string | null): LastLogin | null {
    try {
      const v = JSON.parse(raw || "null");
      return v && typeof v.username === "string" && typeof v.name === "string" && ["telegram", "password", "pin"].includes(v.method) ? v : null;
    } catch {
      return null;
    }
  },
  get(): LastLogin | null {
    return lastLogin.parse(lastLogin.raw());
  },
  set(v: LastLogin) {
    try {
      localStorage.setItem(LAST_KEY, JSON.stringify(v));
    } catch {}
  },
  clear() {
    try {
      localStorage.removeItem(LAST_KEY);
    } catch {}
  },
};

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

export function qs(params?: Params) {
  if (!params) return "";
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const str = s.toString();
  return str ? `?${str}` : "";
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = auth.get();
  const isForm = init.body instanceof FormData;
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: {
        ...(isForm ? {} : { "Content-Type": "application/json" }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError("Server bilan aloqa yoʻq. Backend ishga tushganini tekshiring", 0);
  }
  if (res.status === 401 && token && auth.get() === token && !path.startsWith("/api/auth/login") && !path.startsWith("/api/auth/pin")) {
    auth.clear();
    // Sessiya tugadi: React tashqarisida, shuning uchun to'liq qayta yuklash
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) window.location.assign("/login");
  }
  if (!res.ok) {
    let message = `Xatolik (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { loc?: string[]; msg: string }) => `${d.loc?.slice(-1)[0] ?? ""}: ${d.msg}`).join("; ");
    } catch {}
    throw new ApiError(message, res.status);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const api = {
  get: <T>(path: string, params?: Params) => request<T>(path + qs(params)),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", body: body instanceof FormData ? body : JSON.stringify(body ?? {}) }),
  put: <T>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body: JSON.stringify(body ?? {}) }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body: JSON.stringify(body ?? {}) }),
  del: <T = void>(path: string) => request<T>(path, { method: "DELETE" }),
};

/** Fayl mazmuni (token bilan) — ko'rish yoki yuklab olish uchun. */
export async function fetchFile(path: string, params?: Params, fallbackName = "fayl.xlsx"): Promise<{ blob: Blob; name: string }> {
  const token = auth.get();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}${qs(params)}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  } catch {
    throw new Error("Server bilan aloqa yoʻq");
  }
  if (!res.ok) {
    let message = "Faylni yuklab boʻlmadi";
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
    } catch {}
    throw new Error(message);
  }
  const cd = res.headers.get("Content-Disposition") ?? "";
  const match = /filename\*=UTF-8''([^;]+)/.exec(cd) ?? /filename="?([^";]+)"?/.exec(cd);
  return { blob: await res.blob(), name: match ? decodeURIComponent(match[1]) : fallbackName };
}

/** POST so'rov bilan tayyorlanadigan fayl (masalan, sahifadagi ro'yxatdan PDF) — yuklab olinadi. */
export async function downloadPost(path: string, body: unknown, fallbackName = "hujjat.pdf") {
  const token = auth.get();
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method: "POST", headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: JSON.stringify(body) });
  } catch {
    throw new Error("Server bilan aloqa yoʻq");
  }
  if (!res.ok) {
    let message = "Faylni tayyorlab boʻlmadi";
    try {
      const b = await res.json();
      if (typeof b.detail === "string") message = b.detail;
    } catch {}
    throw new Error(message);
  }
  const cd = res.headers.get("Content-Disposition") ?? "";
  const match = /filename\*=UTF-8''([^;]+)/.exec(cd) ?? /filename="?([^";]+)"?/.exec(cd);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: match ? decodeURIComponent(match[1]) : fallbackName });
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** Fayl (Excel, zaxira) — token bilan yuklab olinadi. Windows ilovasida qayerga saqlashni foydalanuvchi tanlaydi. */
export async function download(path: string, params?: Params, fallbackName = "fayl.xlsx") {
  const { blob, name } = await fetchFile(path, params, fallbackName);
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

// ---------------------------------------------------------------- Turlar

export type Role = "owner" | "manager" | "accountant" | "storekeeper" | "cashier";

export type User = {
  id: number;
  username: string;
  fullName: string;
  role: Role;
  roleLabel: string;
  phone: string;
  telegramId: number | null;
  notify: boolean;
  hasPin: boolean;
  credentialsSet?: boolean;
  /** Ega hali o'rnatuvchidagi standart parol bilan — darhol almashtirish kerak */
  mustChangePassword?: boolean;
  /** Telegram orqali birinchi kirish: login va parol yaratilmaguncha panel yopiq */
  setupRequired?: boolean;
  isActive: boolean;
  createdAt: string;
  lastLoginAt: string | null;
};

export type Unit = { id: number; name: string; factor: number; price: number; isDefault: boolean };

export type Stock = { total: number; sellable: number; expired: number; /** kassirga berilmaydi */ value?: number; nearestExpiry: string | null };

export type Product = {
  id: number;
  /** Kichik rasm (ro'yxat uchun, data URL) */
  thumb?: string | null;
  /** To'liq rasm (faqat bitta tovar so'rovida) */
  image?: string | null;
  createdAt?: string;
  /** Omborda harakati bor: asosiy birlik va koeffitsiyentlar qulflanadi (faqat bitta tovar so'rovida) */
  hasMoves?: boolean;
  name: string;
  code: string | null;
  categoryId: number | null;
  category: string | null;
  manufacturer: string;
  activeSubstance: string;
  animals: string[];
  baseUnit: string;
  ikpuCode: string;
  packageCode: string;
  vatRate: number;
  marked: boolean;
  prescription: boolean;
  storage: string;
  registrationNo: string;
  country: string;
  dosageForm: string;
  storageMin: number | null;
  storageMax: number | null;
  /** Oziq-ovqat uchun hayvon: so'yishgacha / sutgacha kutish (karantin), kun */
  withdrawalMeat: number | null;
  withdrawalMilk: number | null;
  nonReturnable: boolean;
  minStock: number;
  note: string;
  isActive: boolean;
  units: Unit[];
  barcodes: { id: number; code: string; unit: string | null }[];
  stock: Stock;
  lowStock: boolean;
  lastCost: number | null;
  updatedAt: string;
};

export type Category = { id: number; name: string; position: number; productsCount: number };

export type Batch = {
  id: number;
  productId: number;
  product: string;
  baseUnit: string;
  batchNo: string;
  expiry: string | null;
  daysLeft: number | null;
  expired: boolean;
  qtyIn: number;
  qtyLeft: number;
  /** Kassirga berilmaydi (null) */
  unitCost: number | null;
  value: number | null;
  supplier: string | null;
  receivedAt: string;
};

export type SaleLine = {
  id: number;
  productId: number;
  name: string;
  /** Karantin (so'yish / sutgacha kutish): «go'sht 28 kun, sut 4 kun» */
  withdrawal?: string;
  unitName: string;
  factor: number;
  qty: number;
  price: number;
  feeShare: number;
  discount: number;
  total: number;
  vatRate: number;
  vat: number;
  /** Tannarx — faqat moliya/ombor xodimlariga (boshqalarga null) */
  cost: number | null;
  ikpuCode: string;
  markingCodes: string[];
  returnedQty: number;
};

export type SaleReturn = {
  id: number;
  number: string;
  saleId: number;
  saleNumber: string | null;
  createdAt: string;
  total: number;
  /** cash | card | transfer | credit | mixed */
  method: string;
  paidCash: number;
  paidCard: number;
  paidTransfer: number;
  /** Mijoz qarzidan ayirilgan qism */
  paidCredit: number;
  isVoid: boolean;
  reason: string;
  fiscal: FiscalInfo;
  lines: { lineId: number; name: string; unitName: string; qty: number; total: number }[];
};

export type FiscalInfo = { status: "none" | "pending" | "done" | "error"; number: string; sign: string; qr: string; error: string };

export type AcquiringPart = { payer?: "customer" | "pharmacy"; base?: number; method: "card" | "transfer"; amount: number; rate: number; fee: number };

export type Sale = {
  id: number;
  number: string;
  status: "completed" | "returned" | "partial_return" | "void";
  createdAt: string;
  shiftId: number | null;
  cashier: string | null;
  customerId: number | null;
  /** Retseptli preparat sotilgan bo'lsa: retseptlar jurnali yozuvi */
  prescription?: { vet: string; number: string; date: string | null; owner: string; animal: string; products: string[] } | null;
  customer: string | null;
  customerPhone: string | null;
  customerDebt: number | null;
  subtotal: number;
  discount: number;
  total: number;
  vatTotal: number;
  costTotal: number | null;
  profit: number | null;
  paidCash: number;
  receivedCash: number;
  change: number;
  paidCard: number;
  paidTransfer: number;
  acquiring: AcquiringPart[] | null;
  paidCredit: number;
  returnedTotal: number;
  note: string;
  approvedBy: string | null;
  fiscal: FiscalInfo;
  lines: SaleLine[];
  linesCount?: number;
  returns?: SaleReturn[];
};

export type Customer = {
  id: number;
  name: string;
  phone: string;
  address: string;
  animals: string[];
  note: string;
  discountPct: number;
  creditLimit: number;
  debt: number;
  debtSince: string | null;
  debtDays: number | null;
  overdue: boolean;
  isActive: boolean;
  createdAt: string;
};

export type Supplier = { id: number; name: string; phone: string; inn: string; address: string; note: string; debt: number; isActive: boolean; createdAt: string };

export type ShiftReport = {
  salesCount: number;
  salesTotal: number;
  cash: number;
  card: number;
  transfer: number;
  credit: number;
  discount: number;
  cost: number | null;
  vat: number;
  /** To'lov yo'li bo'yicha (bitta qaytarish naqd + nasiyaga bo'lingan bo'lishi mumkin) */
  returns: Record<string, { count: number; total: number }>;
  returnsCount?: number;
  returnsTotal: number;
  net: number;
  grossProfit: number | null;
  cashMoves: { kind: string; label: string; amount: number }[];
  expectedCash: number;
  fiscalPending?: { count: number; total: number; returnsCount: number; returnsTotal: number; required?: boolean };
  products?: ShiftProduct[];
};

export type ShiftProduct = { productId: number; name: string; unit: string; qty: number; total: number; returnedQty: number; returned: number; netQty: number; net: number; cost: number | null; profit: number | null; receipts: number };

export type Shift = {
  id: number;
  number: number;
  status: "open" | "closed";
  cashier: string | null;
  openedAt: string;
  closedAt: string | null;
  openingCash: number;
  expectedCash: number | null;
  countedCash: number | null;
  difference: number | null;
  differencePosted?: boolean;
  note: string;
  report?: ShiftReport;
  salesNet?: number;
};

export type TaxRegime = "turnover" | "vat" | "vat_simple";
export const REGIME_LABELS: Record<TaxRegime, string> = { turnover: "Aylanma soliq", vat: "QQS + foyda soligʻi", vat_simple: "Soddalashtirilgan QQS (6%)" };

export type Settings = {
  pharmacy: { name: string; legalName: string; inn: string; address: string; phone: string; receiptHeader: string; receiptFooter: string };
  tax: {
    regime: TaxRegime;
    turnoverRate: number;
    vatRate: number;
    profitRate: number;
    pitRate: number;
    socialRate: number;
    entity: "llc" | "sole";
    thresholdBhm: number;
    bhmValue: number;
    simpleVatRate: number;
    dividendRate: number;
    soleSocialMonthly: number;
    inpsRate: number;
  };
  acquiring: { feePayer: "customer" | "pharmacy"; cardFee: number; transferFee: number; autoSettle: boolean };
  pos: { allowPriceEdit: boolean; cashierMaxDiscountPct: number; markingRequired: boolean; receiptWidth: 58 | 80; autoPrint: boolean; autoClose: boolean; returnDays: number; productColumns: number; productPageSize: number; productSort: string; productImages: boolean };
  stock: { expiryWarnDays: number; defaultMarkupPct: number; priceRound: number };
  customers: { defaultCreditLimit: number; overdueDays: number };
  notify: {
    dailyReport: boolean;
    dailyReportTime: string;
    morningReport: boolean;
    morningReportTime: string;
    weeklyReport: boolean;
    weeklyReportDay: number;
    weeklyReportTime: string;
    monthlyReport: boolean;
    monthlyReportTime: string;
    attachExcel: boolean;
    onShiftOpen: boolean;
    onShiftClose: boolean;
    bigReturn: number;
    onVoid: boolean;
    onShiftDiff: boolean;
    onLowStock: boolean;
  };
  devices: {
    scannerSuffix: "enter" | "tab" | "none";
    scannerPrefix: string;
    terminalEnabled: boolean;
    terminalBank: string;
    terminalModel: string;
    terminalId: string;
    terminalConnection: "manual" | "usb" | "lan" | "wifi" | "bluetooth";
    terminalAddress: string;
    drawerEnabled: boolean;
    drawerOnCash: boolean;
    scaleEnabled: boolean;
    scalePrefix: string;
    displayEnabled: boolean;
  };
  fiscal: { mode: "off" | "manual" | "api"; requireScan: boolean; deviceModel: string; fmId: string; apiUrl: string; apiKey: string };
  accounting: { stockAccount: "2920" | "2810"; autoClose: boolean; doubtfulDays: number; shortageExpenseDays: number };
  telegram: { clientId: string; clientSecret: string };
};

export type Paged<T> = { total: number; items: T[] };
