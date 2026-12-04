import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import { useForumMe, type ForumPerson, type Headline, type TargetType } from "./forum";
import { AuthorName } from "./ForumPage";

interface Target {
  target_type: TargetType; target: string; discussion: { public_id: string; title: string }; author: ForumPerson;
  text: string; status: string;
}
interface QueueItem extends Target {
  reports: { category: string; details: string; reporter: string; created_at: string }[]; author_warnings: number;
}
interface AppealItem extends Target {
  public_id: string; text: string; appellant: string; created_at: string; removal_reason: string; removed_by: string; can_decide: boolean;
}
interface Feed { public_id: string; name: string; url: string; enabled: boolean; last_fetched_at: string | null; last_error: string; headlines: number }

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

function TargetView({ item }: { item: Target }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-1">
      <p className="text-sm">
        <Badge>{t(`forum.moderation.targets.${item.target_type}`)}</Badge>{" "}
        <Link className="underline" to={`/app/forum/discussions/${item.discussion.public_id}`}>{item.discussion.title}</Link>
      </p>
      <p className="text-xs text-fg-muted">{t("forum.moderation.by")} <AuthorName person={item.author} /> · {item.status}</p>
      <blockquote className="whitespace-pre-wrap rounded-md bg-surface-muted p-2 text-sm">{item.text}</blockquote>
    </div>
  );
}

