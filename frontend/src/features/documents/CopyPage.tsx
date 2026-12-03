import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api, apiFetch } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { Block, Conflict, DiffRow, WorkingCopy } from "../../lib/types";
import { BlockEditor, DiffView } from "./DocParts";

type UpdateResult = { updated: boolean; copy: WorkingCopy } | { code: "conflict"; conflicts: Conflict[] };

export function CopyPage() {
  const { copyId = "" } = useParams();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [draft, setDraft] = useState<Block[] | null>(null);
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  const [conflicts, setConflicts] = useState<Conflict[] | null>(null);
  const [choices, setChoices] = useState<Record<string, "mine" | "theirs">>({});
  const copy = useQuery({ queryKey: ["copy", copyId], queryFn: () => api.get<WorkingCopy>(`/copies/${copyId}/`) });
  const changes = useQuery({ queryKey: ["copy", copyId, "diff"], queryFn: () => api.get<{ rows: DiffRow[] }>(`/copies/${copyId}/diff/`) });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["copy", copyId] });
    void qc.invalidateQueries({ queryKey: ["task"] });
  };
  const save = useMutation({
    mutationFn: () => api.post(`/copies/${copyId}/commits/`, { message, content: { blocks: draft ?? [] } }),
    onSuccess: () => { setDraft(null); setMessage(""); refresh(); },
  });
  const update = useMutation({
    mutationFn: (body: object) => apiFetch<UpdateResult>(`/copies/${copyId}/update/`, { method: "POST", json: body, acceptStatuses: [409] }),
    onSuccess: (res) => {
      if ("conflicts" in res) { setConflicts(res.conflicts); return; }
      setConflicts(null); setChoices({}); refresh();
    },
  });
  const submit = useMutation({
    mutationFn: () => api.post(`/copies/${copyId}/submit/`, { note }),
    onSuccess: () => { setNote(""); refresh(); },
  });

  if (copy.isPending) return <LoadingState label={t("common.loading")} />;
  if (copy.isError) return <ErrorState message={errorMessage(t, copy.error)} onRetry={() => void copy.refetch()} retryLabel={t("common.retry")} />;
  const c = copy.data;
  const editable = Boolean(c.is_mine) && c.status === "open";
  const hasChanges = Boolean(changes.data?.rows.some((r) => r.status !== "same"));

  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to={`/app/documents/${c.record}`}>← {c.record_title}</Link></p>
      <PageHeader title={t("documents.copyTitle", { title: c.record_title })} description={t("documents.copyDescription", { name: c.owner_name })} />
      <div className="flex flex-wrap gap-2">
        <Badge tone={c.status === "merged" ? "success" : c.status === "submitted" ? "warning" : "info"}>{t(`documents.copyStatus.${c.status}`)}</Badge>
        {c.open_review ? <Link className="text-sm text-primary underline" to={`/app/reviews/${c.open_review}`}>{t("approvals.viewRequest")}</Link> : null}
      </div>

      {c.is_behind && c.status !== "merged" ? (
        <Card title={t("documents.behindTitle")}>
          <Alert tone="warning">{t("documents.behindText")}</Alert>
          {editable ? (
            <div className="mt-3 space-y-3">
              {conflicts ? (
                <div className="space-y-3">
                  <p className="text-sm font-semibold">{t("documents.conflictsIntro")}</p>
                  {conflicts.map((cf) => (
                    <fieldset key={cf.block_id} className="rounded-md border border-danger/40 p-3">
                      <legend className="px-1 text-sm font-semibold">{t("documents.conflictFor", { id: cf.block_id })}</legend>
                      {(["mine", "theirs"] as const).map((side) => (
                        <label key={side} className="mt-2 flex items-start gap-2 text-sm">
                          <input type="radio" name={`cf-${cf.block_id}`} className="mt-1" checked={choices[cf.block_id] === side}
                            onChange={() => setChoices((ch) => ({ ...ch, [cf.block_id]: side }))} />
                          <span><strong>{t(`documents.${side}`)}:</strong> <span lang="mr" className="whitespace-pre-wrap">{cf[side] ?? t("documents.deleted")}</span></span>
                        </label>
                      ))}
                    </fieldset>
                  ))}
                  <Button disabled={update.isPending || conflicts.some((cf) => !choices[cf.block_id])} onClick={() => update.mutate({ choices })}>{t("documents.applyChoices")}</Button>
                </div>
              ) : <Button disabled={update.isPending} onClick={() => update.mutate({})}>{t("documents.updateCopy")}</Button>}
              {update.error ? <Alert tone="danger">{errorMessage(t, update.error)}</Alert> : null}
            </div>
          ) : null}
        </Card>
      ) : null}

      <Card title={t("documents.myVersion")}>
        {draft ? (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (message.trim()) save.mutate(); }}>
            <BlockEditor blocks={draft} onChange={setDraft} />
            <TextField label={t("documents.commitMessage")} hint={t("documents.commitHint")} value={message} onChange={(e) => setMessage(e.target.value)} />
            {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
            <div className="flex gap-2">
              <Button type="submit" disabled={!message.trim() || save.isPending}>{t("documents.saveVersion")}</Button>
              <Button variant="ghost" onClick={() => setDraft(null)}>{t("common.cancel")}</Button>
            </div>
          </form>
        ) : (
          <div className="space-y-3">
            {c.head.content.blocks.length ? c.head.content.blocks.map((b) => <p key={b.id} lang="mr" className="whitespace-pre-wrap">{b.text}</p>)
              : <p className="text-sm text-fg-muted">{t("documents.emptyDoc")}</p>}
            {editable ? <Button size="sm" onClick={() => setDraft(c.head.content.blocks.length ? c.head.content.blocks : [])}>{t("documents.edit")}</Button> : null}
          </div>
        )}
      </Card>

      <Card title={t("documents.myChanges")}>
        {changes.isPending ? <LoadingState label={t("common.loading")} /> : changes.isError
          ? <Alert tone="danger">{errorMessage(t, changes.error)}</Alert>
          : <DiffView rows={changes.data.rows.filter((r) => r.status !== "same")} />}
      </Card>

      {editable ? (
        <Card title={t("documents.submitTitle")}>
          <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
            <TextAreaField label={t("documents.submitNote")} value={note} onChange={(e) => setNote(e.target.value)} />
            {submit.error ? <Alert tone="danger">{errorMessage(t, submit.error)}</Alert> : null}
            <Button type="submit" disabled={!hasChanges || submit.isPending}>{t("documents.submit")}</Button>
          </form>
        </Card>
      ) : null}

      <Card title={t("documents.savedVersions")}>
        <ol className="divide-y divide-border text-sm">
          {(c.commits ?? []).map((h) => <li key={h.public_id} className="py-2"><strong>{h.message}</strong> · {h.author_name} · {formatDate(h.created_at)}</li>)}
        </ol>
      </Card>
    </div>
  );
}
