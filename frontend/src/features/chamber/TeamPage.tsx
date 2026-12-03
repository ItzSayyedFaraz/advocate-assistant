import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { isOwner, useMe } from "../../lib/auth";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { Invite, Member, PermissionInfo, Permissions } from "../../lib/types";

const MEMBERS_KEY = ["chamber", "members"] as const;
const INVITES_KEY = ["chamber", "invites"] as const;
const CATALOG_KEY = ["chamber", "permission-catalog"] as const;

function usePermissionCatalog() {
  return useQuery({ queryKey: CATALOG_KEY, queryFn: () => api.get<PermissionInfo[]>("/chambers/permission-catalog/"), staleTime: Infinity });
}

function PermissionEditor({ value, onChange, catalog, disabled }: {
  value: Permissions;
  onChange: (next: Permissions) => void;
  catalog: PermissionInfo[];
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <fieldset className="space-y-1" disabled={disabled}>
      <legend className="mb-1 text-sm font-semibold">{t("team.permissions")}</legend>
      <div className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
        {catalog.map((p) => (
          <label key={p.code} className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={value[p.code] === true}
              onChange={(e) => onChange({ ...value, [p.code]: e.target.checked })} />
            <span>{t(`permissions.${p.code}`, { defaultValue: p.description })}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function defaultsFor(role: "junior" | "staff", catalog: PermissionInfo[]): Permissions {
  return Object.fromEntries(catalog.map((p) => [p.code, role === "junior" ? p.junior_default : p.staff_default]));
}

function InviteForm({ catalog }: { catalog: PermissionInfo[] }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const schema = z.object({
    email: z.email(t("validation.email")),
    full_name: z.string(),
    role: z.enum(["junior", "staff"]),
  });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, reset, control, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { role: "junior", full_name: "", email: "" },
  });
  const role = useWatch({ control, name: "role" });
  const [overrides, setOverrides] = useState<Permissions>({});
  const permissions = { ...defaultsFor(role, catalog), ...overrides };
  const send = useMutation({
    mutationFn: (v: Values) => api.post<Invite>("/chambers/current/invites/", { ...v, permissions }),
    onSuccess: () => {
      reset({ role: "junior", full_name: "", email: "" });
      setOverrides({});
      void qc.invalidateQueries({ queryKey: INVITES_KEY });
    },
  });
  return (
    <Card title={t("team.inviteTitle")}>
      <form noValidate className="space-y-4"
        onSubmit={(e) => void handleSubmit((v) => send.mutate(v, { onError: (err) => applyFieldErrors(err, setError, ["email", "full_name"]) }))(e)}>
        <p className="text-sm text-fg-muted">{t("team.inviteBody")}</p>
        <div className="grid gap-4 sm:grid-cols-3">
          <TextField label={t("auth.email")} type="email" error={errors.email?.message} {...register("email")} />
          <TextField label={t("team.fullNameOptional")} {...register("full_name")} />
          <SelectField label={t("team.role")} options={[
            { value: "junior", label: t("roles.junior") }, { value: "staff", label: t("roles.staff") },
          ]} {...register("role", { onChange: () => setOverrides({}) })} />
        </div>
        <PermissionEditor catalog={catalog} value={permissions} onChange={(next) => setOverrides(next)} />
        {send.isSuccess ? <Alert tone="success">{t("team.inviteSent")}</Alert> : null}
        {send.error ? <Alert tone="danger">{errorMessage(t, send.error)}</Alert> : null}
        <Button type="submit" disabled={send.isPending}>{send.isPending ? t("common.pleaseWait") : t("team.sendInvite")}</Button>
      </form>
    </Card>
  );
}

function PendingInvites() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const invites = useQuery({ queryKey: INVITES_KEY, queryFn: () => api.get<Invite[]>("/chambers/current/invites/") });
  const revoke = useMutation({
    mutationFn: (id: string) => api.post(`/chambers/current/invites/${id}/revoke/`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: INVITES_KEY }),
  });
  return (
    <Card title={t("team.pendingInvites")}>
      {invites.isPending ? <LoadingState label={t("common.loading")} /> : invites.isError ? (
        <ErrorState message={errorMessage(t, invites.error)} onRetry={() => void invites.refetch()} retryLabel={t("common.retry")} />
      ) : invites.data.length === 0 ? <EmptyState title={t("team.noPendingInvites")} /> : (
        <ul className="divide-y divide-border">
          {invites.data.map((inv) => (
            <li key={inv.public_id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div>
                <p className="font-semibold break-all">{inv.full_name || inv.email}</p>
                <p className="text-sm text-fg-muted">
                  {inv.full_name ? `${inv.email} · ` : ""}{t(`roles.${inv.role}`)} ·{" "}
                  {inv.is_expired ? t("team.expired") : t("team.expires", { date: formatDate(inv.expires_at) })}
                </p>
              </div>
              <Button variant="secondary" size="sm" disabled={revoke.isPending} onClick={() => revoke.mutate(inv.public_id)}>
                {t("team.revoke")}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {revoke.error ? <Alert tone="danger">{errorMessage(t, revoke.error)}</Alert> : null}
    </Card>
  );
}

function MemberRow({ member, canManage, catalog, isSelf }: {
  member: Member;
  canManage: boolean;
  catalog: PermissionInfo[];
  isSelf: boolean;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Permissions>(member.permissions);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const refresh = () => void qc.invalidateQueries({ queryKey: MEMBERS_KEY });
  const update = useMutation({
    mutationFn: (body: { permissions?: Permissions; status?: "active" | "suspended" }) =>
      api.patch<Member>(`/chambers/current/members/${member.public_id}/`, body),
    onSuccess: () => { setEditing(false); refresh(); },
  });
  const remove = useMutation({
    mutationFn: () => api.post(`/chambers/current/members/${member.public_id}/remove/`),
    onSuccess: refresh,
  });
  const manageable = canManage && member.role !== "owner";

  return (
    <li className="space-y-3 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-semibold">{member.full_name}{isSelf ? ` (${t("team.you")})` : ""}</p>
          <p className="text-sm break-all text-fg-muted">{member.email}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Badge>{t(`roles.${member.role}`)}</Badge>
          {member.status === "suspended" ? <Badge tone="warning">{t("team.status.suspended")}</Badge> : null}
        </div>
      </div>
      {manageable ? (
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" onClick={() => { setDraft(member.permissions); setEditing((v) => !v); }}>
            {t("team.editPermissions")}
          </Button>
          <Button size="sm" variant="secondary" disabled={update.isPending}
            onClick={() => update.mutate({ status: member.status === "active" ? "suspended" : "active" })}>
            {member.status === "active" ? t("team.suspend") : t("team.reactivate")}
          </Button>
          {confirmRemove ? (
            <>
              <span className="self-center text-sm">{t("team.confirmRemove", { name: member.full_name })}</span>
              <Button size="sm" disabled={remove.isPending} onClick={() => remove.mutate()}>{t("common.yesRemove")}</Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirmRemove(false)}>{t("common.cancel")}</Button>
            </>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setConfirmRemove(true)}>{t("team.remove")}</Button>
          )}
        </div>
      ) : null}
      {editing ? (
        <div className="space-y-3 rounded-md border border-border p-3">
          <PermissionEditor catalog={catalog} value={draft} onChange={setDraft} disabled={update.isPending} />
          <div className="flex gap-2">
            <Button size="sm" disabled={update.isPending} onClick={() => update.mutate({ permissions: draft })}>{t("common.save")}</Button>
            <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>{t("common.cancel")}</Button>
          </div>
        </div>
      ) : null}
      {update.error ? <Alert tone="danger">{errorMessage(t, update.error)}</Alert> : null}
      {remove.error ? <Alert tone="danger">{errorMessage(t, remove.error)}</Alert> : null}
    </li>
  );
}

export function TeamPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const active = me?.membership?.status === "active";
  const members = useQuery({ queryKey: MEMBERS_KEY, queryFn: () => api.get<Member[]>("/chambers/current/members/"), enabled: active });
  const catalog = usePermissionCatalog();
  if (!me) return null;
  if (!me.membership) {
    return <Alert>{t("team.noChamber")} {me.account_type === "advocate" ? <Link className="underline" to="/app/chamber">{t("home.stepChamber")}</Link> : null}</Alert>;
  }
  if (!active) return <Alert tone="warning">{t("errors.membership_suspended")}</Alert>;
  const owner = isOwner(me);

  return (
    <div className="space-y-6">
      <PageHeader title={t("team.title")} description={me.membership.chamber.name} />
      <Card title={t("team.members")}>
        {members.isPending || catalog.isPending ? <LoadingState label={t("common.loading")} /> : members.isError ? (
          <ErrorState message={errorMessage(t, members.error)} onRetry={() => void members.refetch()} retryLabel={t("common.retry")} />
        ) : catalog.isError ? <ErrorState message={errorMessage(t, catalog.error)} /> : members.data.length === 0 ? (
          <EmptyState title={t("team.noMembers")} />
        ) : (
          <ul className="divide-y divide-border">
            {members.data.map((m) => (
              <MemberRow key={m.public_id} member={m} canManage={owner} catalog={catalog.data} isSelf={m.email === me.email} />
            ))}
          </ul>
        )}
      </Card>
      {owner && catalog.data ? <InviteForm catalog={catalog.data} /> : null}
      {owner ? <PendingInvites /> : null}
    </div>
  );
}
