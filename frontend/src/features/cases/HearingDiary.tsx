import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { ClientMessagePanel } from "../../components/ui/ClientMessagePanel";
import { Alert, Badge, Card } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { announceIfPending } from "../../lib/approvals";
import { hasPermission, useMe } from "../../lib/auth";
import { pick } from "../../lib/cases";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { formatDate, todayInIndia } from "../../lib/format";
import type { CaseDetail, Hearing, HearingVersion, Stage } from "../../lib/types";

interface HearingValues {
  hearing_date: string;
  purpose: string;
  stage: string;
  what_happened: string;
  order_outcome: string;
  next_date: string;
  next_purpose: string;
  change_reason: string;
}
const FIELDS = ["hearing_date", "purpose", "stage", "what_happened", "order_outcome", "next_date", "next_purpose", "change_reason"] as const;

function HearingForm({ caseId, stages, hearing, onDone }: { caseId: string; stages: Stage[]; hearing?: Hearing; onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const { register, handleSubmit, setError, formState: { errors } } = useForm<HearingValues>({
    defaultValues: {
      hearing_date: hearing?.hearing_date ?? "", purpose: hearing?.purpose ?? "", stage: hearing?.stage ? String(hearing.stage) : "",
      what_happened: hearing?.what_happened ?? "", order_outcome: hearing?.order_outcome ?? "", next_date: hearing?.next_date ?? "",
      next_purpose: hearing?.next_purpose ?? "", change_reason: "",
    },
  });
  const save = useMutation({
    mutationFn: (v: HearingValues) => {
      const body = { ...v, stage: v.stage ? Number(v.stage) : null, next_date: v.next_date || null };
      return hearing ? api.patch<Hearing>(`/hearings/${hearing.public_id}/`, body) : api.post<Hearing>(`/cases/${caseId}/hearings/`, body);
    },
    onSuccess: (res) => {
      announceIfPending(res);
      void qc.invalidateQueries({ queryKey: ["case", caseId] });
      onDone();
    },
  });
  const err = (k: keyof HearingValues) => errors[k]?.message;
  return (
    <form noValidate className="grid gap-3 rounded-md border border-border p-4 sm:grid-cols-2"
      onSubmit={(e) => void handleSubmit((v) => {
        if (!v.hearing_date) { setError("hearing_date", { message: t("validation.required") }); return; }
        save.mutate(v, { onError: (error) => applyFieldErrors(error, setError, FIELDS) });
      })(e)}>
      <TextField label={t("hearings.date")} type="date" error={err("hearing_date")} {...register("hearing_date")} />
      <TextField label={t("hearings.purpose")} placeholder={t("hearings.purposeHint")} {...register("purpose")} />
      <SelectField label={t("cases.stage")} error={err("stage")} {...register("stage")}
        options={[{ value: "", label: t("hearings.noStageChange") }, ...stages.map((s) => ({ value: String(s.id), label: pick(i18n.resolvedLanguage, s.name_en, s.name_mr) }))]} />
      <div />
      <TextAreaField label={t("hearings.whatHappened")} className="sm:col-span-2" {...register("what_happened")} />
      <TextAreaField label={t("hearings.order")} className="sm:col-span-2" {...register("order_outcome")} />
      <TextField label={t("hearings.nextDate")} type="date" error={err("next_date")} {...register("next_date")} />
      <TextField label={t("hearings.nextPurpose")} {...register("next_purpose")} />
      {hearing?.is_recorded ? (
        <TextField label={t("hearings.changeReason")} className="sm:col-span-2" hint={t("hearings.changeReasonHint")} error={err("change_reason")} {...register("change_reason")} />
      ) : null}
      {save.error && !Object.keys(errors).length ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, save.error)}</Alert></div> : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={save.isPending}>{save.isPending ? t("common.saving") : t("common.save")}</Button>
        <Button variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </form>
  );
}

function Versions({ hearingId }: { hearingId: string }) {
  const { t } = useTranslation();
  const versions = useQuery({ queryKey: ["hearing-versions", hearingId], queryFn: () => api.get<HearingVersion[]>(`/hearings/${hearingId}/versions/`) });
  if (versions.isPending) return <LoadingState label={t("common.loading")} />;
  if (versions.isError) return <ErrorState message={errorMessage(t, versions.error)} />;
  return (
    <ol className="space-y-2 rounded-md border border-border p-3 text-sm">
      {versions.data.map((v) => (
        <li key={v.version}>
          <p className="font-semibold">{t("hearings.version", { n: v.version })} · {formatDate(v.created_at)} · {v.changed_by_name}{v.change_reason ? ` — ${v.change_reason}` : ""}</p>
          <p className="whitespace-pre-wrap text-fg-muted">{String(v.snapshot.what_happened || "—")}</p>
          {v.snapshot.next_date ? <p className="text-fg-muted">{t("hearings.nextDate")}: {formatDate(String(v.snapshot.next_date))}</p> : null}
        </li>
      ))}
    </ol>
  );
}

