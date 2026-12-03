import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { announceIfPending } from "../../lib/approvals";
import { hasPermission, useMe } from "../../lib/auth";
import { amount, pick, useCaseTypes } from "../../lib/cases";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatINR } from "../../lib/format";
import { localName, useCourts } from "../../lib/reference";
import { TEMPLATE_CATEGORIES, type CaseDetail, type CaseDocumentInfo, type CaseNote, type DraftInfo, type Paginated, type PresetInfo, type RecordDetail, type Task, type TemplateInfo, type TimelineEvent } from "../../lib/types";
import { CaseResearchCard } from "../assistant/SessionPage";
import { TaskForm } from "../tasks/TaskForm";
import { HearingDiary } from "./HearingDiary";

function CaseTasks({ caseData }: { caseData: CaseDetail }) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  const tasks = useQuery({ queryKey: ["tasks", "case", caseData.public_id], queryFn: () => api.get<Task[]>(`/tasks/?case=${caseData.public_id}`) });
  return (
    <Card title={t("tasks.title")} actions={<Button size="sm" variant="secondary" onClick={() => setAdding((a) => !a)}>{adding ? t("common.cancel") : t("tasks.new")}</Button>}>
      {adding ? <div className="mb-3"><TaskForm fixedCase={{ public_id: caseData.public_id, title: caseData.title }} onDone={() => setAdding(false)} /></div> : null}
      {tasks.isPending ? <LoadingState label={t("common.loading")} /> : tasks.isError ? (
        <ErrorState message={errorMessage(t, tasks.error)} onRetry={() => void tasks.refetch()} retryLabel={t("common.retry")} />
      ) : tasks.data.length === 0 ? <EmptyState title={t("tasks.emptyCase")} /> : (
        <ul className="divide-y divide-border text-sm">
          {tasks.data.map((x) => (
            <li key={x.public_id} className="py-2">
              <Link className="font-semibold text-primary underline" to={`/app/tasks/${x.public_id}`}>{x.title}</Link>
              <span className="text-fg-muted"> · {t(`tasks.status.${x.status}`)} · {x.assignee?.full_name ?? t("tasks.unassigned")}{x.deadline ? ` · ${formatDate(x.deadline)}` : ""}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function CaseFilesCard({ caseId }: { caseId: string }) {
  const { t } = useTranslation();
  const docs = useQuery({ queryKey: ["case", caseId, "documents", ""], queryFn: () => api.get<CaseDocumentInfo[]>(`/cases/${caseId}/documents/?`) });
  return (
    <Card title={t("files.title")} actions={<Link className="text-sm font-semibold text-primary underline" to={`/app/cases/${caseId}/files`}>{t("files.open")}</Link>}>
      {docs.isPending ? <LoadingState label={t("common.loading")} /> : docs.isError ? (
        <ErrorState message={errorMessage(t, docs.error)} onRetry={() => void docs.refetch()} retryLabel={t("common.retry")} />
      ) : docs.data.length === 0 ? <EmptyState title={t("files.empty")} /> : (
        <ul className="text-sm">
          {docs.data.slice(0, 5).map((d) => <li key={d.public_id}>{d.title} <span className="text-fg-muted">· v{d.current_version?.number ?? 1} · {formatDate(d.updated_at)}</span></li>)}
          {docs.data.length > 5 ? <li className="text-fg-muted">{t("files.more", { count: docs.data.length - 5 })}</li> : null}
        </ul>
      )}
    </Card>
  );
}

function CaseDrafts({ caseId }: { caseId: string }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [adding, setAdding] = useState(false);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("");
  const [template, setTemplate] = useState("");
  const [preset, setPreset] = useState("");
  const [language, setLanguage] = useState<"mr" | "en">("mr");
  const drafts = useQuery({ queryKey: ["case", caseId, "drafts"], queryFn: () => api.get<DraftInfo[]>(`/cases/${caseId}/drafts/`) });
  const templates = useQuery({ queryKey: ["templates", ""], queryFn: () => api.get<TemplateInfo[]>("/templates/?"), enabled: adding });
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get<PresetInfo[]>("/presets/"), enabled: adding });
  const create = useMutation({
    mutationFn: () => api.post<DraftInfo>(`/cases/${caseId}/drafts/`, { title, template: template || null, preset: preset || null, language }),
    onSuccess: (d) => void navigate(`/app/drafts/${d.public_id}`),
  });
  const choices = (templates.data ?? []).filter((x) => !category || x.category === category);
  const chosen = templates.data?.find((x) => x.public_id === template);
  return (
    <Card title={t("drafts.title")} actions={<Button size="sm" variant="secondary" onClick={() => setAdding((a) => !a)}>{adding ? t("common.cancel") : t("drafts.new")}</Button>}>
      {adding ? (
        <form className="mb-4 grid gap-3 rounded-md border border-border p-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (title.trim()) create.mutate(); }}>
          <TextField label={t("drafts.draftTitle")} lang="mr" value={title} onChange={(e) => setTitle(e.target.value)} />
          <SelectField label={t("library.language")} value={chosen ? chosen.language : language} disabled={Boolean(chosen)}
            onChange={(e) => setLanguage(e.target.value as "mr" | "en")} options={[{ value: "mr", label: "मराठी" }, { value: "en", label: "English" }]} />
          <SelectField label={t("library.category")} value={category} onChange={(e) => { setCategory(e.target.value); setTemplate(""); }}
            options={[{ value: "", label: t("common.all") }, ...TEMPLATE_CATEGORIES.map((c) => ({ value: c, label: t(`library.categories.${c}`) }))]} />
          <SelectField label={t("drafts.template")} value={template} onChange={(e) => setTemplate(e.target.value)}
            options={[{ value: "", label: t("drafts.blank") }, ...choices.map((x) => ({ value: x.public_id, label: `${x.title}${x.approval_status === "unverified" ? ` — ${t("library.unverified")}` : ""}` }))]} />
          <SelectField label={t("editor.preset")} value={preset} onChange={(e) => setPreset(e.target.value)}
            options={[{ value: "", label: t("editor.noPreset") }, ...(presets.data ?? []).map((p) => ({ value: p.public_id, label: `${pick(i18n.resolvedLanguage, p.name_en, p.name_mr)}${p.approval_status === "unverified" ? ` — ${t("library.unverified")}` : ""}` }))]} />
          <p className="self-end text-xs text-fg-muted">{t("drafts.fillNote")}</p>
          {chosen?.approval_status === "unverified" ? <div className="sm:col-span-2"><Alert tone="warning">{t("library.unverifiedTemplateNote")}</Alert></div> : null}
          {create.error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, create.error)}</Alert></div> : null}
          <div><Button type="submit" disabled={!title.trim() || create.isPending}>{t("drafts.create")}</Button></div>
        </form>
      ) : null}
      {drafts.isPending ? <LoadingState label={t("common.loading")} /> : drafts.isError ? (
        <ErrorState message={errorMessage(t, drafts.error)} onRetry={() => void drafts.refetch()} retryLabel={t("common.retry")} />
      ) : drafts.data.length === 0 ? <EmptyState title={t("drafts.empty")} /> : (
        <ul className="divide-y divide-border text-sm">
          {drafts.data.map((d) => (
            <li key={d.public_id} className="py-2">
              <Link className="font-semibold text-primary underline" to={`/app/drafts/${d.public_id}`}>{d.title}</Link>
              <span className="text-fg-muted"> · {d.main_message} · {formatDate(d.updated_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function CaseDocuments({ caseId }: { caseId: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const records = useQuery({ queryKey: ["case", caseId, "records"], queryFn: () => api.get<RecordDetail[]>(`/cases/${caseId}/records/`) });
  const create = useMutation({
    mutationFn: () => api.post<RecordDetail>(`/cases/${caseId}/records/`, { title, content: { blocks: [] } }),
    onSuccess: (rec) => {
      void qc.invalidateQueries({ queryKey: ["case", caseId] });
      void navigate(rec.my_copy ? `/app/copies/${rec.my_copy}` : `/app/documents/${rec.public_id}`);
    },
  });
  return (
    <Card title={t("documents.title")}>
      <p className="mb-3 text-sm text-fg-muted">{t("documents.intro")}</p>
      {records.isPending ? <LoadingState label={t("common.loading")} /> : records.isError ? (
        <ErrorState message={errorMessage(t, records.error)} onRetry={() => void records.refetch()} retryLabel={t("common.retry")} />
      ) : records.data.length === 0 ? <EmptyState title={t("documents.empty")} /> : (
        <ul className="mb-3 divide-y divide-border text-sm">
          {records.data.map((r) => (
            <li key={r.public_id} className="py-2">
              <Link className="font-semibold text-primary underline" to={`/app/documents/${r.public_id}`}>{r.title}</Link>
              <span className="text-fg-muted"> · {r.main.message} · {formatDate(r.updated_at)}</span>
            </li>
          ))}
        </ul>
      )}
      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (title.trim()) create.mutate(); }}>
        <TextField label={t("documents.newTitle")} value={title} onChange={(e) => setTitle(e.target.value)} />
        <Button type="submit" size="sm" disabled={!title.trim() || create.isPending}>{t("documents.create")}</Button>
      </form>
      {create.error ? <Alert tone="danger">{errorMessage(t, create.error)}</Alert> : null}
    </Card>
  );
}

function Notes({ caseId }: { caseId: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [body, setBody] = useState("");
  const notes = useQuery({ queryKey: ["case", caseId, "notes"], queryFn: () => api.get<CaseNote[]>(`/cases/${caseId}/notes/`) });
  const add = useMutation({
    mutationFn: () => api.post(`/cases/${caseId}/notes/`, { body }),
    onSuccess: (res) => { announceIfPending(res); setBody(""); void qc.invalidateQueries({ queryKey: ["case", caseId] }); },
  });
  return (
    <Card title={t("notes.title")}>
      <form className="mb-4 space-y-2" onSubmit={(e) => { e.preventDefault(); if (body.trim()) add.mutate(); }}>
        <TextAreaField label={t("notes.add")} value={body} onChange={(e) => setBody(e.target.value)} />
        {add.error ? <Alert tone="danger">{errorMessage(t, add.error)}</Alert> : null}
        <Button type="submit" size="sm" disabled={!body.trim() || add.isPending}>{t("notes.save")}</Button>
      </form>
      {notes.isPending ? <LoadingState label={t("common.loading")} /> : notes.isError ? (
        <ErrorState message={errorMessage(t, notes.error)} onRetry={() => void notes.refetch()} retryLabel={t("common.retry")} />
      ) : notes.data.length === 0 ? <EmptyState title={t("notes.empty")} /> : (
        <ul className="divide-y divide-border">
          {notes.data.map((n) => (
            <li key={n.public_id} className="py-2">
              <p className="whitespace-pre-wrap">{n.body}</p>
              <p className="text-xs text-fg-muted">{n.author_name} · {formatDate(n.created_at)}</p>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function describe(t: ReturnType<typeof useTranslation>["t"], e: TimelineEvent): string {
  const d = e.data as Record<string, string | null | undefined>;
  switch (e.kind) {
    case "hearing_recorded":
      return t("timeline.hearing_recorded", { next: d.next_date ? formatDate(d.next_date) : "—" });
    case "status_changed":
      return t("timeline.status_changed", { status: t(`cases.status.${d.new ?? "active"}`), outcome: d.outcome ? t(`cases.outcome.${d.outcome}`) : "" });
    case "payment_recorded":
      return t("timeline.payment_recorded", { amount: formatINR(amount(d.amount)), receipt: d.receipt });
    case "client_message_sent":
    case "payment_reminder_sent":
      return t(`timeline.${e.kind}`, { client: d.client, channel: t(`message.channels.${d.channel ?? "copy"}`) });
    case "note_added":
      return `${t("timeline.note_added")}: ${d.excerpt ?? ""}`;
    case "stage_changed":
      return t("timeline.stage_changed", { stage: d.stage_en ?? "" });
    default:
      return t(`timeline.${e.kind}`, { ...d, defaultValue: e.kind });
  }
}

function Timeline({ caseId }: { caseId: string }) {
  const { t } = useTranslation();
  const events = useQuery({ queryKey: ["case", caseId, "timeline"], queryFn: () => api.get<Paginated<TimelineEvent>>(`/cases/${caseId}/timeline/`) });
  return (
    <Card title={t("timeline.title")}>
      {events.isPending ? <LoadingState label={t("common.loading")} /> : events.isError ? (
        <ErrorState message={errorMessage(t, events.error)} onRetry={() => void events.refetch()} retryLabel={t("common.retry")} />
      ) : events.data.results.length === 0 ? <EmptyState title={t("timeline.empty")} /> : (
        <ol className="space-y-2 border-l-2 border-border pl-4">
          {events.data.results.map((e) => (
            <li key={e.id} className="text-sm">
              <span className="font-semibold">{formatDate(e.occurred_on)}</span> · {describe(t, e)}
              <span className="text-fg-muted"> — {e.actor_name}</span>
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}

export function CaseDetailPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.resolvedLanguage;
  const { caseId = "" } = useParams();
  const me = useMe().data;
  const c = useQuery({ queryKey: ["case", caseId], queryFn: () => api.get<CaseDetail>(`/cases/${caseId}/`) });
  const types = useCaseTypes();
  const courts = useCourts();
  if (c.isPending) return <LoadingState label={t("common.loading")} />;
  if (c.isError) return <ErrorState message={errorMessage(t, c.error)} onRetry={() => void c.refetch()} retryLabel={t("common.retry")} />;
  const data = c.data;
  const type = types.data?.find((ct) => ct.id === data.case_type);
  const stage = type?.stages.find((s) => s.id === data.stage);
  const court = courts.data?.find((x) => x.code === data.court);
  const rows: [string, ReactNode][] = [
    [t("cases.caseNumber"), data.court_case_number || "—"],
    [t("cases.cnr"), data.cnr || "—"],
    [t("cases.court"), court ? localName(court, lang) : data.court_other || "—"],
    [t("cases.caseType"), type ? pick(lang, type.name_en, type.name_mr) : "—"],
    [t("cases.stage"), stage ? pick(lang, stage.name_en, stage.name_mr) : "—"],
    [t("cases.source"), t(`cases.sources.${data.source}`)],
    [t("cases.clients"), data.clients.length ? data.clients.map((x, i) => (
      <span key={x.client}>{i ? ", " : ""}<Link className="text-primary underline" to={`/app/clients/${x.client}`}>{x.name}</Link>{x.role ? ` (${x.role})` : ""}</span>
    )) : "—"],
    [t("cases.oppositeParty"), [data.opposite_party, data.opposite_advocate && `${t("cases.advShort")} ${data.opposite_advocate}`].filter(Boolean).join(" · ") || "—"],
    [t("cases.filingDate"), data.filing_date ? formatDate(data.filing_date) : "—"],
    [t("cases.assignedTo"), data.assigned_members.map((m) => m.full_name).join(", ") || "—"],
  ];
  if (data.date_of_offence) rows.push([t("cases.dateOfOffence"), formatDate(data.date_of_offence)]);
  if (data.status === "disposed") rows.push([t("cases.outcomeLabel"), `${data.outcome ? t(`cases.outcome.${data.outcome}`) : ""} · ${data.disposal_date ? formatDate(data.disposal_date) : ""}`]);

  return (
    <div className="space-y-6">
      <p><Link className="text-sm text-primary underline" to="/app/cases">← {t("cases.title")}</Link></p>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader title={data.title} description={`${data.internal_ref} · ${t("cases.enteredByAdvocate")}`} />
        {hasPermission(me, "cases.edit") ? <Link className="rounded-md border border-border px-4 py-2 text-sm font-semibold hover:bg-surface-muted" to={`/app/cases/${caseId}/edit`}>{t("common.edit")}</Link> : null}
      </div>
      <Card actions={<span className="flex gap-2"><Badge>{t(`cases.status.${data.status}`)}</Badge><Badge>{t(`cases.priority.${data.priority}`)}</Badge></span>}
        title={data.next_hearing_date ? t("cases.nextOn", { date: formatDate(data.next_hearing_date) }) : t("cases.noNextDate")}>
        <dl className="grid gap-3 text-sm sm:grid-cols-2">
          {rows.map(([k, v]) => <div key={k}><dt className="text-fg-muted">{k}</dt><dd>{v}</dd></div>)}
          {data.tags.length ? <div><dt className="text-fg-muted">{t("cases.tags")}</dt><dd className="flex flex-wrap gap-1">{data.tags.map((tg) => <Badge key={tg}>{tg}</Badge>)}</dd></div> : null}
          {data.remarks ? <div className="sm:col-span-2"><dt className="text-fg-muted">{t("cases.remarks")}</dt><dd className="whitespace-pre-wrap">{data.remarks}</dd></div> : null}
        </dl>
        {data.balance ? (
          <p className="mt-4 text-sm">
            {t("ledger.agreed")}: <strong>{formatINR(amount(data.balance.fee_agreed))}</strong> · {t("ledger.received")}: <strong>{formatINR(amount(data.balance.received))}</strong> · {t("ledger.outstanding")}: <strong>{formatINR(amount(data.balance.outstanding))}</strong>
          </p>
        ) : null}
      </Card>
      <HearingDiary caseData={data} stages={type?.stages ?? []} />
      <CaseTasks caseData={data} />
      <CaseFilesCard caseId={caseId} />
      <CaseDrafts caseId={caseId} />
      <CaseDocuments caseId={caseId} />
      <CaseResearchCard caseId={caseId} />
      <Notes caseId={caseId} />
      <Timeline caseId={caseId} />
    </div>
  );
}
