import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { CheckboxGroup, SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ApiError, api } from "../../lib/api";
import { hasPermission, useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import type { CaseBrief, Priority, Task } from "../../lib/types";
import { PRIORITIES, useActiveMembers, useCaseSearch } from "./tasks";

/** Create or edit a task. Members without `tasks.assign` can only create tasks for themselves. */
export function TaskForm({ task, fixedCase, onDone }: { task?: Task; fixedCase?: CaseBrief; onDone: (t: Task) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const me = useMe().data;
  const canAssign = hasPermission(me, "tasks.assign");
  const members = useActiveMembers(canAssign);
  const [title, setTitle] = useState(task?.title ?? "");
  const [description, setDescription] = useState(task?.description ?? "");
  const [deadline, setDeadline] = useState(task?.deadline ?? "");
  const [priority, setPriority] = useState<Priority>(task?.priority ?? "normal");
  const [assignee, setAssignee] = useState(task?.assignee?.public_id ?? me?.membership?.public_id ?? "");
  const [caseId, setCaseId] = useState(fixedCase?.public_id ?? task?.case?.public_id ?? "");
  const [caseQuery, setCaseQuery] = useState("");
  const [needsReview, setNeedsReview] = useState(task?.requires_review ?? canAssign);
  const [titleError, setTitleError] = useState<string | undefined>();
  const cases = useCaseSearch(caseQuery);

  const save = useMutation({
    mutationFn: () => {
      const body = {
        title, description, priority, deadline: deadline || null, case: caseId || null,
        requires_review: needsReview, ...(canAssign ? { assignee: assignee || null } : {}),
      };
      return task ? api.patch<Task>(`/tasks/${task.public_id}/`, body) : api.post<Task>("/tasks/", body);
    },
    onSuccess: (saved) => {
      void qc.invalidateQueries({ queryKey: ["tasks"] });
      void qc.invalidateQueries({ queryKey: ["task", saved.public_id] });
      onDone(saved);
    },
  });

  const serverTitleError = save.error instanceof ApiError ? save.error.fieldErrors.title?.[0] : undefined;
  const caseOptions = [
    { value: "", label: t("tasks.noCase") },
    ...(task?.case && !cases.data?.results.some((c) => c.public_id === task.case?.public_id) ? [{ value: task.case.public_id, label: task.case.title }] : []),
    ...(cases.data?.results ?? []).map((c) => ({ value: c.public_id, label: `${c.title} (${c.internal_ref})` })),
  ];

  return (
    <form noValidate className="grid gap-3 rounded-md border border-border p-4 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (!title.trim()) { setTitleError(t("validation.required")); return; }
        setTitleError(undefined);
        save.mutate();
      }}>
      <div className="sm:col-span-2">
        <TextField label={t("tasks.titleLabel")} value={title} onChange={(e) => setTitle(e.target.value)} error={titleError ?? serverTitleError} />
      </div>
      <div className="sm:col-span-2">
        <TextAreaField label={t("tasks.description")} value={description} onChange={(e) => setDescription(e.target.value)} />
      </div>
      <TextField label={t("tasks.deadline")} type="date" value={deadline} onChange={(e) => setDeadline(e.target.value)} />
      <SelectField label={t("tasks.priority")} value={priority} onChange={(e) => setPriority(e.target.value as Priority)}
        options={PRIORITIES.map((p) => ({ value: p, label: t(`cases.priorities.${p}`) }))} />
      {canAssign ? (
        <SelectField label={t("tasks.assignee")} value={assignee} onChange={(e) => setAssignee(e.target.value)}
          options={[{ value: "", label: t("tasks.unassigned") }, ...(members.data ?? []).map((m) => ({ value: m.public_id, label: m.full_name }))]} />
      ) : <p className="self-end text-sm text-fg-muted">{t("tasks.forYourself")}</p>}
      {fixedCase ? <p className="self-end text-sm">{t("tasks.case")}: <strong>{fixedCase.title}</strong></p> : (
        <div className="grid gap-2">
          <TextField label={t("tasks.findCase")} value={caseQuery} onChange={(e) => setCaseQuery(e.target.value)} />
          <SelectField label={t("tasks.case")} value={caseId} onChange={(e) => setCaseId(e.target.value)} options={caseOptions} />
        </div>
      )}
      <div className="sm:col-span-2">
        <CheckboxGroup legend={t("tasks.reviewLegend")} columns={1}
          options={[{ value: "yes", label: t("tasks.requiresReview") }]}
          value={needsReview ? ["yes"] : []} onChange={(v) => setNeedsReview(v.includes("yes"))} />
      </div>
      {save.error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, save.error)}</Alert></div> : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={save.isPending}>{task ? t("common.save") : t("tasks.create")}</Button>
      </div>
    </form>
  );
}
