"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { formatPrice } from "@/lib/utils";
import { Button, ErrorNote, Field, Input, Modal, MoneyInput, Segmented, useToast } from "@/components/ui";

/** To‘lov oynasi yopilguncha takroriy so‘rov bir xil identifikator bilan boradi. */
export function paymentRequestId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // Mahalliy tarmoqdagi HTTP panelda randomUUID bo‘lmasligi mumkin.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, n => n.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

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
  const [requestId] = useState(paymentRequestId);
  const [evidence, setEvidence] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const customer = kind === "customer_payment";
  return (
    <Modal
      open
      onClose={onClose}
      busy={busy}
      title={customer ? `${party.name}: qarz toʻlovi` : `${party.name}ga toʻlov`}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button
            busy={busy}
            disabled={!amount || (customer && amount > party.debt)}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                const payment = await api.post<{ id: number }>("/api/cash/operations", { kind, amount, method, note, requestId, evidence, [customer ? "customerId" : "supplierId"]: party.id });
                toast(`№ ${payment.id} · Toʻlov saqlandi`);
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
        {party.debt < 0 ? "Joriy bo‘nak" : "Joriy qarz"} <span className="text-price text-ink">{formatPrice(Math.abs(party.debt))}</span>
        {amount > 0 && <span className="mt-2 block">{customer && amount > party.debt ? "To‘lov qarzdan oshdi" : <>To‘lovdan so‘ng {amount > party.debt ? "bo‘nak" : "qarz"} <b>{formatPrice(Math.abs(party.debt - amount))}</b></>}</span>}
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
        <Field label="Sabab yoki izoh">
          <Input maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <Field label="Asos hujjati (ixtiyoriy)">
          <Input maxLength={120} value={evidence} onChange={e => setEvidence(e.target.value)} placeholder="Chek yoki bank hujjati №" />
        </Field>
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
