"use client";

import { useState } from "react";
import { CheckCircle2, Download, Plus, Trash2, Wallet } from "lucide-react";
import { api, download } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { currentPeriod, formatNumber, formatPrice } from "@/lib/utils";
import { Badge, Button, Card, Confirm, DateInput, Empty, ErrorNote, Field, Input, Loading, Modal, MoneyInput, MonthInput, monthLabel, PageHeader, Segmented, Stat, Table, Td, Th, Toggle, useToast } from "@/components/ui";

type Employee = { id: number; fullName: string; position: string; salary: number; pinfl: string; phone: string; userId: number | null; balance: number; hiredAt: string | null; isActive: boolean; expenseAccount: "9410" | "9420" };
type RunLine = {
  id: number;
  employeeId: number;
  employee: string;
  position: string;
  salary: number;
  daysNorm: number;
  daysWorked: number;
  base: number;
  vacation: number;
  sick: number;
  bonus: number;
  deduction: number;
  gross: number;
  pit: number;
  inps: number;
  social: number;
  net: number;
};
type Run = { id: number; period: string; status: "draft" | "posted"; grossTotal: number; pitTotal: number; inpsTotal: number; socialTotal: number; netTotal: number; createdAt: string; postedAt: string | null; lines: RunLine[] };
type MoneyKey = "base" | "vacation" | "sick" | "bonus" | "deduction";
const MONEY_LABELS: Record<MoneyKey, string> = { base: "Oklad (tabel boʻyicha)", vacation: "Taʼtil puli", sick: "Kasallik nafaqasi", bonus: "Mukofot", deduction: "Ushlanma" };

const monthName = monthLabel;

export default function PayrollPage() {
  const [tab, setTab] = useState<"runs" | "employees">("runs");
  return (
    <>
      <PageHeader title="Ish haqi" description="Xodimlar, oylik vedomost, JShDS va ijtimoiy soliq avtomatik hisoblanadi" />
      <Segmented
        className="mb-4"
        label="Boʻlim"
        value={tab}
        onChange={setTab}
        options={[
          { value: "runs", label: "Vedomostlar" },
          { value: "employees", label: "Xodimlar" },
        ]}
      />
      {tab === "runs" ? <Runs /> : <Employees />}
    </>
  );
}

