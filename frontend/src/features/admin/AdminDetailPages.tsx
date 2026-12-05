import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatDateTime } from "../../lib/format";
import type { Grant, Ticket } from "../support/support";
import { TicketStatus, TicketThread } from "../support/SupportPage";

export function AdminTicketPage() {
  const { t } = useTranslation();
  const { ticketId } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "ticket", ticketId], queryFn: () => api.get<Ticket>(`/admin/tickets/${ticketId}/`) });
  const [body, setBody] = useState("");
  const [status, setStatus] = useState("");
  const act = useMutation({
    mutationFn: (payload: Record<string, unknown>) => api.post<Ticket>(`/admin/tickets/${ticketId}/`, payload),
    onSuccess: (tk) => { setBody(""); setStatus(""); qc.setQueryData(["admin", "ticket", ticketId], tk); void qc.invalidateQueries({ queryKey: ["admin", "tickets"] }); },
  });
  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(t, q.error)} />;
  const tk = q.data;
  return (
    <div className="space-y-6">
      <PageHeader title={tk.subject} description={`${tk.user.full_name} · ${tk.user.email}${tk.chamber ? ` · ${tk.chamber}` : ""}`} />
      <Card actions={<div className="flex items-center gap-2"><TicketStatus status={tk.status} />
        {tk.assignee ? <span className="text-sm text-fg-muted">→ {tk.assignee.full_name}</span>
          : <Button size="sm" variant="secondary" onClick={() => act.mutate({ assign_to_me: true })}>{t("admin.tickets.assignMe")}</Button>}</div>}>
        <TicketThread ticket={tk} />
        {tk.grants?.length ? (
          <ul className="mt-3 text-sm">
            {tk.grants.map((g) => (
              <li key={g.public_id}>{g.active ? <Link className="text-primary underline" to={`/app/admin/support/${g.public_id}`}>{t("admin.tickets.openGrant")}</Link>
                : <span className="text-fg-muted">{t("admin.tickets.grantEnded")}</span>} · {t("supportAccess.until", { date: formatDateTime(g.expires_at) })}</li>
            ))}
          </ul>
        ) : null}
        <form className="mt-4 space-y-2" onSubmit={(e) => { e.preventDefault(); act.mutate({ body, ...(status ? { status } : {}) }); }}>
          <TextAreaField label={t("admin.tickets.reply")} rows={4} value={body} onChange={(e) => setBody(e.target.value)} />
          <div className="flex flex-wrap items-end gap-2">
            <SelectField label={t("admin.tickets.setStatus")} value={status} onChange={(e) => setStatus(e.target.value)}
              options={[{ value: "", label: t("admin.tickets.keepStatus") }, ...["open", "waiting", "closed"].map((s) => ({ value: s, label: t(`support.status.${s}`) }))]} />
            <Button type="submit" disabled={act.isPending || (!body.trim() && !status)}>{t("admin.tickets.send")}</Button>
          </div>
          {act.error ? <ErrorState message={errorMessage(t, act.error)} /> : null}
        </form>
      </Card>
      <Link className="text-sm text-primary underline" to="/app/admin?tab=tickets">{t("admin.back")}</Link>
    </div>
  );
}

interface SupportCase {
  public_id: string; internal_ref: string; title: string; court_case_number: string; cnr: string; court: string; case_type: string;
  stage: string; status: string; priority: string; created_at: string;
  hearings?: { hearing_date: string; purpose: string; next_date: string | null }[]; document_count?: number;
}

function SupportCaseDetail({ grantId, caseId }: { grantId: string; caseId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "support", grantId, caseId], queryFn: () => api.get<{ case: SupportCase }>(`/admin/support/${grantId}/cases/${caseId}/`) });
  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(t, q.error)} />;
  const c = q.data.case;
  return (
    <div className="space-y-2 rounded-md bg-surface-muted p-3 text-sm">
      <p>{t("admin.support.documents", { count: c.document_count ?? 0 })}</p>
      {c.hearings?.length ? (
        <ul>{c.hearings.map((h, i) => <li key={i}>{formatDate(h.hearing_date)} · {h.purpose || "-"}{h.next_date ? ` → ${formatDate(h.next_date)}` : ""}</li>)}</ul>
      ) : <p className="text-fg-muted">{t("admin.support.noHearings")}</p>}
    </div>
  );
}

export function AdminSupportPage() {
  const { t } = useTranslation();
  const { grantId = "" } = useParams();
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["admin", "support", grantId], queryFn: () => api.get<{ grant: Grant; cases: SupportCase[] }>(`/admin/support/${grantId}/cases/`), retry: false });
  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(t, q.error)} />;
  const { grant, cases } = q.data;
  return (
    <div className="space-y-6">
      <PageHeader title={t("admin.support.viewTitle", { name: grant.chamber.name })} />
      <Alert tone="warning">{t("admin.support.logged", { date: formatDateTime(grant.expires_at) })}</Alert>
      <Card>
        {cases.length ? (
          <ul className="divide-y divide-border text-sm">
            {cases.map((c) => (
              <li key={c.public_id} className="space-y-2 py-2">
                <button type="button" className="text-left" aria-expanded={open === c.public_id} onClick={() => setOpen(open === c.public_id ? null : c.public_id)}>
                  <strong>{c.internal_ref}</strong> · {c.title} · {c.court} · {c.case_type} · <Badge>{c.status}</Badge>
                  {c.court_case_number ? ` · ${c.court_case_number}` : ""}{c.stage ? ` · ${c.stage}` : ""}
                </button>
                {open === c.public_id ? <SupportCaseDetail grantId={grantId} caseId={c.public_id} /> : null}
              </li>
            ))}
          </ul>
        ) : <EmptyState title={t("admin.support.noCases")} />}
      </Card>
      <Link className="text-sm text-primary underline" to="/app/admin?tab=support">{t("admin.back")}</Link>
    </div>
  );
}
