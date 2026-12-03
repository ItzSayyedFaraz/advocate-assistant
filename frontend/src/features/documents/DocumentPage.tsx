import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { Block, Commit, DiffRow, RecordDetail, WorkingCopy } from "../../lib/types";
import { BlockEditor, DiffView, ReadView } from "./DocParts";

export function DocumentPage() {
  const { recordId = "" } = useParams();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [editing, setEditing] = useState<Block[] | null>(null);
  const [message, setMessage] = useState("");
  const [viewing, setViewing] = useState<string | null>(null);
  const rec = useQuery({ queryKey: ["record", recordId], queryFn: () => api.get<RecordDetail>(`/records/${recordId}/`) });
  const commit = useQuery({
    queryKey: ["commit", viewing],
    queryFn: () => api.get<Commit & { diff?: DiffRow[] }>(`/commits/${viewing ?? ""}/`),
    enabled: Boolean(viewing),
  });
  const save = useMutation({
    mutationFn: () => api.post(`/records/${recordId}/commits/`, { message, content: { blocks: editing ?? [] }, expected_head: rec.data?.main.public_id }),
    onSuccess: () => { setEditing(null); setMessage(""); void qc.invalidateQueries({ queryKey: ["record", recordId] }); },
  });
  const startCopy = useMutation({
    mutationFn: () => api.post<WorkingCopy>(`/records/${recordId}/copies/`, {}),
    onSuccess: (c) => void navigate(`/app/copies/${c.public_id}`),
  });

  if (rec.isPending) return <LoadingState label={t("common.loading")} />;
  if (rec.isError) return <ErrorState message={errorMessage(t, rec.error)} onRetry={() => void rec.refetch()} retryLabel={t("common.retry")} />;
  const r = rec.data;

  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to={`/app/cases/${r.case.public_id}`}>← {r.case.title}</Link></p>
      <PageHeader title={r.title} description={t("documents.officialDescription")} />
      <Card title={t("documents.official")} actions={<Badge tone="success">🔒 {t("documents.locked")}</Badge>}>
        {editing ? (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (message.trim()) save.mutate(); }}>
            <BlockEditor blocks={editing} onChange={setEditing} />
            <TextField label={t("documents.commitMessage")} hint={t("documents.commitHint")} value={message} onChange={(e) => setMessage(e.target.value)} />
            {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
            <div className="flex gap-2">
              <Button type="submit" disabled={!message.trim() || save.isPending}>{t("documents.saveOfficial")}</Button>
              <Button variant="ghost" onClick={() => setEditing(null)}>{t("common.cancel")}</Button>
            </div>
          </form>
        ) : (
          <div className="space-y-3">
            <ReadView blocks={r.main.content.blocks} />
            <p className="text-xs text-fg-muted">{t("documents.lastVersion", { message: r.main.message, author: r.main.author_name, date: formatDate(r.main.created_at) })}{r.main.approved_by_name ? ` · ${t("documents.approvedBy", { name: r.main.approved_by_name })}` : ""}</p>
            <div className="flex flex-wrap gap-2">
              {r.can_change_main ? <Button size="sm" onClick={() => setEditing(r.main.content.blocks)}>{t("documents.editOfficial")}</Button> : null}
              {r.my_copy ? <Link className="rounded-md border border-border px-3 py-1 text-sm font-semibold" to={`/app/copies/${r.my_copy}`}>{t("documents.openMyCopy")}</Link>
                : <Button size="sm" variant="secondary" disabled={startCopy.isPending} onClick={() => startCopy.mutate()}>{t("documents.workOnCopy")}</Button>}
            </div>
            {!r.can_change_main ? <Alert>{t("documents.needsApprovalNote")}</Alert> : null}
            {startCopy.error ? <Alert tone="danger">{errorMessage(t, startCopy.error)}</Alert> : null}
          </div>
        )}
      </Card>

      {r.copies?.length ? (
        <Card title={t("documents.openCopies")}>
          <ul className="text-sm">{r.copies.map((c) => <li key={c.public_id}><Link className="text-primary underline" to={`/app/copies/${c.public_id}`}>{c.owner_name}</Link> · {t(`documents.copyStatus.${c.status}`)}</li>)}</ul>
        </Card>
      ) : null}

      <Card title={t("documents.history")}>
        {r.history?.length ? (
          <ol className="divide-y divide-border text-sm">
            {r.history.map((h) => (
              <li key={h.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span><strong>{h.message}</strong> · {h.author_name}{h.approved_by_name ? ` · ${t("documents.approvedBy", { name: h.approved_by_name })}` : ""} · {formatDate(h.created_at)}</span>
                <Button size="sm" variant="ghost" onClick={() => setViewing(viewing === h.public_id ? null : h.public_id)}>{viewing === h.public_id ? t("common.close") : t("documents.viewChanges")}</Button>
              </li>
            ))}
          </ol>
        ) : <EmptyState title={t("documents.noHistory")} />}
        {viewing ? (
          <div className="mt-3">
            {commit.isPending ? <LoadingState label={t("common.loading")} /> : commit.isError ? <Alert tone="danger">{errorMessage(t, commit.error)}</Alert>
              : commit.data.diff ? <DiffView rows={commit.data.diff} /> : <ReadView blocks={commit.data.content.blocks} />}
          </div>
        ) : null}
      </Card>
    </div>
  );
}
