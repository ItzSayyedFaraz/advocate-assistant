import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime, formatINR } from "../../lib/format";
import type { AppointmentInfo, Slot } from "../../lib/types";
import { ChatPanel } from "../chat/ChatPanel";
import { STATUS_TONE } from "./status";

export function AppointmentDetailPage() {
  const { appointmentId = "" } = useParams();
  const { t } = useTranslation();
  const appt = useQuery({ queryKey: ["appointment", appointmentId], queryFn: () => api.get<AppointmentInfo>(`/appointments/${appointmentId}/`) });
  if (appt.isPending) return <LoadingState label={t("common.loading")} />;
  if (appt.isError) return <ErrorState message={errorMessage(t, appt.error)} onRetry={() => void appt.refetch()} retryLabel={t("common.retry")} />;
  const a = appt.data;
  const other = a.my_role === "advocate" ? a.client.full_name : a.advocate.full_name;
  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to="/app/appointments">← {t("appointments.title")}</Link></p>
      <PageHeader title={t("appointments.with", { name: other })} />
      <Card>
        <div className="flex flex-wrap items-center gap-2">
          <strong>{formatDateTime(a.start)}</strong>
          <Badge>{t(`advocate.modes.${a.mode}`)}</Badge>
          <Badge tone={STATUS_TONE[a.status]}>{t(`appointments.status.${a.status}`)}</Badge>
        </div>
        {a.original_start && a.status === "proposed" ? <p className="mt-2 text-sm">{t("appointments.proposedFrom", { from: formatDateTime(a.original_start) })}{a.proposed_by_advocate_note ? ` — ${a.proposed_by_advocate_note}` : ""}</p> : null}
        {a.decline_reason ? <p className="mt-2 text-sm">{t("appointments.reason", { reason: a.decline_reason })}</p> : null}
        {a.fee_display ? <p className="mt-2 text-sm">{t("directory.feeInfo", { fee: formatINR(Number(a.fee_display)) })}</p> : null}
        {a.status === "accepted" && a.meeting_url ? (
          <div className="mt-3 space-y-1">
            <a className="inline-block rounded-md bg-primary px-3 py-2 text-sm font-semibold text-primary-fg" href={a.meeting_url} target="_blank" rel="noopener noreferrer">{t("appointments.joinVideo")}</a>
            <p className="text-xs text-fg-muted">{t("appointments.videoNote")}</p>
          </div>
        ) : null}
        {a.my_role === "client" && a.status === "accepted" ? (
          <dl className="mt-3 grid gap-x-4 text-sm sm:grid-cols-[auto_1fr]">
            <dt className="text-fg-muted">{t("appointments.phone")}</dt><dd>{a.advocate.phone || "—"}</dd>
            <dt className="text-fg-muted">{t("appointments.email")}</dt><dd className="break-all">{a.advocate.email || "—"}</dd>
            {a.advocate.office_address ? <><dt className="text-fg-muted">{t("appointments.office")}</dt><dd>{a.advocate.office_address}</dd></> : null}
          </dl>
        ) : null}
        {a.my_role === "advocate" ? (
          <div className="mt-3 space-y-2 text-sm">
            {a.client.email ? <p>{t("appointments.clientEmail", { email: a.client.email })}</p> : null}
            {a.note ? <p><strong>{t("appointments.clientNote")}:</strong> <span className="whitespace-pre-wrap" lang="mr">{a.note}</span></p> : null}
            {a.problem ? (
              <div className="rounded-md border border-border p-2">
                <p className="font-semibold">{t("appointments.sharedProblem")}</p>
                <p className="whitespace-pre-wrap" lang={a.problem.language}>{a.problem.text}</p>
              </div>
            ) : null}
          </div>
        ) : null}
        <Actions a={a} />
      </Card>
      {a.thread ? <Card title={t("chat.title")}><ChatPanel threadId={a.thread} /></Card> : null}
    </div>
  );
}

function Actions({ a }: { a: AppointmentInfo }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [proposing, setProposing] = useState(false);
  const [newStart, setNewStart] = useState("");
  const act = useMutation({
    mutationFn: ({ action, body }: { action: string; body?: object }) => api.post<AppointmentInfo>(`/appointments/${a.public_id}/${action}/`, body ?? {}),
    onSuccess: (updated) => {
      qc.setQueryData(["appointment", a.public_id], updated);
      void qc.invalidateQueries({ queryKey: ["appointments"] });
      setProposing(false);
    },
  });
  const slots = useQuery({
    queryKey: ["slots", a.advocate.public_id, "propose"],
    queryFn: () => api.get<Slot[]>(`/directory/advocates/${a.advocate.public_id}/slots/?days=21`),
    enabled: proposing,
  });
  const active = ["requested", "proposed", "accepted"].includes(a.status);
  return (
    <div className="mt-4 space-y-3 border-t border-border pt-3">
      {a.my_role === "advocate" && a.status === "requested" ? (
        <div className="flex flex-wrap items-end gap-2">
          <Button disabled={act.isPending} onClick={() => act.mutate({ action: "accept" })}>{t("appointments.accept")}</Button>
          <Button variant="secondary" onClick={() => setProposing(!proposing)}>{t("appointments.propose")}</Button>
          <TextField label={t("appointments.declineReason")} value={reason} onChange={(e) => setReason(e.target.value)} />
          <Button variant="danger" disabled={act.isPending} onClick={() => act.mutate({ action: "decline", body: { reason } })}>{t("appointments.decline")}</Button>
        </div>
      ) : null}
      {proposing ? (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (newStart) act.mutate({ action: "propose", body: { start: newStart, note: reason } }); }}>
          <SelectField label={t("appointments.newTime")} value={newStart} onChange={(e) => setNewStart(e.target.value)}
            options={[{ value: "", label: slots.isPending ? t("common.loading") : t("common.choose") },
              ...(slots.data ?? []).filter((s) => s.modes.includes(a.mode)).map((s) => ({ value: s.start, label: formatDateTime(s.start) }))]} />
          <Button type="submit" disabled={!newStart || act.isPending}>{t("appointments.sendProposal")}</Button>
          {slots.isError ? <Alert tone="danger">{errorMessage(t, slots.error)}</Alert> : null}
        </form>
      ) : null}
      {a.my_role === "client" && a.status === "proposed" ? (
        <div className="flex flex-wrap gap-2">
          <Button disabled={act.isPending} onClick={() => act.mutate({ action: "respond", body: { agree: true } })}>{t("appointments.agree")}</Button>
          <Button variant="secondary" disabled={act.isPending} onClick={() => act.mutate({ action: "respond", body: { agree: false } })}>{t("appointments.disagree")}</Button>
        </div>
      ) : null}
      {active ? (
        <Button size="sm" variant="ghost" disabled={act.isPending} onClick={() => { if (window.confirm(t("appointments.cancelConfirm"))) act.mutate({ action: "cancel" }); }}>{t("appointments.cancel")}</Button>
      ) : null}
      {act.error ? <Alert tone="danger">{errorMessage(t, act.error)}</Alert> : null}
    </div>
  );
}
