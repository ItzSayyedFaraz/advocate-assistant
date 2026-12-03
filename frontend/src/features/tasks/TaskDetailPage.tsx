import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { hasPermission, useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { RecordDetail, Task, TaskDetail, TaskStatus, WorkingCopy } from "../../lib/types";
import { TaskForm } from "./TaskForm";
import { MANUAL_MOVES, priorityTone, statusTone } from "./tasks";

export function TaskDetailPage() {
  const { taskId = "" } = useParams();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const me = useMe().data;
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState("");
  const [comment, setComment] = useState("");
  const [docTitle, setDocTitle] = useState("");
  const task = useQuery({ queryKey: ["task", taskId], queryFn: () => api.get<TaskDetail>(`/tasks/${taskId}/`) });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["task", taskId] });
    void qc.invalidateQueries({ queryKey: ["tasks"] });
  };
  const move = useMutation({ mutationFn: (status: TaskStatus) => api.post<Task>(`/tasks/${taskId}/move/`, { status }), onSuccess: refresh });
  const submit = useMutation({ mutationFn: () => api.post(`/tasks/${taskId}/submit/`, { note }), onSuccess: () => { setNote(""); refresh(); } });
  const addComment = useMutation({ mutationFn: () => api.post(`/tasks/${taskId}/comments/`, { body: comment }), onSuccess: () => { setComment(""); refresh(); } });
  const remove = useMutation({ mutationFn: () => api.delete(`/tasks/${taskId}/`), onSuccess: () => { refresh(); void navigate("/app/tasks"); } });
  const [existing, setExisting] = useState("");
  const caseDocs = useQuery({
    queryKey: ["case", task.data?.case?.public_id ?? "", "records"],
    queryFn: () => api.get<RecordDetail[]>(`/cases/${task.data?.case?.public_id ?? ""}/records/`),
    enabled: Boolean(task.data?.case && task.data.is_assignee),
  });
  const workOn = useMutation({
    mutationFn: (recordId: string) => api.post<WorkingCopy>(`/records/${recordId}/copies/`, { task: taskId }),
    onSuccess: (c) => { refresh(); void navigate(`/app/copies/${c.public_id}`); },
  });
  const startDoc = useMutation({
    mutationFn: (caseId: string) => api.post<RecordDetail>(`/cases/${caseId}/records/`, { title: docTitle, content: { blocks: [] }, task: taskId }),
    onSuccess: (rec) => { refresh(); void navigate(rec.my_copy ? `/app/copies/${rec.my_copy}` : `/app/documents/${rec.public_id}`); },
  });

  if (task.isPending) return <LoadingState label={t("common.loading")} />;
  if (task.isError) return <ErrorState message={errorMessage(t, task.error)} onRetry={() => void task.refetch()} retryLabel={t("common.retry")} />;
  const d = task.data;
  const manages = hasPermission(me, "tasks.assign");
  const moves = MANUAL_MOVES.filter((s) => s !== d.status && !(s === "done" && d.requires_review && d.status !== "approved" && !manages));
  const canMove = (d.is_assignee || d.can_edit) && d.status !== "submitted";
  const canSubmit = d.is_assignee && ["todo", "in_progress", "changes_requested"].includes(d.status);

  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to="/app/tasks">← {t("tasks.title")}</Link></p>
      <PageHeader title={d.title} description={d.case ? `${t("tasks.case")}: ${d.case.title}` : undefined} />
      <div className="flex flex-wrap gap-2">
        <Badge tone={statusTone(d.status)}>{t(`tasks.status.${d.status}`)}</Badge>
        <Badge tone={priorityTone(d.priority)}>{t(`cases.priorities.${d.priority}`)}</Badge>
        {d.is_overdue ? <Badge tone="danger">{t("tasks.overdue")}</Badge> : null}
        {d.requires_review ? <Badge>{t("tasks.needsReview")}</Badge> : null}
      </div>

      <Card title={t("tasks.details")} actions={d.can_edit ? <Button size="sm" variant="secondary" onClick={() => setEditing((e) => !e)}>{editing ? t("common.cancel") : t("common.edit")}</Button> : undefined}>
        {editing ? <TaskForm task={d} onDone={() => { setEditing(false); refresh(); }} /> : (
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div><dt className="text-fg-muted">{t("tasks.assignee")}</dt><dd>{d.assignee?.full_name ?? t("tasks.unassigned")}</dd></div>
            <div><dt className="text-fg-muted">{t("tasks.deadline")}</dt><dd>{d.deadline ? formatDate(d.deadline) : "—"}</dd></div>
            <div><dt className="text-fg-muted">{t("tasks.createdBy")}</dt><dd>{d.created_by_name}</dd></div>
            <div><dt className="text-fg-muted">{t("tasks.case")}</dt><dd>{d.case ? <Link className="text-primary underline" to={`/app/cases/${d.case.public_id}`}>{d.case.title}</Link> : "—"}</dd></div>
            {d.description ? <div className="sm:col-span-2"><dt className="text-fg-muted">{t("tasks.description")}</dt><dd className="whitespace-pre-wrap">{d.description}</dd></div> : null}
          </dl>
        )}
      </Card>

      <Card title={t("tasks.progress")}>
        <div className="space-y-3">
          {canMove && moves.length ? (
            <div className="flex flex-wrap gap-2">
              {moves.map((s) => <Button key={s} size="sm" variant="secondary" disabled={move.isPending} onClick={() => move.mutate(s)}>{t("tasks.moveToStatus", { status: t(`tasks.status.${s}`) })}</Button>)}
            </div>
          ) : null}
          {move.error ? <Alert tone="danger">{errorMessage(t, move.error)}</Alert> : null}
          {d.open_review ? <Alert>{t("tasks.inReviewNotice")} <Link className="text-primary underline" to={`/app/reviews/${d.open_review}`}>{t("approvals.viewRequest")}</Link></Alert> : null}
          {canSubmit ? (
            <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
              <TextAreaField label={t("tasks.submitNote")} value={note} onChange={(e) => setNote(e.target.value)} />
              {submit.error ? <Alert tone="danger">{errorMessage(t, submit.error)}</Alert> : null}
              <Button type="submit" size="sm" disabled={submit.isPending}>{t("tasks.submit")}</Button>
            </form>
          ) : null}
          {d.can_edit && d.status === "todo" ? (
            <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => { if (window.confirm(t("tasks.deleteConfirm"))) remove.mutate(); }}>{t("tasks.delete")}</Button>
          ) : null}
          {remove.error ? <Alert tone="danger">{errorMessage(t, remove.error)}</Alert> : null}
        </div>
      </Card>

      {d.case ? (
        <Card title={t("documents.forTask")}>
          {d.documents.length ? (
            <ul className="mb-3 divide-y divide-border text-sm">
              {d.documents.map((doc) => (
                <li key={doc.copy} className="py-2">
                  <Link className="font-semibold text-primary underline" to={`/app/copies/${doc.copy}`}>{doc.title}</Link>
                  <span className="text-fg-muted"> · {doc.owner_name} · {t(`documents.copyStatus.${doc.status}`)}</span>
                </li>
              ))}
            </ul>
          ) : <p className="mb-3 text-sm text-fg-muted">{t("documents.noneForTask")}</p>}
          {d.is_assignee && caseDocs.data?.length ? (
            <form className="mb-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (existing) workOn.mutate(existing); }}>
              <SelectField label={t("documents.existing")} value={existing} onChange={(e) => setExisting(e.target.value)}
                options={[{ value: "", label: t("common.choose") }, ...caseDocs.data.map((r) => ({ value: r.public_id, label: r.title }))]} />
              <Button type="submit" size="sm" disabled={!existing || workOn.isPending}>{t("documents.workOnForTask")}</Button>
            </form>
          ) : null}
          {workOn.error ? <Alert tone="danger">{errorMessage(t, workOn.error)}</Alert> : null}
          {d.is_assignee ? (
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (docTitle.trim() && d.case) startDoc.mutate(d.case.public_id); }}>
              <TextField label={t("documents.newTitle")} value={docTitle} onChange={(e) => setDocTitle(e.target.value)} />
              <Button type="submit" size="sm" disabled={!docTitle.trim() || startDoc.isPending}>{t("documents.start")}</Button>
            </form>
          ) : null}
          {startDoc.error ? <Alert tone="danger">{errorMessage(t, startDoc.error)}</Alert> : null}
        </Card>
      ) : null}

      <Card title={t("tasks.comments")}>
        {d.comments.length ? (
          <ul className="mb-3 divide-y divide-border text-sm">
            {d.comments.map((c) => (
              <li key={c.public_id} className="py-2"><p className="whitespace-pre-wrap">{c.body}</p><p className="text-xs text-fg-muted">{c.author_name} · {formatDate(c.created_at)}</p></li>
            ))}
          </ul>
        ) : <p className="mb-3 text-sm text-fg-muted">{t("tasks.noComments")}</p>}
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (comment.trim()) addComment.mutate(); }}>
          <TextAreaField label={t("tasks.addComment")} value={comment} onChange={(e) => setComment(e.target.value)} />
          {addComment.error ? <Alert tone="danger">{errorMessage(t, addComment.error)}</Alert> : null}
          <Button type="submit" size="sm" disabled={!comment.trim() || addComment.isPending}>{t("tasks.postComment")}</Button>
        </form>
      </Card>

      <Card title={t("tasks.history")}>
        <ol className="space-y-1 text-sm">
          {d.history.map((h, i) => (
            <li key={i}>
              {formatDate(h.created_at)} · {h.changed_by_name}: {h.from_status ? `${t(`tasks.status.${h.from_status}`)} → ` : ""}{t(`tasks.status.${h.to_status}`)}
              {h.note ? <span className="text-fg-muted"> — {h.note}</span> : null}
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}
