import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { TextAreaField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { ReviewDetail } from "../../lib/types";
import { DiffView } from "../documents/DocParts";
import { reviewKindLabel, reviewTone } from "./labels";

type Decision = "approve" | "request_changes" | "reject";

export function ReviewDetailPage() {
  const { reviewId = "" } = useParams();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [commentFor, setCommentFor] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const review = useQuery({ queryKey: ["review", reviewId], queryFn: () => api.get<ReviewDetail>(`/reviews/${reviewId}/`) });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["review", reviewId] });
    void qc.invalidateQueries({ queryKey: ["reviews"] });
    void qc.invalidateQueries({ queryKey: ["tasks"] });
    void qc.invalidateQueries({ queryKey: ["dashboard"] });
  };
  const decide = useMutation({
    mutationFn: (decision: Decision) => api.post(`/reviews/${reviewId}/decide/`, { decision, reason }),
    onSuccess: () => { setReason(""); refresh(); },
  });
  const withdraw = useMutation({ mutationFn: () => api.post(`/reviews/${reviewId}/withdraw/`, {}), onSuccess: refresh });
  const addComment = useMutation({
    mutationFn: () => api.post(`/reviews/${reviewId}/comments/`, { body: comment, block_id: commentFor ?? "" }),
    onSuccess: () => { setComment(""); setCommentFor(null); refresh(); },
  });

  if (review.isPending) return <LoadingState label={t("common.loading")} />;
  if (review.isError) return <ErrorState message={errorMessage(t, review.error)} onRetry={() => void review.refetch()} retryLabel={t("common.retry")} />;
  const r = review.data;
  const byBlock: Record<string, { body: string; author_name: string }[]> = {};
  for (const c of r.comments) if (c.block_id) (byBlock[c.block_id] ??= []).push(c);
  const general = r.comments.filter((c) => !c.block_id);
  const summary = r.summary as { text?: string; client?: string; case?: string; channel?: string; fields?: Record<string, unknown>; reason?: string; hearing_date?: string };
  const link = typeof r.result.link === "string" ? r.result.link : null;

  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to="/app/reviews">← {t("reviews.title")}</Link></p>
      <PageHeader title={r.title} description={`${reviewKindLabel(t, r)} · ${r.author_name} · ${formatDate(r.created_at)}`} />
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={reviewTone(r.status)}>{t(`reviews.status.${r.status}`)}</Badge>
        {r.case ? <Link className="text-sm text-primary underline" to={`/app/cases/${r.case.public_id}`}>{r.case.title}</Link> : null}
        {r.task ? <Link className="text-sm text-primary underline" to={`/app/tasks/${r.task.public_id}`}>{r.task.title}</Link> : null}
      </div>
      {r.note ? <Card title={t("reviews.note")}><p className="whitespace-pre-wrap">{r.note}</p></Card> : null}

      {r.kind === "merge" ? (
        <Card title={t("reviews.changes")} actions={r.copy ? <Link className="text-sm text-primary underline" to={`/app/copies/${r.copy}`}>{t("reviews.openCopy")}</Link> : undefined}>
          {r.is_behind && r.status === "open" ? <div className="mb-3"><Alert tone="warning">{t("reviews.conflictWarning")}</Alert></div> : null}
          <DiffView rows={r.rows ?? []} comments={byBlock} {...(r.status === "open" ? { onComment: (id: string) => setCommentFor(id) } : {})} />
        </Card>
      ) : null}

      {r.kind === "action" ? (
        <Card title={t("reviews.requestedAction")}>
          <dl className="grid gap-2 text-sm sm:grid-cols-2">
            {summary.case ? <div><dt className="text-fg-muted">{t("reviews.case")}</dt><dd>{summary.case}</dd></div> : null}
            {summary.client ? <div><dt className="text-fg-muted">{t("reviews.client")}</dt><dd>{summary.client}</dd></div> : null}
            {summary.hearing_date ? <div><dt className="text-fg-muted">{t("hearings.date")}</dt><dd>{formatDate(summary.hearing_date)}</dd></div> : null}
            {summary.reason ? <div><dt className="text-fg-muted">{t("reviews.reason")}</dt><dd>{summary.reason}</dd></div> : null}
            {Object.entries(summary.fields ?? {}).filter(([, v]) => v !== "" && v !== null).map(([k, v]) => (
              <div key={k}><dt className="text-fg-muted">{t(`reviews.fields.${k}`, { defaultValue: k })}</dt><dd className="whitespace-pre-wrap">{/date/.test(k) && typeof v === "string" ? formatDate(v) : String(v)}</dd></div>
            ))}
          </dl>
          {summary.text ? <p lang="mr" className="mt-3 rounded border border-border bg-surface-muted p-3 text-sm whitespace-pre-wrap">{summary.text}</p> : null}
          {link && r.is_author ? (
            <p className="mt-3"><a className="font-semibold text-primary underline" href={link} target="_blank" rel="noopener noreferrer">{t("reviews.openApprovedMessage")}</a></p>
          ) : null}
        </Card>
      ) : null}

      {r.can_decide ? (
        <Card title={t("reviews.decide")}>
          <div className="space-y-2">
            <TextAreaField label={t("reviews.reasonLabel")} value={reason} onChange={(e) => setReason(e.target.value)} />
            <p className="text-xs text-fg-muted">{t("reviews.reasonHint")}</p>
            {decide.error ? <Alert tone="danger">{errorMessage(t, decide.error)}</Alert> : null}
            <div className="flex flex-wrap gap-2">
              <Button disabled={decide.isPending} onClick={() => decide.mutate("approve")}>{r.kind === "merge" ? t("reviews.approveMerge") : t("reviews.approve")}</Button>
              {r.kind !== "action" ? <Button variant="secondary" disabled={decide.isPending} onClick={() => decide.mutate("request_changes")}>{t("reviews.requestChanges")}</Button> : null}
              {r.kind !== "task" ? <Button variant="danger" disabled={decide.isPending} onClick={() => decide.mutate("reject")}>{t("reviews.reject")}</Button> : null}
            </div>
          </div>
        </Card>
      ) : null}
      {r.is_author && r.status === "open" ? <Alert>{t("reviews.ownWorkNote")}</Alert> : null}
      {r.is_author && (r.status === "open" || r.status === "changes_requested") ? (
        <div>
          <Button variant="ghost" disabled={withdraw.isPending} onClick={() => withdraw.mutate()}>{t("reviews.withdraw")}</Button>
          {withdraw.error ? <Alert tone="danger">{errorMessage(t, withdraw.error)}</Alert> : null}
        </div>
      ) : null}

      <Card title={t("reviews.discussion")}>
        {general.length ? (
          <ul className="mb-3 divide-y divide-border text-sm">
            {general.map((c) => <li key={c.public_id} className="py-2"><p className="whitespace-pre-wrap">{c.body}</p><p className="text-xs text-fg-muted">{c.author_name} · {formatDate(c.created_at)}</p></li>)}
          </ul>
        ) : null}
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (comment.trim()) addComment.mutate(); }}>
          {commentFor ? <p className="text-sm">{t("reviews.commentOnParagraph")} <Button size="sm" variant="ghost" onClick={() => setCommentFor(null)}>{t("reviews.generalComment")}</Button></p> : null}
          <TextAreaField label={t("reviews.addComment")} value={comment} onChange={(e) => setComment(e.target.value)} />
          {addComment.error ? <Alert tone="danger">{errorMessage(t, addComment.error)}</Alert> : null}
          <Button type="submit" size="sm" disabled={!comment.trim() || addComment.isPending}>{t("reviews.postComment")}</Button>
        </form>
      </Card>

      {r.decisions.length ? (
        <Card title={t("reviews.history")}>
          <ol className="space-y-1 text-sm">
            {r.decisions.map((d, i) => (
              <li key={i}>{formatDate(d.created_at)} · {d.decided_by_name}: {t(`reviews.decisions.${d.decision}`)}{d.reason ? ` — ${d.reason}` : ""}</li>
            ))}
          </ol>
        </Card>
      ) : null}
    </div>
  );
}
