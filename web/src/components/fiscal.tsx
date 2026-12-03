"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, QrCode, RefreshCw, Send } from "lucide-react";
import { api, ApiError, type FiscalInfo, type Paged, type Sale, type SaleReturn } from "@/lib/api";
import { useSession } from "@/lib/session";
import { formatNumber, formatTime } from "@/lib/utils";
import { Button, Empty, Input, Loading, Modal, useToast } from "@/components/ui";

/**
 * Skaner Windows klaviaturasi kirill (rus yoki o'zbek) tartibida bo'lsa, "https://..." o'rniga "реезыЖ..." yozadi.
 * Shu harflarni lotin (QWERTY) tugmalariga qaytaramiz — QR havola to'g'ri o'qiladi.
 */
const RU = 'йцукенгшщзхъфывапролджэячсмитьбю.ЙЦУКЕНГШЩЗХЪФЫВАПРОЛДЖЭЯЧСМИТЬБЮ,ёЁ"№;?ўЎқҚғҒҳҲ';
const EN = "qwertyuiop[]asdfghjkl;'zxcvbnm,./QWERTYUIOP{}ASDFGHJKL:\"ZXCVBNM<>?`~@#$&oOsS-_=+";

export function fixLayout(text: string): string {
  if (!/[а-яёўқғҳ]/i.test(text)) return text;
  return [...text].map((ch) => (RU.includes(ch) ? EN[RU.indexOf(ch)] : ch)).join("");
}

/** ERA (soliq.uz OFD) chekidagi QR havolami? */
export function isFiscalQr(text: string): boolean {
  const t = fixLayout(text.trim());
  return /soliq\.uz/i.test(t) || (/[?&]r=\d+/i.test(t) && /[?&]s=\d+/i.test(t));
}

export function fiscalLabel(f: FiscalInfo): string {
  if (f.status === "done") return f.number ? `№ ${f.number}` : "urilgan";
  if (f.status === "error") return "xato";
  if (f.status === "pending") return "urilmagan";
  return "—";
}

/** ERA terminalidagi to'lov turlari nomi bilan */
const eraPay: Record<string, string> = { cash: "Naqd", card: "Karta", transfer: "Naqdsiz (Click/Payme/oʻtkazma)", credit: "Nasiya" };

/** ERA terminalida qo'lda urish uchun: tovarlar (MXIK bilan), to'lov turlari. */
export function EraGuide({ sale, ret }: { sale: Sale; ret?: SaleReturn }) {
  const lines = ret
    ? ret.lines.map((r, i) => {
        const src = sale.lines.find((l) => l.id === r.lineId);
        return { key: i, name: r.name, qty: r.qty, unit: r.unitName, price: src?.price ?? 0, total: r.total, ikpu: src?.ikpuCode ?? "" };
      })
    : sale.lines.map((l) => ({ key: l.id, name: l.name, qty: l.qty, unit: l.unitName, price: l.price, total: l.total, ikpu: l.ikpuCode }));
  const pays = ret
    ? [{ k: ret.method, v: ret.total }]
    : (
        [
          ["cash", sale.paidCash],
          ["card", sale.paidCard],
          ["transfer", sale.paidTransfer],
          ["credit", sale.paidCredit],
        ] as const
      )
        .filter(([, v]) => v > 0)
        .map(([k, v]) => ({ k, v }));
  const total = ret ? ret.total : sale.total;
  const discounted = !ret && sale.discount > 0;
  return (
    <div className="neu-inset rounded-2xl p-4 text-[13px]">
      <p className="mb-2 font-medium">
        ERA terminalida: «{ret ? "Xaridni qaytarish" : "Savdo"}»{ret && sale.fiscal.number ? ` — asl chek № ${sale.fiscal.number}` : ""}
      </p>
      <ol className="flex flex-col gap-1">
        {lines.map((l, i) => (
          <li key={l.key} className="flex justify-between gap-3">
            <span className="min-w-0">
              {i + 1}. {l.name} — {l.qty} {l.unit}
              {l.price ? ` × ${formatNumber(l.price)}` : ""}
              {l.ikpu ? <span className="block text-[11.5px] text-muted">MXIK {l.ikpu}</span> : <span className="block text-[11.5px] text-sale">MXIK kodi kiritilmagan — tovar kartasida toʻldiring</span>}
            </span>
            <span className="text-price shrink-0">{formatNumber(l.total)}</span>
          </li>
        ))}
      </ol>
      <div className="mt-2 flex flex-wrap justify-between gap-2 border-t border-line pt-2">
        <span className="text-muted">{pays.map((p) => `${eraPay[p.k] ?? p.k}: ${formatNumber(p.v)}`).join(" · ")}</span>
        <span className="text-price font-medium">Jami {formatNumber(total)}</span>
      </div>
      {discounted && <p className="mt-1 text-[12px] text-brass">Chegirma bor: ERA’dagi jami summa {formatNumber(total)} soʻm boʻlishi kerak.</p>}
    </div>
  );
}