function OrderCopy({ hearing, caseId, canEdit }: { hearing: Hearing; caseId: string; canEdit: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.upload(`/hearings/${hearing.public_id}/order-copy/`, form);
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["case", caseId] }),
  });
  return (
    <span className="flex flex-wrap items-center gap-2">
      {hearing.has_order_copy ? <a className="text-primary underline" href={`/api/v1/hearings/${hearing.public_id}/order-copy/`}>{t("hearings.orderCopy")}</a> : null}
      {canEdit ? (
        <>
          <input ref={input} type="file" accept=".pdf,.jpg,.jpeg,.png" className="hidden" aria-label={t("hearings.uploadOrder")}
            onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} />
          <Button size="sm" variant="ghost" disabled={upload.isPending} onClick={() => input.current?.click()}>
            {hearing.has_order_copy ? t("hearings.replaceOrder") : t("hearings.uploadOrder")}
          </Button>
        </>
      ) : null}
      {upload.error ? <span className="text-danger">{errorMessage(t, upload.error)}</span> : null}
    </span>
  );
}

export function HearingDiary({ caseData, stages }: { caseData: CaseDetail; stages: Stage[] }) {
  const { t, i18n } = useTranslation();
  const me = useMe().data;
  const caseId = caseData.public_id;
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [history, setHistory] = useState<string | null>(null);
  const [messaging, setMessaging] = useState<string | null>(null);
  const hearings = useQuery({ queryKey: ["case", caseId, "hearings"], queryFn: () => api.get<Hearing[]>(`/cases/${caseId}/hearings/`) });
  const canRecord = hasPermission(me, "hearings.record");
  const canMessage = hasPermission(me, "messages.send_client") && caseData.clients.length > 0;
  const today = todayInIndia();

  return (
    <Card title={t("hearings.title")} actions={canRecord && !adding ? <Button size="sm" onClick={() => setAdding(true)}>{t("hearings.add")}</Button> : null}>
      {adding ? <div className="mb-4"><HearingForm caseId={caseId} stages={stages} onDone={() => setAdding(false)} /></div> : null}
      {hearings.isPending ? <LoadingState label={t("common.loading")} /> : hearings.isError ? (
        <ErrorState message={errorMessage(t, hearings.error)} onRetry={() => void hearings.refetch()} retryLabel={t("common.retry")} />
      ) : hearings.data.length === 0 ? <EmptyState title={t("hearings.empty")}>{t("hearings.emptyHint")}</EmptyState> : (
        <ol className="divide-y divide-border">
          {hearings.data.map((h) => (
            <li key={h.public_id} className="space-y-2 py-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold">
                  {formatDate(h.hearing_date)}{h.purpose ? ` · ${h.purpose}` : ""}
                  {h.stage_name_en ? <span className="font-normal text-fg-muted"> · {pick(i18n.resolvedLanguage, h.stage_name_en, h.stage_name_mr)}</span> : null}
                </p>
                <span className="flex flex-wrap items-center gap-2">
                  {h.is_recorded ? <Badge tone="success">{t("hearings.recorded")}</Badge>
                    : h.hearing_date < today ? <Badge tone="danger">{t("hearings.notRecorded")}</Badge>
                    : <Badge>{t("hearings.upcoming")}</Badge>}
                  {h.version > 1 ? <button type="button" className="text-sm text-primary underline" onClick={() => setHistory(history === h.public_id ? null : h.public_id)}>{t("hearings.edited", { n: h.version })}</button> : null}
                </span>
              </div>
              {h.what_happened ? <p className="whitespace-pre-wrap">{h.what_happened}</p> : null}
              {h.order_outcome ? <p className="whitespace-pre-wrap text-sm"><strong>{t("hearings.order")}:</strong> {h.order_outcome}</p> : null}
              {h.next_date ? <p className="text-sm">{t("hearings.nextDate")}: <strong>{formatDate(h.next_date)}</strong>{h.next_purpose ? ` · ${h.next_purpose}` : ""}</p> : null}
              <div className="flex flex-wrap items-center gap-2 text-sm">
                {canRecord && editing !== h.public_id ? <Button size="sm" variant="secondary" onClick={() => setEditing(h.public_id)}>{h.is_recorded ? t("common.edit") : t("hearings.recordOutcome")}</Button> : null}
                {canMessage && h.hearing_date >= today ? <Button size="sm" variant="secondary" onClick={() => setMessaging(messaging === h.public_id ? null : h.public_id)}>{t("hearings.remindClient")}</Button> : null}
                <OrderCopy hearing={h} caseId={caseId} canEdit={canRecord} />
              </div>
              {editing === h.public_id ? <HearingForm caseId={caseId} stages={stages} hearing={h} onDone={() => setEditing(null)} /> : null}
              {history === h.public_id ? <Versions hearingId={h.public_id} /> : null}
              {messaging === h.public_id ? (
                <ClientMessagePanel endpoint={`/hearings/${h.public_id}/client-message/`}
                  clients={caseData.clients.map((c) => ({ public_id: c.client, name: c.name }))} onClose={() => setMessaging(null)} />
              ) : null}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
