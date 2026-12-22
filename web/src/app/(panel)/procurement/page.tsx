"use client";
import { Suspense, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { FileSpreadsheet, Plus, ShoppingBag, X } from "lucide-react";
import { api, download, type Product, type Supplier } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { formatDate, formatDecimal, formatPrice as money } from "@/lib/utils";
import {
  Badge,
  Button,
  Card,
  Confirm,
  Empty,
  ErrorNote,
  Field,
  Input,
  Loading,
  Modal,
  MoneyInput,
  PageHeader,
  Pager,
  Segmented,
  Table,
  Td,
  Th,
  useToast,
} from "@/components/ui";
import { ProductSearch } from "@/components/pickers";
import { LinkButton, Seek } from "@/components/business-controls";

type Offer = {
  id: number;
  supplierId: number;
  supplier: string;
  productId: number;
  product: string;
  base: string;
  unitId: number;
  unit: string;
  factor: number;
  cost: number;
  lead: number;
  term: number;
  date: string;
};
type Basket = Offer & { qty: number };
type Order = {
  id: number;
  supplierId: number;
  supplier: string;
  day: string;
  due: string;
  status: keyof typeof states;
  lines: { name: string; unit: string; cost: number; qty: number; factor: number; productId: number }[];
  purchaseId: number | null;
  number: string;
  total: number | null;
  received: string | null;
};
type History = { productId: number; supplier: string; day: string; factor: number; cost: number };
const states = {
  ordered: "Kutilmoqda",
  receiving: "Kirim qoralamasi",
  received: "Qabul qilingan",
  cancelled: "Bekor qilingan",
};
const base = "/api/business/procurement";
const total = (lines: { qty: number; cost: number }[]) => lines.reduce((n, l) => n + l.qty * l.cost, 0);
export default function Procurement() {
  return (
    <Suspense fallback={<Loading />}>
      <Workspace />
    </Suspense>
  );
}
function Workspace() {
  const params = useSearchParams();
  const router = useRouter();
  const { can } = useSession();
  const write = can("stock-write");
  const startTab = params.get("tab") === "orders" ? "orders" : "offers";
  const [tab, setTab] = useState(startTab);
  const [target, setTarget] = useState(Number(params.get("id")));
  const [source, setSource] = useState(params.toString());
  const initial = Number(params.get("product"));
  const [pid, setPid] = useState(initial);
  const [need, setNeed] = useState(Math.max(0, Number(params.get("need")) || 0));
  const [supplier, setSupplier] = useState("");
  const [term, setTerm] = useState(0),
    [lead, setLead] = useState(1),
    [price, setPrice] = useState(0);
  const [unit, setUnit] = useState(0);
  const [dialog, setDialog] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [basket, setBasket] = useState<Basket[]>([]);
  // Bildirishnomadan boshqa buyurtmaga o‘tilganda savat saqlanadi.
  if (source !== params.toString()) {
    setSource(params.toString());
    setTab(startTab);
    setTarget(Number(params.get("id")));
    setPid(initial);
    setNeed(Math.max(0, Number(params.get("need")) || 0));
    setPage(1);
    setQ("");
    setUnit(0);
    setPrice(0);
  }
  const [busy, setBusy] = useState(false),
    [err, setErr] = useState("");
  const [file, setFile] = useState<File>();
  const [action, setAction] = useState<{ label: string; path: string; id: number } | null>(null);
  const toast = useToast();
  const ref = useRef("");
  const { data, error, reload } = useData(() => api.get<{ offers: Offer[]; orders: Order[]; history: History[] }>(base), []);
  const vendors = useData(() => api.get<Supplier[]>("/api/suppliers"), []);
  const product = useData(() => (pid ? api.get<Product>("/api/products/" + pid) : Promise.resolve(null)), [pid]);
  const item = product.data;
  const edit = (v: string) => {
    setDialog(v);
    setErr("");
    setFile(undefined);
  };
  const select = (p: Product | null) => {
    setPid(p?.id || 0);
    setNeed(0);
    setQ("");
    setPage(1);
    setUnit(0);
    setPrice(0);
  };
  const offers = (data?.offers ?? [])
    .filter((o) => (!pid || pid === o.productId) && (o.supplier + " " + o.product).toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => a.product.localeCompare(b.product) || a.cost / a.factor - b.cost / b.factor);
  const orders = (data?.orders ?? []).filter((o) => !target || o.id === target);
  const history = data?.history.filter((r) => r.productId === pid).slice(0, 8) ?? [];
  const add = (o: Offer) => {
    if (basket.length && basket[0].supplierId !== o.supplierId) {
      toast("Har bir hamkor uchun alohida buyurtma tuzing", "info");
      return;
    }
    setBasket([
      ...basket.filter((b) => b.productId !== o.productId),
      { ...o, qty: Math.max(1, Math.ceil(need / o.factor)) },
    ]);
    ref.current = "";
  };
  const save = async () => {
    if (busy) return;
    setBusy(true);
    setErr("");
    try {
      if (action) {
        const result = await api.post<{ purchaseId: number | null }>(base + "/order/" + action.id + "/" + action.path);
        setAction(null);
        if (result.purchaseId) {
          router.push("/purchases?draft=" + result.purchaseId);
          return;
        }
        toast("Buyurtma bekor qilindi");
      } else if (dialog === "cart") {
        ref.current ||= crypto.randomUUID();
        await api.post(base + "/order", {
          ref: ref.current,
          lines: basket.map((b) => ({
            offerId: b.id,
            qty: b.qty,
            cost: b.cost,
            factor: b.factor,
            lead: b.lead,
            term: b.term,
          })),
        });
        ref.current = "";
        setBasket([]);
        setTarget(0);
        setTab("orders");
        toast("Buyurtma saqlandi. Excel orqali ulashish mumkin.");
      } else if (dialog === "import" && file) {
        const form = new FormData();
        form.append("file", file);
        const out = await api.post<{ count: number }>(base + "/import/" + supplier, form);
        toast(out.count + " ta narx saqlandi");
        select(null);
        setTab("offers");
      } else if (dialog === "offer" && item) {
        await api.post(base + "/offer/" + supplier, { unitId: unit || item.units[0].id, cost: price, lead, term });
        setPrice(0);
        setQ("");
        setPage(1);
        setTab("offers");
        toast("Taklif saqlandi");
      }
      edit("");
      reload();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const getFile = (url: string) => download(base + url).catch((e) => toast(e.message, "bad"));
  return (
    <div className="ub-studio">
      <PageHeader
        title="Xaridlar"
        description="Takliflarni solishtirish va buyurtmalarni qabul qilish"
        actions={
          write ? (
            <>
              <Button variant="soft" onClick={() => edit("import")}>
                <FileSpreadsheet />
                Excel
              </Button>
              <Button onClick={() => edit("offer")}>
                <Plus />
                Taklif
              </Button>
              <Button variant="soft" disabled={!basket.length} onClick={() => edit("cart")}>
                <ShoppingBag />
                Savat · {basket.length}
              </Button>
            </>
          ) : null
        }
      />
      <ErrorNote message={error || vendors.error || product.error} />
      {!data && !error ? <Loading /> : null}
      <Segmented
        label="Xarid bosqichi"
        className="ub-tabs"
        options={[
          { value: "offers", label: "Narxlar" },
          { value: "orders", label: "Buyurtmalar · " + orders.length },
          { value: "quality", label: "Hamkorlar" },
        ]}
        value={tab}
        onChange={setTab}
      />
      {tab === "offers" && (
        <>
          <Card title="Tovar bo‘yicha solishtirish" actions={<LinkButton href="/inventory">Xarid ehtiyoji</LinkButton>}>
            <div className="ub-pair">
              <ProductSearch onPick={select} placeholder="Katalogdan tovar tanlang" />
              <Seek
                label="Tovar yoki hamkor"
                value={q}
                onChange={(v) => {
                  setQ(v);
                  setPage(1);
                }}
              />
            </div>
            {item && (
              <div className="ub-row mt-4">
                <button className="ub-chip" onClick={() => select(null)}>
                  {item.name} <X size={15} />
                </button>
                <label className="ub-row text-sm">
                  Ehtiyoj · {item.baseUnit}
                  <Input
                    type="number"
                    min="0"
                    max="100000000"
                    className="w-28"
                    value={need || ""}
                    onChange={(e) => setNeed(Math.max(0, Math.floor(+e.target.value)))}
                  />
                </label>
              </div>
            )}
            <p className="ub-hint my-4">
              Narxlar bir xil asosiy birlik bo‘yicha saralanadi. Butun qadoq xaridi, yetkazish va nasiya muddatini
              tekshiring.
            </p>
            {offers.length ? (
              <>
                <Table>
                  <thead>
                    <tr>
                      <Th>Tovar va hamkor</Th>
                      <Th right>Qadoq</Th>
                      <Th right>Birlik narxi</Th>
                      <Th>Yetkazish</Th>
                      <Th right>Nasiya</Th>
                      {write && <Th>Tanlash</Th>}
                    </tr>
                  </thead>
                  <tbody>
                    {offers.slice((page - 1) * 30, page * 30).map((o) => (
                      <tr key={o.id}>
                        <Td>
                          <button
                            className="ub-link"
                            onClick={() => {
                              setPid(o.productId);
                              setPage(1);
                              setUnit(0);
                            }}
                          >
                            {o.product}
                          </button>
                          <p>{o.supplier}</p>
                          <p className="ub-hint">{formatDate(o.date)}</p>
                        </Td>
                        <Td right>
                          {money(o.cost)}
                          <p className="ub-hint">
                            {o.unit} · {o.factor} {o.base}
                          </p>
                        </Td>
                        <Td right>
                          <strong>{formatDecimal(o.cost / o.factor)} so‘m</strong>
                          <p className="ub-hint">1 {o.base}</p>
                          {!!need && (
                            <p>
                              {Math.ceil(need / o.factor)} {o.unit} · {money(Math.ceil(need / o.factor) * o.cost)}
                            </p>
                          )}
                        </Td>
                        <Td>{o.lead} kun</Td>
                        <Td right>{o.term ? o.term + " kun" : "Darhol"}</Td>
                        {write && (
                          <Td>
                            <Button variant="soft" onClick={() => add(o)}>
                              {basket.some((b) => b.id === o.id) ? "Tanlandi" : "Savatga"}
                            </Button>
                          </Td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </Table>
                <Pager page={page} size={30} total={offers.length} onPage={setPage} />
              </>
            ) : (
              <Empty>Mos taklif yo‘q. Narxni qo‘lda kiriting yoki Excel’dan oling.</Empty>
            )}
          </Card>
          {!!item && (
            <Card title="So‘nggi xarid narxlari">
              {!history.length ? (
                <Empty>Bu tovar uchun kirim topilmadi</Empty>
              ) : (
                history.map((r, i) => (
                  <div key={i} className="ub-record">
                    <span>
                      {r.supplier} · {formatDate(r.day)}
                    </span>
                    <strong>
                      {money(r.cost)} / {r.factor} {item.baseUnit}
                    </strong>
                  </div>
                ))
              )}
            </Card>
          )}
        </>
      )}
      {tab === "orders" && (
        <>
          {target > 0 && (
            <button className="ub-chip self-start" onClick={() => setTarget(0)}>
              №{target}
              <X size={13} />
            </button>
          )}
          {!orders.length && <Empty>Buyurtma yo‘q</Empty>}
          {orders.map((o) => (
            <Card
              key={o.id}
              title={"№" + o.id + " · " + o.supplier}
              actions={
                <Badge tone={o.status === "received" ? "ok" : o.status === "ordered" ? "warn" : "neutral"}>
                  {states[o.status]}
                </Badge>
              }
            >
              <p className="ub-hint">
                Buyurtma · {formatDate(o.day)} · Kutilmoqda {formatDate(o.due)}
                {o.received && " · Qabul " + formatDate(o.received)}
              </p>
              {o.lines.map((r) => (
                <div className="ub-record" key={r.productId}>
                  <strong>
                    {r.name} · {r.qty} {r.unit}
                  </strong>
                  <span>{money(r.cost * r.qty)}</span>
                </div>
              ))}
              <p className="ub-note mb-3">
                Jami {money(total(o.lines))}
                {o.status === "received" &&
                  " · Kirim " + money(o.total || 0) + " · Farq " + money((o.total || 0) - total(o.lines))}
              </p>
              <div className="ub-row">
                <Button variant="soft" onClick={() => getFile("/order/" + o.id + "/export")}>
                  Excel
                </Button>
                {o.purchaseId && <LinkButton href={"/purchases?draft=" + o.purchaseId}>{o.number || "Kirim"}</LinkButton>}
                {write && o.status === "ordered" && (
                  <>
                    <Button
                      onClick={() => {
                        setErr("");
                        setAction({ label: "Kirim qoralamasi yaratish", path: "receive", id: o.id });
                      }}
                    >
                      Qabul qilish
                    </Button>
                    <Button
                      variant="ghost"
                      onClick={() => {
                        setErr("");
                        setAction({ label: "Buyurtmani bekor qilish", path: "cancel", id: o.id });
                      }}
                    >
                      Bekor qilish
                    </Button>
                  </>
                )}
              </div>
            </Card>
          ))}
        </>
      )}
      {tab === "quality" && (
        <Card title="Yetkazib berish intizomi" actions={<LinkButton href="/suppliers">Hamkorlar</LinkButton>}>
          {vendors.data?.map((v) => {
            const records = data?.orders.filter((o) => o.supplierId === v.id && o.received) ?? [];
            return (
              <div key={v.id} className="ub-record">
                <strong>{v.name}</strong>
                <span>Qabul qilingan · {records.length}</span>
                <span>O‘z vaqtida · {records.filter((o) => o.received && o.received <= o.due).length}</span>
              </div>
            );
          })}
          {!vendors.data?.length && <Empty>Avval yetkazib beruvchi yarating</Empty>}
        </Card>
      )}
      <Modal
        open={!!dialog}
        onClose={() => edit("")}
        busy={busy}
        title={
          dialog === "cart"
            ? "Buyurtma · " + (basket[0]?.supplier || "")
            : dialog === "import"
              ? "Excel narxlari"
              : "Yetkazib beruvchi taklifi"
        }
        footer={
          <Button
            onClick={save}
            busy={busy}
            disabled={
              dialog === "cart"
                ? !basket.length || basket.some((b) => b.qty <= 0)
                : !supplier || (dialog === "import" ? !file : !item || !price)
            }
          >
            {dialog === "cart" ? "Buyurtma yaratish" : "Saqlash"}
          </Button>
        }
      >
        <div className="ub-stack">
          {dialog === "cart" ? (
            <>
              {basket.map((b) => (
                <div className="ub-record" key={b.id}>
                  <div>
                    <b>{b.product}</b>
                    <p>
                      {money(b.cost)} · {b.unit}
                    </p>
                  </div>
                  <MoneyInput
                    aria-label={b.product + " miqdori"}
                    className="w-24"
                    value={b.qty}
                    onValue={(qty) => {
                      ref.current = "";
                      setBasket(basket.map((r) => (r.id === b.id ? { ...r, qty } : r)));
                    }}
                  />
                  <Button
                    variant="ghost"
                    aria-label="Olib tashlash"
                    onClick={() => {
                      ref.current = "";
                      setBasket(basket.filter((r) => r.id !== b.id));
                    }}
                  >
                    <X />
                  </Button>
                </div>
              ))}
              <p className="ub-note">
                Jami {money(total(basket))} · Buyurtma saqlanadi. Yetkazib beruvchiga avtomatik yuborilmaydi.
              </p>
            </>
          ) : (
            <>
              <Field label="Yetkazib beruvchi">
                <select
                  className="input-control px-3 rounded-xl h-11"
                  value={supplier}
                  onChange={(e) => setSupplier(e.target.value)}
                >
                  <option value="">Tanlang</option>
                  {vendors.data
                    ?.filter((v) => v.isActive)
                    .map((v) => (
                      <option key={v.id} value={v.id}>
                        {v.name}
                      </option>
                    ))}
                </select>
              </Field>
              <LinkButton href="/suppliers">Hamkorlar ro‘yxati</LinkButton>
              {dialog === "import" ? (
                <>
                  <Button variant="soft" onClick={() => getFile("/template")}>
                    Namunani yuklab olish
                  </Button>
                  <p className="ub-hint">
                    Narxni qadoq uchun so‘mda kiriting. Yetkazish va nasiya kunlarda. Narxi bo‘sh qatorlar o‘tkazib
                    yuboriladi. Mos takliflar yangilanadi.
                  </p>
                  <Input
                    type="file"
                    accept=".xlsx"
                    aria-label="Excel fayli"
                    onChange={(e) => setFile(e.target.files?.[0])}
                  />
                </>
              ) : (
                <>
                  <ProductSearch onPick={select} />
                  {item && (
                    <>
                      <strong>{item.name}</strong>
                      <Field label="Qadoq">
                        <select
                          className="input-control px-3 rounded-xl h-11"
                          value={unit || item.units[0].id}
                          onChange={(e) => setUnit(+e.target.value)}
                        >
                          {item.units.map((u) => (
                            <option key={u.id} value={u.id}>
                              {u.name} · {u.factor} {item.baseUnit}
                            </option>
                          ))}
                        </select>
                      </Field>
                    </>
                  )}
                  <Field label="Qadoq narxi">
                    <MoneyInput value={price} onValue={setPrice} />
                  </Field>
                  <Field label="Yetkazish · kun">
                    <MoneyInput value={lead} onValue={setLead} />
                  </Field>
                  <Field label="Nasiya · kun">
                    <MoneyInput value={term} onValue={setTerm} />
                  </Field>
                </>
              )}
            </>
          )}
          <ErrorNote message={err} />
        </div>
      </Modal>
      <Confirm
        open={!!action}
        title={action?.label || ""}
        busy={busy}
        onCancel={() => setAction(null)}
        onConfirm={save}
        danger={action?.path === "cancel"}
        text={
          action?.path === "receive"
            ? "Partiya, muddat, QQS va kelgan miqdorni kirimda tekshiring. Qoldiq faqat kirim tasdiqlanganda o‘zgaradi."
            : "Bu buyurtma kutilayotgan qoldiqdan olib tashlanadi."
        }
      >
        <ErrorNote message={err} />
      </Confirm>
    </div>
  );
}