/** Every moderator action needs a written reason; the author is told the reason. */
function ActionForm({ item, onDone }: { item: QueueItem; onDone: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const act = useMutation({
    mutationFn: (action: string) => api.post("/forum/moderation/actions/", {
      action, target_type: item.target_type, target: item.target, reason,
    }),
    // the item leaves the queue, so the confirmation is shown by the page
    onSuccess: () => { onDone(); void qc.invalidateQueries({ queryKey: ["forum", "moderation"] }); },
  });
  return (
    <div className="space-y-2">
      <TextAreaField label={t("forum.moderation.reason")} rows={2} value={reason} onChange={(e) => setReason(e.target.value)}
        error={fieldError(act.error, "reason")} />
      <div className="flex flex-wrap gap-2">
        {(["remove", "dismiss", "warn"] as const).map((a) => (
          <Button key={a} size="sm" variant={a === "remove" ? "danger" : "secondary"} disabled={act.isPending || reason.trim().length < 5}
            onClick={() => act.mutate(a)}>
            {t(`forum.moderation.actions.${a}`)}
          </Button>
        ))}
      </div>
      {act.isError && !fieldError(act.error, "reason") ? <ErrorState message={errorMessage(t, act.error)} /> : null}
    </div>
  );
}

function AppealDecision({ a, onDone }: { a: AppealItem; onDone: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const decide = useMutation({
    mutationFn: (decision: string) => api.post(`/forum/moderation/appeals/${a.public_id}/decide/`, { decision, reason }),
    onSuccess: () => { onDone(); void qc.invalidateQueries({ queryKey: ["forum", "moderation"] }); },
  });
  if (!a.can_decide) return <Alert>{t("forum.moderation.otherModerator")}</Alert>;
  return (
    <div className="space-y-2">
      <TextAreaField label={t("forum.moderation.decisionReason")} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="flex gap-2">
        <Button size="sm" disabled={decide.isPending || reason.trim().length < 5} onClick={() => decide.mutate("reversed")}>
          {t("forum.moderation.reverse")}
        </Button>
        <Button size="sm" variant="secondary" disabled={decide.isPending || reason.trim().length < 5} onClick={() => decide.mutate("upheld")}>
          {t("forum.moderation.uphold")}
        </Button>
      </div>
      {decide.isError ? <ErrorState message={errorMessage(t, decide.error)} /> : null}
    </div>
  );
}

function HeadlinesAdmin() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["forum", "moderation", "headlines"], queryFn: () => api.get<Headline[]>("/forum/headlines/?all=1") });
  const add = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post("/forum/headlines/", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["forum"] }),
  });
  const hide = useMutation({
    mutationFn: (h: Headline) => api.patch(`/forum/headlines/${h.public_id}/`, { hidden: !h.hidden }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["forum"] }),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    add.mutate(Object.fromEntries(["title", "summary", "source_url", "source_name"].map((k) => [k, String(data.get(k) ?? "")])),
      { onSuccess: () => form.reset() });
  }
  return (
    <Card title={t("forum.moderation.headlines")}>
      <p className="mb-3 text-sm text-fg-muted">{t("forum.moderation.headlinesRule")}</p>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
        <TextField label={t("forum.moderation.headlineTitle")} name="title" error={fieldError(add.error, "title")} />
        <TextField label={t("forum.moderation.sourceName")} name="source_name" error={fieldError(add.error, "source_name")} />
        <TextField label={t("forum.moderation.sourceUrl")} name="source_url" type="url" error={fieldError(add.error, "source_url")} className="sm:col-span-2" />
        <TextAreaField label={t("forum.moderation.ownSummary")} name="summary" rows={2} maxLength={600} className="sm:col-span-2"
          error={fieldError(add.error, "summary")} />
        <div><Button type="submit" size="sm" disabled={add.isPending}>{t("forum.moderation.addHeadline")}</Button></div>
      </form>
      {list.isPending ? <LoadingState label={t("common.loading")} /> : null}
      <ul className="mt-4 space-y-2 text-sm">
        {list.data?.map((h) => (
          <li key={h.public_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-border pb-2">
            <span>
              <a href={h.source_url} target="_blank" rel="noopener noreferrer nofollow" className="underline">{h.title}</a>
              <span className="text-fg-muted"> · {h.source_name}{h.from_feed ? ` · ${t("forum.moderation.fromFeed")}` : ""}</span>
              {h.hidden ? <> <Badge tone="warning">{t("forum.moderation.hidden")}</Badge></> : null}
            </span>
            <Button size="sm" variant="ghost" onClick={() => hide.mutate(h)}>{h.hidden ? t("forum.moderation.show") : t("forum.moderation.hide")}</Button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function FeedsAdmin() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const feeds = useQuery({ queryKey: ["forum", "moderation", "feeds"], queryFn: () => api.get<Feed[]>("/forum/feeds/") });
  const invalidate = () => void qc.invalidateQueries({ queryKey: ["forum"] });
  const add = useMutation({ mutationFn: (body: Record<string, unknown>) => api.post("/forum/feeds/", body), onSuccess: invalidate });
  const refresh = useMutation({ mutationFn: (id: string) => api.post(`/forum/feeds/${id}/refresh/`), onSuccess: invalidate });
  const toggle = useMutation({ mutationFn: (f: Feed) => api.patch(`/forum/feeds/${f.public_id}/`, { enabled: !f.enabled }), onSuccess: invalidate });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const data = new FormData(form);
    add.mutate({ name: String(data.get("name") ?? ""), url: String(data.get("url") ?? "") }, { onSuccess: () => form.reset() });
  }
  return (
    <Card title={t("forum.moderation.feeds")}>
      <p className="mb-3 text-sm text-fg-muted">{t("forum.moderation.feedsRule")}</p>
      <form onSubmit={submit} className="grid gap-3 sm:grid-cols-3">
        <TextField label={t("forum.moderation.feedName")} name="name" error={fieldError(add.error, "name")} />
        <TextField label={t("forum.moderation.feedUrl")} name="url" type="url" error={fieldError(add.error, "url")} className="sm:col-span-2" />
        <div><Button type="submit" size="sm" disabled={add.isPending}>{t("forum.moderation.addFeed")}</Button></div>
      </form>
      {feeds.data?.length === 0 ? <EmptyState title={t("forum.moderation.noFeeds")} /> : null}
      <ul className="mt-4 space-y-2 text-sm">
        {feeds.data?.map((f) => (
          <li key={f.public_id} className="border-b border-border pb-2">
            <p className="font-semibold">{f.name} {f.enabled ? null : <Badge tone="warning">{t("forum.moderation.off")}</Badge>}</p>
            <p className="break-all text-xs text-fg-muted">{f.url}</p>
            <p className="text-xs">
              {f.last_fetched_at ? t("forum.moderation.lastFetched", { when: formatDateTime(f.last_fetched_at), count: f.headlines }) : t("forum.moderation.neverFetched")}
            </p>
            {f.last_error ? <p className="text-xs text-danger">{f.last_error}</p> : null}
            <div className="mt-1 flex gap-2">
              <Button size="sm" variant="secondary" disabled={refresh.isPending} onClick={() => refresh.mutate(f.public_id)}>{t("forum.moderation.fetchNow")}</Button>
              <Button size="sm" variant="ghost" onClick={() => toggle.mutate(f)}>{f.enabled ? t("forum.moderation.turnOff") : t("forum.moderation.turnOn")}</Button>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function ModerationPage() {
  const { t } = useTranslation();
  const me = useForumMe();
  const [done, setDone] = useState(false);
  const markDone = () => setDone(true);
  const queue = useQuery({
    queryKey: ["forum", "moderation", "queue"], enabled: Boolean(me.data?.is_moderator),
    queryFn: () => api.get<{ reports: QueueItem[]; appeals: AppealItem[] }>("/forum/moderation/queue/"),
  });
  if (me.isPending) return <LoadingState label={t("common.loading")} />;
  if (me.isError) return <ErrorState message={errorMessage(t, me.error)} />;
  if (!me.data.is_moderator) return <ErrorState message={t("forum.moderation.onlyModerators")} />;
  return (
    <div className="space-y-4">
      <PageHeader title={t("forum.moderation.title")} description={t("forum.moderation.description")} />
      {done ? <Alert tone="success">{t("forum.moderation.done")}</Alert> : null}
      <Card title={t("forum.moderation.reports", { count: queue.data?.reports.length ?? 0 })}>
        {queue.isPending ? <LoadingState label={t("common.loading")} /> : null}
        {queue.isError ? <ErrorState message={errorMessage(t, queue.error)} /> : null}
        {queue.data?.reports.length === 0 ? <EmptyState title={t("forum.moderation.noReports")} /> : null}
        <ul className="space-y-6">
          {queue.data?.reports.map((item) => (
            <li key={`${item.target_type}-${item.target}`} className="space-y-2 border-b border-border pb-4">
              <TargetView item={item} />
              <ul className="text-sm">
                {item.reports.map((r, i) => (
                  <li key={i}>• {t(`forum.reportCategories.${r.category}`)}{r.details ? `: ${r.details}` : ""} <span className="text-fg-muted">({r.reporter}, {formatDateTime(r.created_at)})</span></li>
                ))}
              </ul>
              {item.author_warnings ? <p className="text-xs text-warning">{t("forum.moderation.earlierWarnings", { count: item.author_warnings })}</p> : null}
              <ActionForm item={item} onDone={markDone} />
            </li>
          ))}
        </ul>
      </Card>
      <Card title={t("forum.moderation.appeals", { count: queue.data?.appeals.length ?? 0 })}>
        {queue.data?.appeals.length === 0 ? <EmptyState title={t("forum.moderation.noAppeals")} /> : null}
        <ul className="space-y-6">
          {queue.data?.appeals.map((a) => (
            <li key={a.public_id} className="space-y-2 border-b border-border pb-4">
              <TargetView item={a} />
              <p className="text-sm">{t("forum.moderation.removedBecause", { by: a.removed_by, reason: a.removal_reason })}</p>
              <p className="text-sm"><strong>{t("forum.moderation.appealBy", { name: a.appellant })}</strong> {a.text}</p>
              <AppealDecision a={a} onDone={markDone} />
            </li>
          ))}
        </ul>
      </Card>
      <HeadlinesAdmin />
      <FeedsAdmin />
    </div>
  );
}
