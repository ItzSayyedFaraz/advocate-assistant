import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { ME_KEY } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatDateTime } from "../../lib/format";
import type { Me } from "../../lib/types";

interface DataExport {
  public_id: string; scope: "personal" | "chamber"; status: "pending" | "running" | "done" | "failed"; size: number;
  file_count: number; created_at: string; finished_at: string | null; expires_at: string | null; download_url: string | null;
}
interface Deletion {
  pending: { due_at: string; requested_at: string; chamber: boolean } | null;
  requirements: { is_owner: boolean; chamber_export_ready: boolean; other_members: number; is_platform_admin: boolean; grace_days: number };
  needs_code: boolean; confirm_word: string;
}

function size(bytes: number) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function useExports() {
  return useQuery({
    queryKey: ["privacy", "exports"],
    queryFn: () => api.get<{ exports: DataExport[]; can_export_chamber: boolean }>("/privacy/exports/"),
    refetchInterval: (q) => (q.state.data?.exports.some((e) => e.status === "pending" || e.status === "running") ? 3000 : false),
  });
}

/** "Export my data": a ZIP of readable JSON and the stored files (D-135). */
export function YourDataCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useExports();
  const start = useMutation({
    mutationFn: (scope: "personal" | "chamber") => api.post<DataExport>("/privacy/exports/", { scope }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["privacy"] }),
  });
  const busy = start.isPending || Boolean(q.data?.exports.some((e) => e.status === "pending" || e.status === "running"));
  return (
    <Card title={t("privacy.export.title")}>
      <div className="space-y-3">
        <p className="text-sm text-fg-muted">{t("privacy.export.explain")}</p>
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy} onClick={() => start.mutate("personal")}>{t("privacy.export.personal")}</Button>
          {q.data?.can_export_chamber ? (
            <Button variant="secondary" disabled={busy} onClick={() => start.mutate("chamber")}>{t("privacy.export.chamber")}</Button>
          ) : null}
        </div>
        {start.error ? <ErrorState message={errorMessage(t, start.error)} /> : null}
        {q.isLoading ? <LoadingState label={t("common.loading")} /> : q.isError ? <ErrorState message={errorMessage(t, q.error)} /> : (
          q.data?.exports.length ? (
            <ul className="divide-y divide-border text-sm">
              {q.data.exports.map((e) => (
                <li key={e.public_id} className="flex flex-wrap items-center gap-2 py-2">
                  <strong>{t(`privacy.export.scopes.${e.scope}`)}</strong>
                  <Badge tone={e.status === "done" ? "success" : e.status === "failed" ? "danger" : "info"}>{t(`privacy.export.status.${e.status}`)}</Badge>
                  <span className="text-fg-muted">{formatDateTime(e.created_at)}</span>
                  {e.status === "done" && e.download_url ? (
                    <>
                      <a className="text-primary underline" href={e.download_url}>{t("privacy.export.download", { size: size(e.size) })}</a>
                      {e.expires_at ? <span className="text-fg-muted">{t("privacy.export.until", { date: formatDate(e.expires_at) })}</span> : null}
                    </>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : <p className="text-sm text-fg-muted">{t("privacy.export.none")}</p>
        )}
        <p className="text-xs text-fg-muted">{t("privacy.export.confidential")}</p>
      </div>
    </Card>
  );
}

/** "Delete my account": 30 days to change one's mind; an owner must export the chamber first (D-136). */
export function DeleteAccountCard({ me }: { me: Me }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["privacy", "deletion"], queryFn: () => api.get<Deletion>("/privacy/deletion/") });
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [confirm, setConfirm] = useState("");
  const del = useMutation({
    mutationFn: () => api.post<Deletion>("/privacy/deletion/", { password, code, confirm }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["privacy"] }); void qc.invalidateQueries({ queryKey: ME_KEY }); },
  });
  const fieldErr = (f: string) => (del.error instanceof ApiError ? del.error.fieldErrors[f]?.[0] : undefined);
  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(t, q.error)} />;
  const r = q.data.requirements;
  const blocked = r.is_platform_admin || (r.is_owner && !r.chamber_export_ready);
  const submit = (e: FormEvent) => { e.preventDefault(); del.mutate(); };
  return (
    <Card title={t("privacy.delete.title")}>
      <div className="space-y-3 text-sm">
        <p>{t("privacy.delete.explain", { days: r.grace_days })}</p>
        <ul className="list-disc space-y-1 pl-5 text-fg-muted">
          <li>{t("privacy.delete.kept")}</li>
          <li>{t("privacy.delete.forum")}</li>
          {r.is_owner ? <li><strong>{t("privacy.delete.owner", { count: r.other_members })}</strong></li> : null}
        </ul>
        {r.is_platform_admin ? <Alert tone="warning">{t("privacy.delete.admin")}</Alert> : null}
        {r.is_owner && !r.chamber_export_ready ? <Alert tone="warning">{t("privacy.delete.exportFirst")}</Alert> : null}
        {!open ? (
          <Button variant="danger" disabled={blocked} onClick={() => setOpen(true)}>{t("privacy.delete.start")}</Button>
        ) : (
          <form className="space-y-2" onSubmit={submit}>
            <TextField label={t("privacy.delete.password")} type="password" autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} error={fieldErr("password")} required />
            {me.totp_enabled ? (
              <TextField label={t("privacy.delete.code")} inputMode="numeric" autoComplete="one-time-code" value={code}
                onChange={(e) => setCode(e.target.value)} error={fieldErr("code")} required />
            ) : null}
            <TextField label={t("privacy.delete.confirm", { word: q.data.confirm_word })} value={confirm}
              onChange={(e) => setConfirm(e.target.value)} error={fieldErr("confirm")} required />
            <div className="flex gap-2">
              <Button type="submit" variant="danger" disabled={del.isPending || confirm.trim() !== q.data.confirm_word}>{t("privacy.delete.submit")}</Button>
              <Button type="button" variant="ghost" onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
            </div>
            {del.error && !fieldErr("password") && !fieldErr("code") && !fieldErr("confirm") ? <ErrorState message={errorMessage(t, del.error)} /> : null}
          </form>
        )}
      </div>
    </Card>
  );
}

/** What a person sees while their account waits to be erased: the date, cancel, their exports. */
export function AccountClosingView({ me }: { me: Me }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const cancel = useMutation({
    mutationFn: () => api.post("/privacy/deletion/cancel/"),
    onSuccess: () => { void qc.invalidateQueries(); },
  });
  return (
    <div className="space-y-6">
      <PageHeader title={t("privacy.closing.title")} />
      <Alert tone="warning">{t("privacy.closing.body", { date: me.deletion_due_at ? formatDate(me.deletion_due_at) : "" })}</Alert>
      <Card>
        <div className="space-y-3">
          <p className="text-sm">{t("privacy.closing.cancelExplain")}</p>
          <Button disabled={cancel.isPending} onClick={() => cancel.mutate()}>{t("privacy.closing.cancel")}</Button>
          {cancel.error ? <ErrorState message={errorMessage(t, cancel.error)} /> : null}
        </div>
      </Card>
      <YourDataCard />
    </div>
  );
}
