import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { API_BASE, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatDateTime } from "../../lib/format";
import type { CaseListItem, Paginated, ResearchSessionDetail, ResearchSessionSummary } from "../../lib/types";
import { AnswerView } from "./AnswerView";
import { Disclaimer, SessionList, StatusBanner } from "./AssistantPage";
import { useAssistantStatus } from "./status";

function busy(s: ResearchSessionDetail | undefined): boolean {
  return Boolean(s?.messages.some((m) => m.status === "pending" || m.status === "running"));
}

function SaveToCase({ s }: { s: ResearchSessionDetail }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [caseId, setCaseId] = useState(s.case?.public_id ?? "");
  const cases = useQuery({ queryKey: ["cases", "for-assistant"], queryFn: () => api.get<Paginated<CaseListItem>>("/cases/"), enabled: !s.case });
  const done = (data: ResearchSessionDetail) => {
    qc.setQueryData(["assistant", "session", s.public_id], data);
    void qc.invalidateQueries({ queryKey: ["assistant", "sessions"] });
  };
  const save = useMutation({ mutationFn: () => api.post<ResearchSessionDetail>(`/ai/sessions/${s.public_id}/save-to-case/`, { case: caseId }), onSuccess: done });
  const remove = useMutation({ mutationFn: () => api.delete<ResearchSessionDetail>(`/ai/sessions/${s.public_id}/save-to-case/`), onSuccess: done });
  if (s.saved_to_case) {
    return (
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone="success">{t("assistant.savedTo", { title: s.case?.title ?? "" })}</Badge>
        {s.case ? <Link className="text-sm text-primary underline" to={`/app/cases/${s.case.public_id}`}>{t("assistant.openCase")}</Link> : null}
        {s.mine ? <Button size="sm" variant="ghost" onClick={() => remove.mutate()} disabled={remove.isPending}>{t("assistant.removeFromCase")}</Button> : null}
      </div>
    );
  }
  if (!s.mine) return null;
  return (
    <div className="flex flex-wrap items-end gap-2">
      {s.case ? <span className="text-sm">{s.case.title}</span> : (
        <SelectField label={t("assistant.saveToCaseLabel")} value={caseId} onChange={(e) => setCaseId(e.target.value)} options={[
          { value: "", label: t("assistant.chooseCase") },
          ...(cases.data?.results ?? []).map((c) => ({ value: c.public_id, label: `${c.title} (${c.internal_ref})` })),
        ]} />
      )}
      <Button size="sm" variant="secondary" onClick={() => save.mutate()} disabled={!caseId || save.isPending}>{t("assistant.saveToCase")}</Button>
      {save.isError ? <Alert tone="danger" role="alert">{errorMessage(t, save.error)}</Alert> : null}
    </div>
  );
}

function Actions({ s }: { s: ResearchSessionDetail }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [renaming, setRenaming] = useState(false);
  const lang = i18n.resolvedLanguage === "mr" ? "mr" : "en";
  const rename = useMutation({
    mutationFn: (title: string) => api.patch<ResearchSessionSummary>(`/ai/sessions/${s.public_id}/`, { title }),
    onSuccess: () => { setRenaming(false); void qc.invalidateQueries({ queryKey: ["assistant"] }); },
  });
  const remove = useMutation({
    mutationFn: () => api.delete(`/ai/sessions/${s.public_id}/`),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["assistant", "sessions"] }); void navigate("/app/assistant"); },
  });
  const link = (as: "pdf" | "docx") => `${API_BASE}/ai/sessions/${s.public_id}/export/?as=${as}&lang=${lang}`;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <a className="rounded-md border border-border px-3 py-2 text-sm font-semibold" href={link("pdf")} download>{t("assistant.exportPdf")}</a>
        <a className="rounded-md border border-border px-3 py-2 text-sm font-semibold" href={link("docx")} download>{t("assistant.exportDocx")}</a>
        {s.mine ? <Button size="sm" variant="ghost" onClick={() => setRenaming((v) => !v)}>{t("assistant.rename")}</Button> : null}
        {s.mine ? (
          <Button size="sm" variant="ghost" onClick={() => { if (window.confirm(t("assistant.confirmDelete"))) remove.mutate(); }}>{t("assistant.delete")}</Button>
        ) : null}
      </div>
      {renaming ? (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e: FormEvent<HTMLFormElement>) => {
          e.preventDefault();
          rename.mutate(String(new FormData(e.currentTarget).get("title") ?? ""));
        }}>
          <TextField label={t("assistant.titleLabel")} name="title" defaultValue={s.title} maxLength={200} required />
          <Button size="sm" type="submit" disabled={rename.isPending}>{t("common.save")}</Button>
        </form>
      ) : null}
      {rename.isError || remove.isError ? <Alert tone="danger" role="alert">{errorMessage(t, rename.error ?? remove.error)}</Alert> : null}
    </div>
  );
}

