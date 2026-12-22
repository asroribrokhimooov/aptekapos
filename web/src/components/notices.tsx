"use client";

import { useEffect, useRef, useState } from "react";
import { Bell, BellRing, CheckCheck, CircleCheck, Clock3, MailOpen, Package, ReceiptText, Wallet } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { useData } from "@/lib/use-data";

import { Empty, ErrorNote, Loading, Modal, Segmented } from "./ui";

type Notice = {
  key: string;
  title: string;
  detail: string;
  group: "stock" | "era" | "credit";
  href: string;
  urgent: boolean;
};
const icons = { stock: Package, era: ReceiptText, credit: Wallet };
const verbs = { stock: "Omborga o‘tish", era: "Chekni ko‘rish", credit: "Qarz tarixi" };
function SwipeRow({ item, read, toggle, go }: { item: Notice; read: boolean; toggle: () => void; go: () => void }) {
  const [shift, setShift] = useState(0);
  const start = useRef<number | null>(null);
  const Icon = icons[item.group];
  const label = read ? "O‘qilmadi" : "O‘qildi";
  return (
    <div className="ub-swipe">
      <button
        type="button"
        tabIndex={shift ? 0 : -1}
        aria-hidden={!shift}
        onClick={() => {
          toggle();
          setShift(0);
        }}
      >
        <MailOpen size={16} />
        {label}
      </button>
      <article
        style={{ transform: "translateX(" + shift + "px)" }}
        onPointerDown={(e) => {
          if ((e.target as HTMLElement).closest("button,a")) return;
          start.current = e.clientX;
          e.currentTarget.setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (start.current !== null) setShift(Math.min(0, Math.max(-96, e.clientX - start.current)));
        }}
        onPointerUp={() => {
          start.current = null;
          setShift(shift < -38 ? -96 : 0);
        }}
        onPointerCancel={() => {
          start.current = null;
          setShift(0);
        }}
      >
        <i className={item.urgent ? "ub-bad" : "ub-info"}>
          <Icon size={18} />
        </i>
        <div className="min-w-0 grow">
          <strong>{item.title}</strong>
          <p>{item.detail}</p>
          <div className="flex flex-wrap items-center gap-2 mt-2">
            <Link href={item.href} onClick={go}>
              {item.href.startsWith("/procurement")
                ? "Buyurtmani ochish"
                : item.href.includes("returns")
                  ? "Qaytarish"
                  : verbs[item.group]}
            </Link>
            <button
              type="button"
              onClick={() => {
                setShift(0);
                toggle();
              }}
            >
              {label}
            </button>
          </div>
        </div>
        <span role="img" aria-label={read ? "O‘qilgan" : "Yangi"}>
          {read ? <CircleCheck size={14} /> : <b />}
        </span>
      </article>
    </div>
  );
}
export function useNotices(user: number | undefined, path: string) {
  const list = useData(() => (user ? api.get<Notice[]>("/api/business/notices") : Promise.resolve([])), [user, path]);
  const { reload } = list;
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState("all");
  const [limit, setLimit] = useState(30);
  const storage = "ub-notices-" + user;
  const [state, setState] = useState<{ owner: string; keys: string[] } | null>(null);
  useEffect(() => {
    if (!user) return;
    const refresh = () => {
      if (!document.hidden) reload();
    };
    const timer = setInterval(refresh, 90000);
    window.addEventListener("focus", refresh);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [user, reload]);
  let read: string[] = [];
  try {
    const saved = state?.owner === storage ? state.keys : JSON.parse(localStorage.getItem(storage) || "[]");
    if (Array.isArray(saved)) read = saved;
  } catch {}
  const seen = new Set(read);
  const items = list.data ?? [];
  const unread = items.filter((i) => !seen.has(i.key)).length;
  const save = (ids: string[]) => {
    setState({ owner: storage, keys: ids });
    try {
      localStorage.setItem(storage, JSON.stringify(ids));
    } catch {}
  };
  const toggle = (key: string, on: boolean) => {
    if (on) seen.add(key);
    else seen.delete(key);
    save(items.filter((i) => seen.has(i.key)).map((i) => i.key));
  };
  const show = () => {
    reload();
    setFilter("all");
    setLimit(30);
    setOpen(true);
  };
  const filtered = items.filter((i) => filter === "all" || (filter === "new" ? !seen.has(i.key) : i.group === filter));
  const button = (
    <button className="ub-bell" onClick={show} type="button" aria-label={"Bildirishnomalar, " + unread + " ta yangi"}>
      {unread ? <BellRing size={18} /> : <Bell size={18} />}
      {unread > 0 && <b>{unread > 99 ? "99+" : unread}</b>}
    </button>
  );
  const modal = (
    <Modal open={open} onClose={() => setOpen(false)} title="Bildirishnomalar" className="ub-notices">
      <div className="flex items-center justify-between gap-3 mb-3">
        <span role="status" className="text-muted text-sm">
          {unread} ta o‘qilmagan
        </span>
        <button type="button" className="ub-link" disabled={!unread} onClick={() => save(items.map((i) => i.key))}>
          <CheckCheck size={16} />
          Hammasi o‘qildi
        </button>
      </div>
      <Segmented
        label="Bildirishnoma turi"
        value={filter}
        onChange={(v) => {
          setFilter(v);
          setLimit(30);
        }}
        options={[
          { value: "all", label: "Barcha " + items.length },
          { value: "new", label: "Yangi " + unread },
          ...[
            ["stock", "Ombor"],
            ["credit", "Nasiya"],
            ["era", "ERA"],
          ]
            .filter(([k]) => items.some((i) => i.group === k))
            .map(([value, label]) => ({ value, label })),
        ]}
      />
      <ErrorNote message={list.error} />
      {list.loading && !list.data ? (
        <Loading />
      ) : !filtered.length && !list.error ? (
        <Empty>Bu yerda xabar yo‘q</Empty>
      ) : null}
      {[true, false].map((urgent) => {
        const part = filtered.slice(0, limit).filter((i) => i.urgent === urgent);
        return part.length ? (
          <section key={String(urgent)}>
            <h3>
              <Clock3 size={14} />
              {urgent ? "Birinchi navbatda" : "Nazoratda"}
            </h3>
            {part.map((i) => (
              <SwipeRow
                key={i.key}
                item={i}
                read={seen.has(i.key)}
                toggle={() => toggle(i.key, !seen.has(i.key))}
                go={() => {
                  toggle(i.key, true);
                  setOpen(false);
                }}
              />
            ))}
          </section>
        ) : null;
      })}
      {limit < filtered.length && (
        <button type="button" className="ub-link" onClick={() => setLimit(limit + 30)}>
          Yana ko‘rsatish
        </button>
      )}
    </Modal>
  );
  return { unread, show, button, modal };
}
