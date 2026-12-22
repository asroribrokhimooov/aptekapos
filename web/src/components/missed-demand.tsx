"use client";
import { useState } from "react";
import { api, type Product } from "@/lib/api";
import { Button, Field, Input, MoneyInput, Modal, ErrorNote, useToast } from "./ui";
import { ProductSearch } from "./pickers";

export function DemandDialog({
  query,
  initial,
  onClose,
  onDone,
}: {
  query?: string;
  initial?: Product;
  onClose: () => void;
  onDone: () => void;
}) {
  const [product, setProduct] = useState(initial);
  const [name, setName] = useState(query || "");
  const [qty, setQty] = useState(1);
  const [price, setPrice] = useState(initial?.units.find((u) => u.factor === 1)?.price || 0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const save = async () => {
    if (busy) return;
    setBusy(true);
    try {
      await api.post("/api/business/demand", { name: product?.name || name.trim(), productId: product?.id, qty, price });
      toast("Talab qayd qilindi");
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };
  return (
    <Modal
      open
      onClose={onClose}
      title="Mijoz so‘radi, tovar yo‘q"
      busy={busy}
      footer={
        <Button busy={busy} onClick={save} disabled={!(product || name.trim()) || qty < 1}>
          Talabni saqlash
        </Button>
      }
    >
      <div className="ub-stack">
        <p className="ub-hint">Bu so‘rov savdo yoki ombor qoldig‘ini o‘zgartirmaydi.</p>
        {product ? (
          <div className="ub-row justify-between">
            <strong>{product.name}</strong>
            <button
              type="button"
              className="ub-link"
              onClick={() => {
                setProduct(undefined);
                setPrice(0);
              }}
            >
              O‘zgartirish
            </button>
          </div>
        ) : (
          <>
            <ProductSearch
              onPick={(p) => {
                setProduct(p);
                setPrice(p.units.find((u) => u.factor === 1)?.price || 0);
              }}
              placeholder="Katalogdan tanlash"
            />
            <Field label="Yoki katalogda yo‘q tovar nomi">
              <Input value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
            </Field>
          </>
        )}
        <Field label={"So‘ralgan miqdor · " + (product?.baseUnit || "dona")}>
          <MoneyInput value={qty} onValue={setQty} />
        </Field>
        <Field label="Birlik narxi · ixtiyoriy">
          <MoneyInput value={price} onValue={setPrice} />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