function FollowUp({ s }: { s: ResearchSessionDetail }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [question, setQuestion] = useState("");
  const ask = useMutation({
    mutationFn: () => api.post<ResearchSessionDetail>(`/ai/sessions/${s.public_id}/messages/`, { question }),
    onSuccess: (data) => { setQuestion(""); qc.setQueryData(["assistant", "session", s.public_id], data); },
  });
  return (
    <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); ask.mutate(); }}>
      <TextAreaField label={t("assistant.followUp")} value={question} onChange={(e) => setQuestion(e.target.value)} rows={2} maxLength={5000} />
      {ask.isError ? <Alert tone="danger" role="alert">{errorMessage(t, ask.error)}</Alert> : null}
      <Button type="submit" disabled={!question.trim() || ask.isPending || busy(s)}>{t("assistant.askFollowUp")}</Button>
    </form>
  );
}

export function SessionPage() {
  const { t } = useTranslation();
  const { sessionId = "" } = useParams();
  const status = useAssistantStatus();
  const q = useQuery({
    queryKey: ["assistant", "session", sessionId],
    queryFn: () => api.get<ResearchSessionDetail>(`/ai/sessions/${sessionId}/`),
    refetchInterval: (query) => (busy(query.state.data) ? 4000 : false),
  });
  if (q.isPending) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />;
  const s = q.data;
  const meta = [
    s.court && `${t("assistant.court")}: ${s.court}`,
    s.state && `${t("assistant.state")}: ${s.state}`,
    s.incident_date && `${t("assistant.incidentDate")}: ${formatDate(s.incident_date)}`,
    s.case && `${t("assistant.case")}: ${s.case.title}`,
  ].filter(Boolean).join(" · ");
  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to="/app/assistant">← {t("assistant.title")}</Link></p>
      <PageHeader title={s.title} description={`${formatDateTime(s.created_at)}${s.mine ? "" : ` · ${t("assistant.by", { name: s.author })}`}`} />
      <Disclaimer />
      <StatusBanner status={status.data} />
      <Card>
        <div className="space-y-3">
          <SaveToCase s={s} />
          <Actions s={s} />
        </div>
      </Card>
      <Card title={t("assistant.factsGiven")}>
        <p className="whitespace-pre-wrap text-sm">{s.facts}</p>
        {meta ? <p className="mt-2 text-xs text-fg-muted">{meta}</p> : null}
      </Card>
      {s.messages.length === 0 ? <EmptyState title={t("assistant.noMessages")} /> : s.messages.map((m) => (
        <Card key={m.public_id} title={m.question || t("assistant.firstAnswer")}>
          <AnswerView msg={m} />
        </Card>
      ))}
      {s.mine && status.data?.can_use ? <Card><FollowUp s={s} /></Card> : null}
    </div>
  );
}

/** Research saved to a case, shown on the case page. */
export function CaseResearchCard({ caseId }: { caseId: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["assistant", "sessions", "case", caseId], queryFn: () => api.get<ResearchSessionSummary[]>(`/ai/sessions/?case=${caseId}`) });
  return (
    <Card title={t("assistant.caseResearch")} actions={<Link className="text-sm font-semibold text-primary underline" to="/app/assistant">{t("assistant.newResearch")}</Link>}>
      {q.isPending ? <LoadingState label={t("common.loading")} /> :
        q.isError ? <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} /> :
        q.data.length === 0 ? <EmptyState title={t("assistant.noCaseResearch")} /> : <SessionList sessions={q.data} />}
    </Card>
  );
}
