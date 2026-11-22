"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { formatPrice } from "@/lib/utils";
import { Button, ErrorNote, Field, Input, Modal, MoneyInput, Segmented, useToast } from "@/components/ui";

/** Qarz to'lovi: mijozdan qabul qilish yoki yetkazib beruvchiga to'lash. */
export function PaymentModal({
  kind,
  party,
  onClose,
  onDone,
}: {
  kind: "customer_payment" | "supplier_payment";
  party: { id: number; name: string; debt: number };
  onClose: () => void;
  onDone: () => void;
}) {
  const toast = useToast();
  const [amount, setAmount] = useState(Math.max(0, party.debt));
  const [method, setMethod] = useState("cash");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const customer = kind === "customer_payment";
  return (
    <Modal
      open
      onClose={onClose}
      title={customer ? `${party.name}: qarz toʻlovi` : `${party.name}ga toʻlov`}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button
            busy={busy}
            disabled={!amount}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                await api.post("/api/cash/operations", { kind, amount, method, note, [customer ? "customerId" : "supplierId"]: party.id });
                toast("Toʻlov saqlandi");
                onDone();
              } catch (e) {
                setError((e as Error).message);
                setBusy(false);
              }
            }}
          >
            Saqlash
          </Button>
        </>
      }
    >
      <p className="mb-4 text-[14px] text-muted">
        Joriy qarz: <span className="text-price text-ink">{formatPrice(party.debt)}</span>
      </p>
      <div className="flex flex-col gap-3">
        <Field label="Summa">
          <MoneyInput autoFocus value={amount} onValue={setAmount} />
        </Field>
        <Field label="Usul">
          <Segmented
            label="Usul"
            value={method}
            onChange={setMethod}
            options={[
              { value: "cash", label: "Naqd" },
              { value: "card", label: "Karta" },
              { value: "transfer", label: "Oʻtkazma" },
              { value: "bank", label: "Bank" },
            ]}
          />
        </Field>
        <Field label="Izoh">
          <Input value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