/** Biriktirish so'rovi: 428 — "bu chek ancha oldin urilgan, baribirmi?" tasdig'i. */
function useAttach<T>(onDone: (v: T) => void) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<{ message: string; url: string; scan: string } | null>(null);

  const attach = async (url: string, scan: string, force = false): Promise<boolean> => {
    setBusy(true);
    try {
      const v = await api.post<T>(url, { scan, force });
      setConfirm(null);
      onDone(v);
      toast("Fiskal chek biriktirildi");
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 428) setConfirm({ message: e.message, url, scan });
      else toast((e as Error).message, "bad");
      return false;
    } finally {
      setBusy(false);
    }
  };

  const confirmBox = confirm && (
    <div className="flex flex-col gap-2 rounded-2xl border border-brass/40 p-3 text-[13px]">
      <p className="flex gap-2 text-brass">
        <AlertTriangle className="mt-0.5 size-4 shrink-0" /> {confirm.message}
      </p>
      <div className="flex gap-2">
        <Button variant="soft" onClick={() => setConfirm(null)}>
          Yoʻq
        </Button>
        <Button busy={busy} onClick={() => attach(confirm.url, confirm.scan, true)}>
          Baribir biriktirish
        </Button>
      </div>
    </div>
  );
  return { attach, busy, setBusy, confirmBox };
}

/**
 * Fiskal chekni biriktirish: ERA chekidagi QR-kodni skaner bilan o'qitish (yoki chek raqamini yozish).
 * API rejimida — «Qayta yuborish» tugmasi.
 */
