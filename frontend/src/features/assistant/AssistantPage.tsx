import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { CheckboxGroup, SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import type {
  AssistantStatus, CaseDetail, CaseDocumentInfo, CaseListItem, Paginated, ResearchSessionDetail, ResearchSessionSummary,
} from "../../lib/types";
import { DictationPanel } from "../dictation/DictationPanel";
import { useAssistantStatus } from "./status";

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

/** Which engine answers, and the warning that matters for it. */
export function StatusBanner({ status }: { status: AssistantStatus | undefined }) {
  const { t } = useTranslation();
  if (!status) return null;
  return (
    <div className="space-y-2">
      <p className="text-sm text-fg-muted">
        {status.mode === "ai" ? t("assistant.modeAi", { model: status.model }) : t("assistant.modeSources")}
      </p>
      {status.external ? <Alert tone="warning" role="alert">{t("assistant.externalWarning")}</Alert> : null}
    </div>
  );
}

export function Disclaimer() {
  const { t } = useTranslation();
  return <Alert tone="warning">{t("assistant.disclaimer")}</Alert>;
}

function NewResearchForm() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [facts, setFacts] = useState("");
  const [caseId, setCaseId] = useState("");
  const [docs, setDocs] = useState<string[]>([]);
  const [incident, setIncident] = useState("");
  const [dictating, setDictating] = useState(false);
  const cases = useQuery({ queryKey: ["cases", "for-assistant"], queryFn: () => api.get<Paginated<CaseListItem>>("/cases/") });
  const caseDocs = useQuery({
    queryKey: ["case", caseId, "documents", ""], enabled: Boolean(caseId),
    queryFn: () => api.get<CaseDocumentInfo[]>(`/cases/${caseId}/documents/?`),
  });
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<ResearchSessionDetail>("/ai/sessions/", body),
    onSuccess: (s) => void navigate(`/app/assistant/${s.public_id}`),
  });

  async function pickCase(id: string) {
    setCaseId(id);
    setDocs([]);
    if (!id) return;
    const detail = await api.get<CaseDetail>(`/cases/${id}/`).catch(() => null);
    if (detail?.date_of_offence && !incident) setIncident(detail.date_of_offence);
  }

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    create.mutate({
      facts, question: String(data.get("question") ?? ""), court: String(data.get("court") ?? ""),
      state: String(data.get("state") ?? ""), language: String(data.get("language") ?? "en"),
      incident_date: incident || null, case: caseId || null, case_documents: docs,
    });
  }

  const err = create.error;
  const lang = i18n.resolvedLanguage === "mr" ? "mr" : "en";
  return (
    <Card title={t("assistant.newTitle")}>
      <form className="space-y-3" onSubmit={submit}>
        <TextAreaField label={t("assistant.facts")} value={facts} onChange={(e) => setFacts(e.target.value)} required rows={6}
          maxLength={20000} placeholder={t("assistant.factsPlaceholder")} error={fieldError(err, "facts")} />
        <Button size="sm" variant="secondary" onClick={() => setDictating((v) => !v)} aria-expanded={dictating}>🎤 {t("assistant.dictate")}</Button>
        {dictating ? (
          <DictationPanel defaultLang={lang === "mr" ? "mr-IN" : "en-IN"} insertLabel={t("assistant.useDictation")}
            onInsert={(text) => { setFacts((f) => (f ? `${f.trimEnd()}\n${text}` : text)); setDictating(false); }}
            onClose={() => setDictating(false)} />
        ) : null}
        <TextField label={t("assistant.question")} name="question" maxLength={5000} placeholder={t("assistant.questionPlaceholder")} />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField label={t("assistant.linkCase")} value={caseId} onChange={(e) => void pickCase(e.target.value)} options={[
            { value: "", label: t("assistant.noCase") },
            ...(cases.data?.results ?? []).map((c) => ({ value: c.public_id, label: `${c.title} (${c.internal_ref})` })),
          ]} error={fieldError(err, "case")} />
          <TextField label={t("assistant.incidentDate")} type="date" value={incident} onChange={(e) => setIncident(e.target.value)}
            hint={t("assistant.incidentHint")} />
          <TextField label={t("assistant.court")} name="court" maxLength={200} />
          <TextField label={t("assistant.state")} name="state" maxLength={80} defaultValue="Maharashtra" />
          <SelectField label={t("assistant.answerLanguage")} name="language" defaultValue={lang} options={[
            { value: "en", label: "English" }, { value: "mr", label: "मराठी" }, { value: "hi", label: "हिन्दी" },
          ]} />
        </div>
        {caseId ? (
          caseDocs.isPending ? <LoadingState label={t("common.loading")} /> :
          caseDocs.data?.length ? (
            <CheckboxGroup legend={t("assistant.caseDocuments")} value={docs} onChange={setDocs}
              options={caseDocs.data.filter((d) => !d.archived_at).map((d) => ({ value: d.public_id, label: d.title }))}
              error={fieldError(err, "case_documents")} />
          ) : <p className="text-sm text-fg-muted">{t("assistant.noCaseDocuments")}</p>
        ) : null}
        {caseId ? <p className="text-xs text-fg-muted">{t("assistant.caseDocumentsHint")}</p> : null}
        {err && !fieldError(err, "facts") ? <Alert tone="danger" role="alert">{errorMessage(t, err)}</Alert> : null}
        <Button type="submit" disabled={create.isPending || !facts.trim()}>{create.isPending ? t("assistant.starting") : t("assistant.ask")}</Button>
      </form>
    </Card>
  );
}

export function SessionList({ sessions }: { sessions: ResearchSessionSummary[] }) {
  const { t } = useTranslation();
  return (
    <ul className="divide-y divide-border">
      {sessions.map((s) => (
        <li key={s.public_id} className="space-y-1 py-2">
          <Link className="font-semibold text-primary underline" to={`/app/assistant/${s.public_id}`}>{s.title}</Link>
          <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
            <span>{formatDateTime(s.updated_at)}</span>
            {s.case ? <span>· {s.case.title}</span> : null}
            {s.saved_to_case ? <Badge tone="success">{t("assistant.savedToCase")}</Badge> : null}
            {!s.mine ? <span>· {t("assistant.by", { name: s.author })}</span> : null}
          </div>
        </li>
      ))}
    </ul>
  );
}

export function AssistantPage() {
  const { t } = useTranslation();
  const status = useAssistantStatus();
  const history = useQuery({ queryKey: ["assistant", "sessions"], queryFn: () => api.get<ResearchSessionSummary[]>("/ai/sessions/") });
  return (
    <div className="space-y-4">
      <PageHeader title={t("assistant.title")} description={t("assistant.description")} />
      <Disclaimer />
      {status.isError ? <ErrorState message={errorMessage(t, status.error)} onRetry={() => void status.refetch()} retryLabel={t("common.retry")} /> : null}
      <StatusBanner status={status.data} />
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        {status.data?.can_use === false ? <Alert tone="warning">{t("assistant.noPermission")}</Alert> : status.data ? <NewResearchForm /> : <LoadingState label={t("common.loading")} />}
        <Card title={t("assistant.history")}>
          {history.isPending ? <LoadingState label={t("common.loading")} /> :
            history.isError ? <ErrorState message={errorMessage(t, history.error)} onRetry={() => void history.refetch()} retryLabel={t("common.retry")} /> :
            history.data.length === 0 ? <EmptyState title={t("assistant.noHistory")} /> : <SessionList sessions={history.data} />}
        </Card>
      </div>
    </div>
  );
}
