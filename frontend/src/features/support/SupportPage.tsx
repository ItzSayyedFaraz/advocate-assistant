import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import { TICKET_CATEGORIES, type Ticket } from "./support";

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

export function TicketStatus({ status }: { status: Ticket["status"] }) {
  const { t } = useTranslation();
  return <Badge tone={status === "closed" ? "info" : status === "waiting" ? "warning" : "success"}>{t(`support.status.${status}`)}</Badge>;
}

export function TicketThread({ ticket }: { ticket: Ticket }) {
  const { t } = useTranslation();
  return (
    <ol className="space-y-3">
      {(ticket.messages ?? []).map((m, i) => (
        <li key={i} className={`rounded-md border p-3 ${m.from_support ? "border-primary/40 bg-primary/5" : "border-border"}`}>
          <p className="text-xs text-fg-muted">{m.from_support ? t("support.fromSupport", { name: m.author }) : m.author} · {formatDateTime(m.created_at)}</p>
          <p className="whitespace-pre-wrap text-sm">{m.body}</p>
        </li>
      ))}
    </ol>
  );
}

export function SupportPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const q = useQuery({ queryKey: ["support", "tickets"], queryFn: () => api.get<Ticket[]>("/support/tickets/") });
  const [form, setForm] = useState({ category: "technical", subject: "", body: "" });
  const create = useMutation({
    mutationFn: () => api.post<Ticket>("/support/tickets/", form),
    onSuccess: (tk) => { void qc.invalidateQueries({ queryKey: ["support"] }); void navigate(`/app/support/${tk.public_id}`); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); create.mutate(); };
  return (
    <div className="space-y-6">
      <PageHeader title={t("support.title")} description={t("support.description")} />
      <Card title={t("support.new")}>
        <form className="space-y-3" onSubmit={submit}>
          <Alert tone="warning">{t("support.noConfidential")}</Alert>
          <SelectField label={t("support.category")} value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}
            options={TICKET_CATEGORIES.map((c) => ({ value: c, label: t(`support.categories.${c}`) }))} />
          <TextField label={t("support.subject")} value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })}
            error={fieldError(create.error, "subject")} maxLength={200} />
          <TextAreaField label={t("support.body")} rows={4} value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })}
            error={fieldError(create.error, "body")} />
          <Button type="submit" disabled={create.isPending}>{t("support.send")}</Button>
          {create.error && !fieldError(create.error, "subject") && !fieldError(create.error, "body") ? <ErrorState message={errorMessage(t, create.error)} /> : null}
        </form>
      </Card>
      <Card title={t("support.mine")}>
        {q.isLoading ? <LoadingState label={t("common.loading")} /> : q.isError ? <ErrorState message={errorMessage(t, q.error)} />
          : !q.data?.length ? <EmptyState title={t("support.none")} /> : (
            <ul className="divide-y divide-border">
              {q.data.map((tk) => (
                <li key={tk.public_id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                  <Link className="font-semibold text-primary underline" to={`/app/support/${tk.public_id}`}>{tk.subject}</Link>
                  <TicketStatus status={tk.status} />
                  <span className="text-fg-muted">{formatDateTime(tk.last_activity_at)}</span>
                </li>
              ))}
            </ul>
          )}
      </Card>
    </div>
  );
}

export function SupportTicketPage() {
  const { t } = useTranslation();
  const { ticketId } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["support", "ticket", ticketId], queryFn: () => api.get<Ticket>(`/support/tickets/${ticketId}/`) });
  const [body, setBody] = useState("");
  const act = useMutation({
    mutationFn: (payload: Record<string, unknown>) => api.post<Ticket>(`/support/tickets/${ticketId}/`, payload),
    onSuccess: (tk) => { setBody(""); qc.setQueryData(["support", "ticket", ticketId], tk); void qc.invalidateQueries({ queryKey: ["support", "tickets"] }); },
  });
  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(t, q.error)} />;
  const tk = q.data;
  return (
    <div className="space-y-6">
      <PageHeader title={tk.subject} description={t(`support.categories.${tk.category}`)} />
      <Card actions={<TicketStatus status={tk.status} />}>
        <TicketThread ticket={tk} />
        <form className="mt-4 space-y-2" onSubmit={(e) => { e.preventDefault(); act.mutate({ body }); }}>
          <TextAreaField label={t("support.reply")} rows={3} value={body} onChange={(e) => setBody(e.target.value)} error={fieldError(act.error, "body")} />
          <div className="flex gap-2">
            <Button type="submit" disabled={act.isPending || body.trim().length < 2}>{t("support.sendReply")}</Button>
            {tk.status !== "closed" ? <Button variant="ghost" onClick={() => act.mutate({ close: true })}>{t("support.close")}</Button> : null}
          </div>
        </form>
        <p className="mt-3 text-xs text-fg-muted">{t("support.accessHint")} <Link className="underline" to="/app/settings">{t("nav.settings")}</Link></p>
      </Card>
      <Link className="text-sm text-primary underline" to="/app/support">{t("support.back")}</Link>
    </div>
  );
}