export function FiscalAttach<T extends { fiscal: FiscalInfo }>({
  kind,
  id,
  fiscal,
  onDone,
  autoFocus,
}: {
  kind: "sale" | "return";
  id: number;
  fiscal: FiscalInfo;
  onDone: (v: T) => void;
  autoFocus?: boolean;
}) {
  const { settings, me } = useSession();
  const toast = useToast();
  const [scan, setScan] = useState("");
  const { attach, busy, setBusy, confirmBox } = useAttach<T>(onDone);
  const mode = settings?.fiscal.mode ?? "manual";
  const base = kind === "sale" ? `/api/pos/sales/${id}/fiscal` : `/api/pos/returns/${id}/fiscal`;

  const call = async (url: string, ok: string) => {
    setBusy(true);
    try {
      const v = await api.post<T>(url, {});
      onDone(v);
      if (v.fiscal.status === "done" || v.fiscal.status === "none") toast(ok);
      else toast(v.fiscal.error || "Fiskal chek urilmadi", "bad");
    } catch (e) {
      toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  if (fiscal.status === "done") {
    return (
      <p className="flex flex-wrap items-center gap-1.5 text-[13px] text-ok">
        <CheckCircle2 className="size-4" /> Fiskal chek № {fiscal.number}
        {fiscal.sign && <span className="text-muted">· imzo {fiscal.sign}</span>}
      </p>
    );
  }
  if (fiscal.status === "none" || mode === "off") return null;

  return (
    <div className="flex flex-col gap-2">
      {fiscal.status === "error" && fiscal.error && <p className="text-[13px] text-sale">Fiskal xato: {fiscal.error}</p>}
      {mode === "api" && (
        <div className="flex flex-wrap gap-2">
          <Button variant="soft" busy={busy} onClick={() => call(`${base}/send`, "Fiskal chek urildi")}>
            <Send /> Fiskal serverga qayta yuborish
          </Button>
        </div>
      )}
      <form
        className="flex gap-2"
        onSubmit={async (e) => {
          e.preventDefault();
          const value = fixLayout(scan.trim());
          if (value && (await attach(base, value))) setScan("");
        }}
      >
        <div className="relative flex-1">
          <QrCode className="absolute top-1/2 left-4 size-4 -translate-y-1/2 text-muted" />
          <Input
            autoFocus={autoFocus}
            value={scan}
            onChange={(e) => setScan(e.target.value)}
            placeholder="ERA chekidagi QR-kodni skanerlang yoki chek raqamini yozing"
            className="pl-11"
            autoComplete="off"
            aria-label="ERA cheki QR-kodi yoki raqami"
          />
        </div>
        <Button type="submit" variant="soft" busy={busy} disabled={!scan.trim()}>
          Biriktirish
        </Button>
      </form>
      {confirmBox}
      {kind === "return" && (me?.role === "owner" || me?.role === "manager") && (
        <button type="button" className="self-start text-[12px] text-muted underline" onClick={() => call(`${base}/skip`, "Belgilandi")}>
          <RefreshCw className="mr-1 inline size-3" />
          Asl chek ERA&apos;da urilmagan edi — fiskal talab qilinmaydi
        </button>
      )}
    </div>
  );
}

/**
 * ERA QR-kodi kassaning asosiy qidiruv maydoniga skanerlansa: joriy smenadagi urilmagan cheklardan birini tanlash.
 */
export function FiscalScanPicker({ scan, shiftId, onClose }: { scan: string; shiftId: number; onClose: () => void }) {
  const [items, setItems] = useState<Sale[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { attach, busy, confirmBox } = useAttach<Sale>(() => onClose());

  useEffect(() => {
    api.get<Paged<Sale>>("/api/sales", { shiftId, fiscal: "pending", size: 30 }).then(
      (r) => setItems(r.items),
      (e) => setError((e as Error).message),
    );
  }, [shiftId]);

  return (
    <Modal open onClose={onClose} title="ERA cheki skanerlandi">
      <p className="mb-3 text-[13px] text-muted">Bu fiskal chek qaysi sotuvniki? Shu smenadagi ERA’da hali biriktirilmagan cheklar:</p>
      {error && <p className="text-[13px] text-sale">{error}</p>}
      {!items ? (
        <Loading />
      ) : items.length === 0 ? (
        <Empty>Bu smenada ERA cheki biriktirilmagan sotuv yoʻq</Empty>
      ) : (
        <ul className="flex flex-col gap-1.5">
          {items.map((s) => (
            <li key={s.id}>
              <button
                type="button"
                disabled={busy}
                onClick={() => attach(`/api/pos/sales/${s.id}/fiscal`, scan)}
                className="neu-press flex w-full cursor-pointer items-center justify-between gap-3 rounded-2xl px-4 py-3 text-left"
              >
                <span className="min-w-0">
                  <span className="block text-[14px] font-medium">
                    Chek № {s.number} · {formatTime(s.createdAt)}
                  </span>
                  <span className="block truncate text-[12px] text-muted">{s.linesCount ? `${s.linesCount} xil tovar` : ""}</span>
                </span>
                <span className="text-price shrink-0 text-[15px]">{formatNumber(s.total)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3">{confirmBox}</div>
    </Modal>
  );
}
