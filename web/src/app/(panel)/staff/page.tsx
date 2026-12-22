"use client";

import { useState } from "react";
import { CircleCheck, Plus, Send } from "lucide-react";
import { api, type Role, type User } from "@/lib/api";
import { roleHint, roleLabel, useSession } from "@/lib/session";
import { useData } from "@/lib/use-data";
import { cn, formatDateTime } from "@/lib/utils";
import { Badge, Button, Card, Empty, ErrorNote, Field, Input, Loading, Modal, PageHeader, Table, Td, Th, Toggle, useToast } from "@/components/ui";

const ROLES: Role[] = ["owner", "manager", "accountant", "storekeeper", "cashier"];

export default function StaffPage() {
  const { me } = useSession();
  const list = useData(() => api.get<User[]>("/api/staff"), []);
  const [edit, setEdit] = useState<User | "new" | null>(null);
  return (
    <>
      <PageHeader
        title="Xodimlar"
        description="Panelga kirish huquqi: rollar, PIN kod, Telegram bildirishnomalar"
        actions={
          <Button onClick={() => setEdit("new")}>
            <Plus /> Xodim qoʻshish
          </Button>
        }
      />
      <div className="mb-6 grid gap-3 md:grid-cols-5">
        {ROLES.map((r) => (
          <div key={r} className="neu rounded-[20px] p-4">
            <p className="text-[14px] font-medium">{roleLabel[r]}</p>
            <p className="mt-1 text-[12px] text-muted">{roleHint[r]}</p>
          </div>
        ))}
      </div>
      <Card>
        <ErrorNote message={list.error} />
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data?.length ? (
          <Empty>Xodim yoʻq</Empty>
        ) : (
          <Table>
            <thead>
              <tr>
                <Th>Xodim</Th>
                <Th>Rol</Th>
                <Th>Kirish</Th>
                <Th>Telegram</Th>
                <Th>Oxirgi kirish</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.map((u) => (
                <tr key={u.id} onClick={() => setEdit(u)} className={cn("cursor-pointer hover:bg-sunken/60", !u.isActive && "opacity-50")}>
                  <Td className="font-medium">
                    <button type="button" className="row-action">{u.fullName || u.username}</button> {u.id === me?.id && <Badge>siz</Badge>} {!u.isActive && <Badge tone="bad">bloklangan</Badge>}
                    <span className="block text-[12px] font-normal text-muted">
                      @{u.username}
                      {u.phone && ` · ${u.phone}`}
                    </span>
                  </Td>
                  <Td>
                    <Badge tone={u.role === "owner" ? "ink" : "neutral"}>{roleLabel[u.role]}</Badge>
                  </Td>
                  <Td className="text-[13px] text-muted">parol{u.hasPin && " + PIN"}</Td>
                  <Td className="text-[13px]">{u.telegramId ? (
                      <span className="inline-flex items-center gap-1 font-medium text-ok" title={u.notify ? "Bildirishnomalar yoqilgan" : "Bildirishnomalar oʻchiq"}>
                      <CircleCheck className="size-3.5" aria-hidden /> Ulangan{u.notify && ["owner", "manager"].includes(u.role) ? " · xabar oladi" : ""}
                      </span>
                    ) : (
                      <span className="text-muted">Ulanmagan</span>
                    )}</Td>
                  <Td className="text-[13px] whitespace-nowrap text-muted">{formatDateTime(u.lastLoginAt)}</Td>
                </tr>
              ))}
            </tbody>
          </Table>
        )}
      </Card>
      {edit && (
        <StaffForm
          user={edit === "new" ? null : edit}
          self={edit !== "new" && edit.id === me?.id}
          onClose={() => setEdit(null)}
          onSaved={() => {
            setEdit(null);
            list.reload();
          }}
        />
      )}
    </>
  );
}