function Runs() {
  const toast = useToast();
  const { settings } = useSession();
  const runs = useData(() => api.get<Run[]>("/api/payroll/runs"), []);
  const [period, setPeriod] = useState(currentPeriod());
  const [open, setOpen] = useState<number | null>(null);
  const run = runs.data?.find((r) => r.id === open) ?? null;

  return (
    <>
      <Card
        title="Yangi vedomost"
        actions={
          <div className="flex flex-wrap gap-2">
            <MonthInput value={period} onChange={setPeriod} />
            <Button
              onClick={async () => {
                try {
                  const r = await api.post<Run>("/api/payroll/runs", { period });
                  runs.reload();
                  setOpen(r.id);
                } catch (e) {
                  toast((e as Error).message, "bad");
                }
              }}
            >
              <Plus /> Yaratish
            </Button>
          </div>
        }
      >
        <p className="text-[13px] text-muted">
          Faol xodimlar okladi boʻyicha tuziladi. JShDS {settings?.tax.pitRate ?? 12}% (xodim maoshidan ushlanadi), ijtimoiy soliq {settings?.tax.socialRate ?? 12}% (ish beruvchi toʻlaydi). Tasdiqlanganda buxgalteriyaga yoziladi.
        </p>
      </Card>
      <Card className="mt-6">
        <ErrorNote message={runs.error} />
        {runs.loading && !runs.data ? (
          <Loading />
        ) : !runs.data?.length ? (
          <Empty>Hali vedomost yoʻq</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Oy</Th>
                <Th right>Hisoblangan</Th>
                <Th right>JShDS</Th>
                <Th right>Qoʻlga</Th>
                <Th right>Ijtimoiy soliq</Th>
                <Th>Holat</Th>
              </tr>
            </thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.id} onClick={() => setOpen(r.id)} className="cursor-pointer hover:bg-sunken/60">
                  <Td className="font-medium"><button type="button" className="row-action">{monthName(r.period)}</button></Td>
                  <Td right>{formatNumber(r.grossTotal)}</Td>
                  <Td right>{formatNumber(r.pitTotal)}</Td>
                  <Td right>{formatNumber(r.netTotal)}</Td>
                  <Td right>{formatNumber(r.socialTotal)}</Td>
                  <Td>
                    <Badge tone={r.status === "posted" ? "ok" : "warn"}>{r.status === "posted" ? "Tasdiqlangan" : "Qoralama"}</Badge>
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {run && <RunSheet run={run} onClose={() => setOpen(null)} onChanged={runs.reload} />}
    </>
  );
}

function RunSheet({ run, onClose, onChanged }: { run: Run; onClose: () => void; onChanged: () => void }) {
  const toast = useToast();
  const [edits, setEdits] = useState<Record<number, Partial<RunLine>>>({});
  const [confirm, setConfirm] = useState<"post" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const draft = run.status === "draft";
  const v = (l: RunLine, k: MoneyKey | "daysWorked" | "daysNorm") => (edits[l.id]?.[k] ?? l[k]) as number;
  const set = (l: RunLine, k: MoneyKey | "daysWorked" | "daysNorm", val: number) =>
    setEdits((all) => {
      const next: Partial<RunLine> = { ...all[l.id], [k]: val };
      // Kunlar o'zgarsa — oklad tabeldan qayta hisoblanadi (qo'lda kiritilgan oklad bekor)
      if (k === "daysWorked" || k === "daysNorm") delete next.base;
      return { ...all, [l.id]: next };
    });

  const save = async () => {
    if (!Object.keys(edits).length) return true;
    setBusy(true);
    try {
      await api.patch(`/api/payroll/runs/${run.id}`, { lines: Object.entries(edits).map(([id, e]) => ({ id: Number(id), ...e })) });
      setEdits({});
      onChanged();
      return true;
    } catch (e) {
      toast((e as Error).message, "bad");
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      wide="xl"
      title={`Ish haqi — ${monthName(run.period)}`}
      footer={
        <>
          {draft && (
            <Button variant="danger" className="mr-auto" onClick={() => setConfirm("delete")}>
              <Trash2 /> Oʻchirish
            </Button>
          )}
          <Button variant="soft" onClick={() => download(`/api/payroll/runs/${run.id}.xlsx`, undefined, `ish-haqi-${run.period}.xlsx`).catch((e) => toast(e.message, "bad"))}>
            <Download /> Excel
          </Button>
          {draft && (
            <>
              <Button variant="soft" busy={busy} disabled={!Object.keys(edits).length} onClick={save}>
                Qayta hisoblash
              </Button>
              <Button
                onClick={async () => {
                  if (await save()) setConfirm("post");
                }}
              >
                <CheckCircle2 /> Tasdiqlash
              </Button>
            </>
          )}
        </>
      }
    >
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Hisoblangan" value={formatPrice(run.grossTotal)} />
        <Stat label="JShDS" value={formatPrice(run.pitTotal)} hint={run.inpsTotal ? `sh.j. INPS ${formatNumber(run.inpsTotal)}` : undefined} />
        <Stat label="Qoʻlga beriladi" value={formatPrice(run.netTotal)} />
        <Stat label="Ijtimoiy soliq" value={formatPrice(run.socialTotal)} />
      </div>
      {run.lines.length === 0 ? (
        <Empty>Faol xodim yoʻq. «Xodimlar» boʻlimida qoʻshing va vedomostni qayta yarating.</Empty>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>Xodim</Th>
              <Th right>Tabel, kun</Th>
              <Th right>Oklad</Th>
              <Th right>Taʼtil</Th>
              <Th right>Kasallik</Th>
              <Th right>Mukofot</Th>
              <Th right>Ushlanma</Th>
              <Th right>Hisoblangan</Th>
              <Th right>JShDS</Th>
              <Th right>Qoʻlga</Th>
              <Th right>Ijt. soliq</Th>
            </tr>
          </thead>
          <tbody>
            {run.lines.map((l) => (
              <tr key={l.id}>
                <Td className="min-w-48 font-medium">
                  {l.employee}
                  <span className="block text-[12px] font-normal text-muted">
                    {l.position}
                    {l.salary ? ` · oklad ${formatNumber(l.salary)}` : ""}
                  </span>
                </Td>
                <Td right className="whitespace-nowrap">
                  {draft ? (
                    <span className="inline-flex items-center gap-1">
                      <Input aria-label="Ishlangan kunlar" inputMode="numeric" value={v(l, "daysWorked")} onChange={(e) => set(l, "daysWorked", Number(e.target.value.replace(/\D/g, "")) || 0)} className="h-10 w-14 text-center" />
                      <span className="text-muted">/</span>
                      <Input aria-label="Ish kunlari normasi" inputMode="numeric" value={v(l, "daysNorm")} onChange={(e) => set(l, "daysNorm", Number(e.target.value.replace(/\D/g, "")) || 0)} className="h-10 w-14 text-center" />
                    </span>
                  ) : l.daysNorm ? (
                    `${l.daysWorked} / ${l.daysNorm}`
                  ) : (
                    "—"
                  )}
                </Td>
                {(["base", "vacation", "sick", "bonus", "deduction"] as const).map((k) => (
                  <Td key={k} right>
                    {draft ? <MoneyInput aria-label={MONEY_LABELS[k]} value={v(l, k)} onValue={(x) => set(l, k, x)} className="ml-auto h-10 w-28 text-right" /> : l[k] ? formatNumber(l[k]) : "—"}
                  </Td>
                ))}
                <Td right>{formatNumber(l.gross)}</Td>
                <Td right className="text-muted">
                  {formatNumber(l.pit)}
                  {l.inps > 0 && <span className="block text-[11.5px]">INPS {formatNumber(l.inps)}</span>}
                </Td>
                <Td right className="font-medium">
                  {formatNumber(l.net)}
                </Td>
                <Td right className="text-muted">
                  {formatNumber(l.social)}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      {draft && Object.keys(edits).length > 0 && <p className="mt-3 text-[12px] text-warn">Oʻzgarishlar bor — «Qayta hisoblash» ni bosing.</p>}
      <p className="mt-3 text-[12px] text-muted">Tabel: oklad × ishlangan kun / oy normasi (dam olish va bayramlarsiz). Taʼtil puli va kasallik nafaqasi yalpiga qoʻshiladi: JShDS hammasidan, ijtimoiy soliq kasallik nafaqasidan tashqari. INPS — JShDS ichidan xodimning shaxsiy pensiya hisobiga (6521).</p>
      <Confirm
        open={confirm === "post"}
        title="Vedomostni tasdiqlaysizmi?"
        text={`Xarajatga ${formatPrice(run.grossTotal + run.socialTotal)} yoziladi. Xodimlarga ${formatPrice(run.netTotal)} toʻlanishi kerak boʻladi (Pul boʻlimida «Ish haqi toʻlovi»).`}
        onCancel={() => setConfirm(null)}
        confirmLabel="Tasdiqlash"
        onConfirm={async () => {
          try {
            await api.post(`/api/payroll/runs/${run.id}/post`);
            setConfirm(null);
            onChanged();
            toast("Vedomost tasdiqlandi");
          } catch (e) {
            toast((e as Error).message, "bad");
          }
        }}
      />
      <Confirm
        open={confirm === "delete"}
        danger
        title="Qoralamani oʻchirasizmi?"
        onCancel={() => setConfirm(null)}
        confirmLabel="Oʻchirish"
        onConfirm={async () => {
          await api.del(`/api/payroll/runs/${run.id}`).catch((e) => toast(e.message, "bad"));
          onChanged();
          onClose();
        }}
      />
    </Modal>
  );
}

function Employees() {
  const { can } = useSession();
  const list = useData(() => api.get<Employee[]>("/api/payroll/employees"), []);
  const [edit, setEdit] = useState<Employee | "new" | null>(null);
  const [pay, setPay] = useState<Employee | null>(null);
  const owed = list.data?.reduce((a, e) => a + Math.max(0, e.balance), 0) ?? 0;
  return (
    <>
      <Card
        title={`Xodimlar · toʻlanmagan ish haqi ${formatPrice(owed)}`}
        actions={
          <Button onClick={() => setEdit("new")}>
            <Plus /> Xodim
          </Button>
        }
      >
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.length ? (
          <Empty>Xodim qoʻshilmagan</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Xodim</Th>
                <Th>Lavozim</Th>
                <Th right>Oklad</Th>
                <Th right>Toʻlanmagan</Th>
                <Th />
              </tr>
            </thead>
            <tbody>
              {list.data.map((e) => (
                <tr key={e.id} className="hover:bg-sunken/60">
                  <Td className="cursor-pointer font-medium" >
                    <button type="button" className="cursor-pointer text-left" onClick={() => setEdit(e)}>
                      {e.fullName} {!e.isActive && <Badge>ishdan ketgan</Badge>}
                      <span className="block text-[12px] font-normal text-muted">{e.phone}</span>
                    </button>
                  </Td>
                  <Td className="text-muted">{e.position || "—"}</Td>
                  <Td right>{formatNumber(e.salary)}</Td>
                  <Td right className={e.balance > 0 ? "text-warn" : "text-muted"}>
                    {formatNumber(e.balance)}
                  </Td>
                  <Td right>
                    {can("cash") && e.balance > 0 && (
                      <Button variant="soft" className="h-9 px-3" onClick={() => setPay(e)}>
                        <Wallet /> Toʻlash
                      </Button>
                    )}
                  </Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {edit && (
        <EmployeeForm
          employee={edit === "new" ? null : edit}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            list.reload();
          }}
        />
      )}
      {pay && <SalaryPay employee={pay} onClose={() => setPay(null)} onDone={() => (setPay(null), list.reload())} />}
    </>
  );
}

function SalaryPay({ employee, onClose, onDone }: { employee: Employee; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const [amount, setAmount] = useState(employee.balance);
  const [method, setMethod] = useState("cash");
  const [busy, setBusy] = useState(false);
  return (
    <Modal
      open
      onClose={onClose}
      title={`${employee.fullName}: ish haqi toʻlovi`}
      footer={
        <Button
          busy={busy}
          disabled={!amount}
          onClick={async () => {
            setBusy(true);
            try {
              await api.post("/api/cash/operations", { kind: "salary", amount, method, employeeId: employee.id, note: "Ish haqi" });
              toast("Toʻlandi");
              onDone();
            } catch (e) {
              toast((e as Error).message, "bad");
              setBusy(false);
            }
          }}
        >
          Toʻlash
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="Summa" hint={`Toʻlanmagan: ${formatPrice(employee.balance)}`}>
          <MoneyInput autoFocus value={amount} onValue={setAmount} />
        </Field>
        <Segmented
          label="Usul"
          value={method}
          onChange={setMethod}
          options={[
            { value: "cash", label: "Naqd" },
            { value: "card", label: "Karta" },
            { value: "bank", label: "Bank" },
          ]}
        />
      </div>
    </Modal>
  );
}

function EmployeeForm({ employee, onClose, onSaved }: { employee: Employee | null; onClose: () => void; onSaved: () => void }) {
  const [f, setF] = useState({
    fullName: employee?.fullName ?? "",
    position: employee?.position ?? "",
    salary: employee?.salary ?? 0,
    pinfl: employee?.pinfl ?? "",
    phone: employee?.phone ?? "",
    hiredAt: employee?.hiredAt ?? "",
    isActive: employee?.isActive ?? true,
    expenseAccount: employee?.expenseAccount ?? ("9420" as "9410" | "9420"),
  });
  const [error, setError] = useState<string | null>(null);
  return (
    <Modal
      open
      onClose={onClose}
      title={employee ? "Xodimni tahrirlash" : "Yangi xodim"}
      footer={
        <Button
          disabled={!f.fullName.trim()}
          onClick={async () => {
            try {
              const body = { ...f, hiredAt: f.hiredAt || null, userId: employee?.userId ?? null };
              if (employee) await api.patch(`/api/payroll/employees/${employee.id}`, body);
              else await api.post("/api/payroll/employees", body);
              onSaved();
            } catch (e) {
              setError((e as Error).message);
            }
          }}
        >
          Saqlash
        </Button>
      }
    >
      <div className="flex flex-col gap-3">
        <Field label="F.I.Sh.">
          <Input autoFocus value={f.fullName} onChange={(e) => setF({ ...f, fullName: e.target.value })} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Lavozim">
            <Input value={f.position} onChange={(e) => setF({ ...f, position: e.target.value })} placeholder="Farmatsevt" />
          </Field>
          <Field label="Oklad (oyiga)">
            <MoneyInput value={f.salary} onValue={(v) => setF({ ...f, salary: v })} />
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="JShShIR (PINFL)">
            <Input inputMode="numeric" value={f.pinfl} onChange={(e) => setF({ ...f, pinfl: e.target.value.replace(/\D/g, "").slice(0, 14) })} />
          </Field>
          <Field label="Telefon">
            <Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          </Field>
        </div>
        <Field label="Ishga kirgan sana">
          <DateInput value={f.hiredAt} onChange={(v) => setF({ ...f, hiredAt: v })} />
        </Field>
        <Field label="Ish haqi xarajati" hint="Kassir va sotuvchi — sotish xarajati (9410); rahbar, hisobchi, omborchi — maʼmuriy xarajat (9420)">
          <Segmented
            label="Ish haqi xarajati"
            value={f.expenseAccount}
            onChange={(v) => setF({ ...f, expenseAccount: v })}
            options={[
              { value: "9410", label: "Savdo xodimi (9410)" },
              { value: "9420", label: "Maʼmuriy (9420)" },
            ]}
          />
        </Field>
        <Toggle checked={f.isActive} onChange={(v) => setF({ ...f, isActive: v })} label="Ishlayapti" hint="Oʻchirilsa vedomostga kirmaydi" />
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
