import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import type { Grant, Ticket } from "./support";

/** Chamber owner: give platform support time-limited, logged, read-only access to the case list. */
export function SupportAccessCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["support-access"], queryFn: () => api.get<{ max_hours: number; grants: Grant[] }>("/chamber/support-access/") });
  const tickets = useQuery({ queryKey: ["support", "tickets"], queryFn: () => api.get<Ticket[]>("/support/tickets/") });
  const [hours, setHours] = useState("24");
  const [reason, setReason] = useState("");
  const [ticket, setTicket] = useState("");
  const refresh = () => void qc.invalidateQueries({ queryKey: ["support-access"] });
  const grant = useMutation({
    mutationFn: () => api.post("/chamber/support-access/", { hours: Number(hours), reason, ticket: ticket || null }),
    onSuccess: () => { setReason(""); refresh(); },
  });
  const revoke = useMutation({ mutationFn: (id: string) => api.post(`/chamber/support-access/${id}/revoke/`), onSuccess: refresh });
  const choices = [1, 4, 24, 72].filter((h) => h <= (q.data?.max_hours ?? 72));
  return (
    <Card title={t("supportAccess.title")}>
      <div className="space-y-3">
        <p className="text-sm text-fg-muted">{t("supportAccess.explain")}</p>
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); grant.mutate(); }}>
          <SelectField label={t("supportAccess.for")} value={hours} onChange={(e) => setHours(e.target.value)}
            options={choices.map((h) => ({ value: String(h), label: t("supportAccess.hours", { count: h }) }))} />
          <SelectField label={t("supportAccess.ticket")} value={ticket} onChange={(e) => setTicket(e.target.value)}
            options={[{ value: "", label: t("supportAccess.noTicket") }, ...(tickets.data ?? []).filter((x) => x.status !== "closed").map((x) => ({ value: x.public_id, label: x.subject }))]} />
          <TextField label={t("supportAccess.reason")} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
          <Button type="submit" disabled={grant.isPending}>{t("supportAccess.grant")}</Button>
        </form>
        {grant.error ? <ErrorState message={errorMessage(t, grant.error)} /> : null}
        {q.isLoading ? <LoadingState label={t("common.loading")} /> : q.isError ? <ErrorState message={errorMessage(t, q.error)} /> : (
          <ul className="divide-y divide-border text-sm">
            {q.data?.grants.map((g) => (
              <li key={g.public_id} className="flex flex-wrap items-center gap-2 py-2">
                <Badge tone={g.active ? "warning" : "info"}>{g.active ? t("supportAccess.active") : g.revoked_at ? t("supportAccess.revoked") : t("supportAccess.expired")}</Badge>
                <span>{t("supportAccess.until", { date: formatDateTime(g.expires_at) })}</span>
                <span className="text-fg-muted">{t("supportAccess.uses", { count: g.uses })}</span>
                {g.reason ? <span className="text-fg-muted">· {g.reason}</span> : null}
                {g.active ? <Button size="sm" variant="danger" onClick={() => revoke.mutate(g.public_id)}>{t("supportAccess.revoke")}</Button> : null}
              </li>
            ))}
          </ul>
        )}
      </div>
    </Card>
  );
}

/** Chamber owner: one-time agreement to share feedback signals (never client text). Owner decision D-120 2(b). */
export function FeedbackSharingCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["feedback-sharing"],
    queryFn: () => api.get<{ enabled: boolean; agreed_at: string | null; agreed_by: string; stopped_at: string | null }>("/ai/feedback-sharing/"),
  });
  const save = useMutation({
    mutationFn: (enabled: boolean) => api.put("/ai/feedback-sharing/", { enabled }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["feedback-sharing"] }),
  });
  return (
    <Card title={t("feedbackSharing.title")}>
      {q.isLoading ? <LoadingState label={t("common.loading")} /> : q.isError ? <ErrorState message={errorMessage(t, q.error)} /> : (
        <div className="space-y-3 text-sm">
          <p>{t("feedbackSharing.what")}</p>
          <ul className="list-disc pl-5">
            <li>{t("feedbackSharing.shared")}</li>
            <li>{t("feedbackSharing.never")}</li>
            <li>{t("feedbackSharing.review")}</li>
          </ul>
          {q.data?.enabled ? (
            <Alert tone="success">{t("feedbackSharing.on", { name: q.data.agreed_by, date: q.data.agreed_at ? formatDateTime(q.data.agreed_at) : "" })}</Alert>
          ) : <Alert>{t("feedbackSharing.off")}</Alert>}
          <Button variant={q.data?.enabled ? "secondary" : "primary"} disabled={save.isPending} onClick={() => save.mutate(!q.data?.enabled)}>
            {q.data?.enabled ? t("feedbackSharing.stop") : t("feedbackSharing.agree")}
          </Button>
          {save.error ? <ErrorState message={errorMessage(t, save.error)} /> : null}
        </div>
      )}
    </Card>
  );
}
