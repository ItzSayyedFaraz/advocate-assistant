import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { hasPermission, useMe } from "../../lib/auth";
import { cn } from "../../lib/cn";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import { TASK_COLUMNS, type Task, type TaskStatus, type WorkloadRow } from "../../lib/types";
import { TaskForm } from "./TaskForm";
import { MANUAL_MOVES, priorityTone, useActiveMembers } from "./tasks";

type View = "board" | "mine" | "workload";

export function TasksPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const [view, setView] = useState<View>("board");
  const [adding, setAdding] = useState(false);
  const [member, setMember] = useState("");
  const manages = hasPermission(me, "tasks.assign");
  const members = useActiveMembers(manages);
  if (!me) return null;

  const tabs: { id: View; label: string }[] = [
    { id: "board", label: t("tasks.board") },
    { id: "mine", label: t("tasks.mine") },
    { id: "workload", label: t("tasks.workload") },
  ];
  return (
    <div className="space-y-4">
      <PageHeader title={t("tasks.title")} description={t("tasks.intro")} />
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div role="tablist" aria-label={t("tasks.title")} className="flex gap-1 rounded-md border border-border p-1">
          {tabs.map((tab) => (
            <button key={tab.id} role="tab" type="button" aria-selected={view === tab.id}
              className={cn("rounded px-3 py-1 text-sm", view === tab.id ? "bg-primary text-primary-fg" : "hover:bg-surface-muted")}
              onClick={() => setView(tab.id)}>{tab.label}</button>
          ))}
        </div>
        <div className="flex items-end gap-2">
          {view === "board" && manages ? (
            <SelectField label={t("tasks.filterMember")} value={member} onChange={(e) => setMember(e.target.value)}
              options={[{ value: "", label: t("tasks.everyone") }, ...(members.data ?? []).map((m) => ({ value: m.public_id, label: m.full_name }))]} />
          ) : null}
          {view !== "workload" ? <Button onClick={() => setAdding((a) => !a)}>{adding ? t("common.cancel") : t("tasks.new")}</Button> : null}
        </div>
      </div>
      {adding ? <TaskForm onDone={() => setAdding(false)} /> : null}
      {view === "workload" ? <Workload /> : <Board mine={view === "mine"} member={member} />}
    </div>
  );
}

function Board({ mine, member }: { mine: boolean; member: string }) {
  const { t } = useTranslation();
  const params = new URLSearchParams({ open: "true" });
  if (mine) params.set("assignee", "me");
  else if (member) params.set("assignee", member);
  const tasks = useQuery({ queryKey: ["tasks", "board", params.toString()], queryFn: () => api.get<Task[]>(`/tasks/?${params.toString()}`) });
  if (tasks.isPending) return <LoadingState label={t("common.loading")} />;
  if (tasks.isError) return <ErrorState message={errorMessage(t, tasks.error)} onRetry={() => void tasks.refetch()} retryLabel={t("common.retry")} />;
  if (tasks.data.length === 0) return <EmptyState title={mine ? t("tasks.emptyMine") : t("tasks.empty")} />;
  return (
    <div className="grid gap-3 md:grid-cols-3 xl:grid-cols-6">
      {TASK_COLUMNS.map((col) => {
        const items = tasks.data.filter((x) => x.status === col);
        return (
          <section key={col} aria-label={t(`tasks.status.${col}`)} className="min-w-0 rounded-md border border-border bg-surface-muted p-2">
            <h2 className="mb-2 flex items-center justify-between text-sm font-semibold">
              <span>{t(`tasks.status.${col}`)}</span><span className="text-fg-muted">{items.length}</span>
            </h2>
            <ul className="space-y-2">
              {items.map((task) => <TaskCard key={task.public_id} task={task} />)}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function TaskCard({ task }: { task: Task }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const me = useMe().data;
  const mineOrManaged = task.assignee?.public_id === me?.membership?.public_id || hasPermission(me, "tasks.assign");
  const move = useMutation({
    mutationFn: (status: TaskStatus) => api.post<Task>(`/tasks/${task.public_id}/move/`, { status }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["tasks"] }),
  });
  const moves = MANUAL_MOVES.filter((s) => s !== task.status && !(s === "done" && task.requires_review && task.status !== "approved" && !hasPermission(me, "tasks.assign")));
  return (
    <li className="rounded-md border border-border bg-surface p-2 text-sm shadow-sm">
      <Link to={`/app/tasks/${task.public_id}`} className="font-semibold text-primary underline">{task.title}</Link>
      <div className="mt-1 flex flex-wrap gap-1">
        <Badge tone={priorityTone(task.priority)}>{t(`cases.priorities.${task.priority}`)}</Badge>
        {task.is_overdue ? <Badge tone="danger">{t("tasks.overdue")}</Badge> : null}
      </div>
      {task.case ? <p className="mt-1 truncate text-xs text-fg-muted">{task.case.title}</p> : null}
      <p className="text-xs text-fg-muted">
        {task.assignee?.full_name ?? t("tasks.unassigned")}{task.deadline ? ` · ${formatDate(task.deadline)}` : ""}
      </p>
      {mineOrManaged && task.status !== "submitted" && moves.length ? (
        <label className="mt-2 block text-xs">
          <span className="sr-only">{t("tasks.moveTo")}</span>
          <select className="w-full rounded border border-border bg-surface px-1 py-1" value="" disabled={move.isPending}
            onChange={(e) => { if (e.target.value) move.mutate(e.target.value as TaskStatus); }}>
            <option value="">{t("tasks.moveTo")}</option>
            {moves.map((s) => <option key={s} value={s}>{t(`tasks.status.${s}`)}</option>)}
          </select>
        </label>
      ) : null}
      {move.error ? <p className="mt-1 text-xs text-danger" role="alert">{errorMessage(t, move.error)}</p> : null}
    </li>
  );
}

function Workload() {
  const { t } = useTranslation();
  const rows = useQuery({ queryKey: ["tasks", "workload"], queryFn: () => api.get<WorkloadRow[]>("/tasks/workload/") });
  if (rows.isPending) return <LoadingState label={t("common.loading")} />;
  if (rows.isError) return <ErrorState message={errorMessage(t, rows.error)} onRetry={() => void rows.refetch()} retryLabel={t("common.retry")} />;
  if (rows.data.length === 0) return <EmptyState title={t("tasks.noMembers")} />;
  return (
    <Card>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-fg-muted">
            <tr><th className="py-2 pr-4">{t("tasks.member")}</th><th className="pr-4">{t("tasks.open")}</th><th className="pr-4">{t("tasks.overdue")}</th><th className="pr-4">{t("tasks.inReview")}</th><th>{t("tasks.completedThisMonth")}</th></tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.data.map((r) => (
              <tr key={r.member.public_id}>
                <td className="py-2 pr-4">{r.member.full_name}</td>
                <td className="pr-4">{r.open}</td>
                <td className={cn("pr-4", r.overdue > 0 && "font-semibold text-danger")}>{r.overdue}</td>
                <td className="pr-4">{r.in_review}</td>
                <td>{r.completed_this_month}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Alert>{t("tasks.workloadNote")}</Alert>
    </Card>
  );
}