function StaffForm({ user, self, onClose, onSaved }: { user: User | null; self: boolean; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [invite, setInvite] = useState(false);
  const [f, setF] = useState({
    username: user?.username ?? "",
    fullName: user?.fullName ?? "",
    role: user?.role ?? ("cashier" as Role),
    phone: user?.phone ?? "",
    password: "",
    pin: "",
    telegramId: user?.telegramId ? String(user.telegramId) : "",
    notify: user?.notify ?? true,
    isActive: user?.isActive ?? true,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    setError(null);
    const tg = f.telegramId.trim() ? Number(f.telegramId.trim()) : null;
    try {
      if (user) {
        await api.patch(`/api/staff/${user.id}`, {
          fullName: f.fullName,
          role: f.role,
          phone: f.phone,
          password: f.password || undefined,
          pin: f.pin || undefined,
          telegramId: tg ?? undefined,
          clearTelegram: !tg && Boolean(user.telegramId),
          notify: f.notify,
          isActive: f.isActive,
        });
      } else {
        await api.post("/api/staff", { username: f.username, password: invite ? undefined : f.password, fullName: f.fullName, role: f.role, phone: f.phone, pin: invite ? null : f.pin || null, telegramId: tg });
      }
      toast("Saqlandi");
      onSaved();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <Modal
      open
      onClose={onClose}
      title={user ? (user.fullName || user.username) : "Yangi xodim"}
      footer={
        <>
          <Button variant="soft" onClick={onClose}>
            Bekor
          </Button>
          <Button busy={busy} disabled={!user && (f.username.length < 3 || (invite ? !f.telegramId : f.password.length < 8))} onClick={save}>
            Saqlash
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Login">
            <Input value={f.username} disabled={Boolean(user)} onChange={(e) => setF({ ...f, username: e.target.value.replace(/[^A-Za-z0-9_.-]/g, "") })} autoComplete="off" />
          </Field>
          <Field label="F.I.Sh.">
            <Input value={f.fullName} onChange={(e) => setF({ ...f, fullName: e.target.value })} />
          </Field>
        </div>
        <Field label="Rol">
          <select value={f.role} disabled={self} onChange={(e) => setF({ ...f, role: e.target.value as Role })} className="neu-inset h-12 w-full rounded-2xl px-4 text-[15px]">
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {roleLabel[r]} — {roleHint[r]}
              </option>
            ))}
          </select>
        </Field>
        {!user && <Toggle checked={invite} onChange={setInvite} label="Parolni xodim Telegram orqali yaratsin" hint="Telegram ID majburiy. Xodim tasdiqlangandan keyin loginni tanlab, parolini oʻzi yaratadi." />}
        {!invite && <div className="grid grid-cols-2 gap-3">
          <Field label={user ? "Yangi parol (ixtiyoriy)" : "Parol"} hint="Kamida 8 belgi">
            <Input type="password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" />
          </Field>
          <Field label={user?.hasPin ? "Yangi PIN (ixtiyoriy)" : "PIN kod"} hint="4–8 raqam, kassada tez kirish va ruxsat uchun">
            <Input inputMode="numeric" type="password" value={f.pin} onChange={(e) => setF({ ...f, pin: e.target.value.replace(/\D/g, "").slice(0, 8) })} autoComplete="off" />
          </Field>
        </div>}
        <div className="grid grid-cols-2 gap-3">
          <Field label="Telefon">
            <Input value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          </Field>
          <Field label="Telegram ID" hint={<span className="inline-flex items-center gap-1"><Send className="size-3" /> botga /id yozib bilib olinadi</span>}>
            <Input inputMode="numeric" value={f.telegramId} onChange={(e) => setF({ ...f, telegramId: e.target.value.replace(/\D/g, "") })} />
          </Field>
        </div>
        {user && (
          <div className="flex flex-col gap-3 pt-1">
            {["owner", "manager"].includes(f.role) && <Toggle checked={f.notify} onChange={(v) => setF({ ...f, notify: v })} label="Telegram bildirishnomalar" hint="Kunlik hisobot, kamomad, qaytarish, muddat" />}
            {!self && <Toggle checked={f.isActive} onChange={(v) => setF({ ...f, isActive: v })} label="Faol" hint="Oʻchirilsa panelga kira olmaydi" />}
          </div>
        )}
        <ErrorNote message={error} />
      </div>
    </Modal>
  );
}
