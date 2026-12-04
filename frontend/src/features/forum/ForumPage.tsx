import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import {
  deleteWith, topicName, useForumMe, type DiscussionSummary, type ForumMe, type Headline, type Page,
} from "./forum";

/** Who may do what, said plainly at the top of every forum page. */
export function ForumAccessNotice({ me }: { me: ForumMe }) {
  const { t } = useTranslation();
  return (
    <div className="space-y-2">
      {!me.can_post && !me.is_moderator ? (
        <Alert tone="warning">
          {t("forum.readOnly")} <Link className="underline" to="/app/advocate-profile">{t("forum.getVerified")}</Link>
        </Alert>
      ) : null}
      <Alert>{t("forum.confidentialReminder")}</Alert>
    </div>
  );
}

export function PinBadge({ pin }: { pin: "" | "own" | "site" }) {
  const { t } = useTranslation();
  if (!pin) return null;
  return <Badge tone={pin === "site" ? "warning" : "info"}>{t(pin === "site" ? "forum.pinnedSite" : "forum.pinnedOwn")}</Badge>;
}

export function AuthorName({ person }: { person: { full_name: string; verified: boolean } | null }) {
  const { t } = useTranslation();
  if (!person) return <span className="text-fg-muted">{t("forum.deletedUser")}</span>;
  return (
    <span>
      {person.full_name}
      {person.verified ? <span className="ml-1 text-xs text-success" title={t("forum.verified")}>✓ {t("forum.verified")}</span> : null}
    </span>
  );
}

function HeadlineFeed({ canPost }: { canPost: boolean }) {
  const { t } = useTranslation();
  const headlines = useQuery({ queryKey: ["forum", "headlines"], queryFn: () => api.get<Headline[]>("/forum/headlines/") });
  return (
    <Card title={t("forum.headlines")}>
      <p className="mb-3 text-xs text-fg-muted">{t("forum.headlinesNote")}</p>
      {headlines.isPending ? <LoadingState label={t("common.loading")} /> : null}
      {headlines.isError ? <ErrorState message={errorMessage(t, headlines.error)} /> : null}
      {headlines.data && headlines.data.length === 0 ? <EmptyState title={t("forum.noHeadlines")} /> : null}
      <ul className="space-y-4">
        {headlines.data?.slice(0, 15).map((h) => (
          <li key={h.public_id} className="border-b border-border pb-3 last:border-0">
            <a href={h.source_url} target="_blank" rel="noopener noreferrer nofollow" className="font-semibold underline">
              {h.title}
            </a>
            <p className="text-xs text-fg-muted">
              {h.source_name}{h.published_at ? ` · ${formatDateTime(h.published_at)}` : ""}
            </p>
            {h.summary ? <p className="mt-1 text-sm">{h.summary}</p> : null}
            <div className="mt-1 flex gap-3 text-sm">
              <Link className="underline" to={`/app/forum?headline=${h.public_id}`}>{t("forum.seeDiscussions")}</Link>
              {canPost ? <Link className="underline" to={`/app/forum/new?headline=${h.public_id}`}>{t("forum.discussThis")}</Link> : null}
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function DiscussionRow({ d }: { d: DiscussionSummary }) {
  const { t, i18n } = useTranslation();
  return (
    <li className="border-b border-border py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <PinBadge pin={d.pin} />
        <Link to={`/app/forum/discussions/${d.public_id}`} className="font-semibold underline">{d.title}</Link>
        {d.status === "removed" ? <Badge tone="danger">{t("forum.removed")}</Badge> : null}
      </div>
      <p className="mt-1 text-sm text-fg-muted">
        {topicName(d.topic, i18n.resolvedLanguage)} · <AuthorName person={d.author} /> · {t("forum.lastActivity", { when: formatDateTime(d.last_activity_at) })}
      </p>
      <p className="mt-1 text-sm">
        {t("forum.counts", { comments: d.comment_count ?? 0, agree: d.agree_count ?? 0, disagree: d.disagree_count ?? 0 })}
        {d.judgment ? ` · ${t("forum.onJudgment", { name: d.judgment.case_name })}` : ""}
      </p>
      {d.tags.length ? (
        <div className="mt-1 flex flex-wrap gap-1">{d.tags.map((tag) => <Badge key={tag}>#{tag}</Badge>)}</div>
      ) : null}
    </li>
  );
}

export function ForumPage() {
  const { t, i18n } = useTranslation();
  const me = useForumMe();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const headline = params.get("headline") ?? "";
  const [filters, setFilters] = useState({
    q: "", topic: "", sort: "active", following: false, bookmarked: false, mine: false,
  });
  const [page, setPage] = useState(1);
  const query = new URLSearchParams({ page: String(page), sort: filters.sort });
  if (filters.q) query.set("q", filters.q);
  if (filters.topic) query.set("topic", filters.topic);
  if (headline) query.set("headline", headline);
  if (filters.following) query.set("following", "1");
  if (filters.bookmarked) query.set("bookmarked", "1");
  if (filters.mine) query.set("mine", "1");
  const list = useQuery({
    queryKey: ["forum", "discussions", query.toString()], enabled: Boolean(me.data?.can_read),
    queryFn: () => api.get<Page<DiscussionSummary>>(`/forum/discussions/?${query.toString()}`),
  });
  const follow = useMutation({
    mutationFn: ({ slug, on }: { slug: string; on: boolean }) =>
      on ? api.post("/forum/follows/", { kind: "topic", target: slug }) : deleteWith("/forum/follows/", { kind: "topic", target: slug }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["forum", "me"] }),
  });

  if (me.isPending) return <LoadingState label={t("common.loading")} />;
  if (me.isError) return <ErrorState message={errorMessage(t, me.error)} onRetry={() => void me.refetch()} retryLabel={t("common.retry")} />;
  if (!me.data.can_read) {
    return (
      <div>
        <PageHeader title={t("forum.title")} />
        <EmptyState title={t("forum.noAccess")}>{t("forum.noAccessHelp")}</EmptyState>
      </div>
    );
  }
  const topic = me.data.topics.find((x) => x.slug === filters.topic);
  const set = (patch: Partial<typeof filters>) => { setFilters((f) => ({ ...f, ...patch })); setPage(1); };

  function search(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    set({ q: String(new FormData(e.currentTarget).get("q") ?? "").trim() });
  }

  return (
    <div className="space-y-4">
      <PageHeader title={t("forum.title")} description={t("forum.description")} />
      <ForumAccessNotice me={me.data} />
      <div className="flex flex-wrap gap-3">
        {me.data.can_post ? <Button onClick={() => void navigate("/app/forum/new")}>{t("forum.newDiscussion")}</Button> : null}
        {me.data.is_moderator ? (
          <Button variant="secondary" onClick={() => void navigate("/app/forum/moderation")}>{t("forum.moderation.title")}</Button>
        ) : null}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card>
            <form onSubmit={search} className="flex flex-wrap items-end gap-3" role="search">
              <TextField label={t("forum.search")} name="q" defaultValue={filters.q} className="min-w-48 flex-1" />
              <Button type="submit" variant="secondary">{t("forum.searchButton")}</Button>
            </form>
            <div className="mt-3 grid gap-3 sm:grid-cols-2">
              <SelectField label={t("forum.topic")} value={filters.topic} onChange={(e) => set({ topic: e.target.value })}
                options={[{ value: "", label: t("forum.allTopics") },
                  ...me.data.topics.map((x) => ({ value: x.slug, label: topicName(x, i18n.resolvedLanguage) }))]} />
              <SelectField label={t("forum.sort")} value={filters.sort} onChange={(e) => set({ sort: e.target.value })}
                options={["active", "new", "top"].map((s) => ({ value: s, label: t(`forum.sorts.${s}`) }))} />
            </div>
            <div className="mt-3 flex flex-wrap gap-4 text-sm">
              {(["following", "bookmarked", "mine"] as const).map((k) => (
                <label key={k} className="flex items-center gap-2">
                  <input type="checkbox" checked={filters[k]} onChange={(e) => set({ [k]: e.target.checked })} />
                  {t(`forum.filters.${k}`)}
                </label>
              ))}
              {topic ? (
                <Button size="sm" variant="secondary" disabled={follow.isPending}
                  onClick={() => follow.mutate({ slug: topic.slug, on: !topic.followed })}>
                  {topic.followed ? t("forum.unfollowTopic") : t("forum.followTopic")}
                </Button>
              ) : null}
              {headline ? (
                <Button size="sm" variant="secondary" onClick={() => setParams({})}>{t("forum.clearHeadline")}</Button>
              ) : null}
            </div>
          </Card>
          <Card title={t("forum.discussions")}>
            {list.isPending ? <LoadingState label={t("common.loading")} /> : null}
            {list.isError ? <ErrorState message={errorMessage(t, list.error)} onRetry={() => void list.refetch()} retryLabel={t("common.retry")} /> : null}
            {list.data && list.data.results.length === 0 ? <EmptyState title={t("forum.noDiscussions")} /> : null}
            <ul>{list.data?.results.map((d) => <DiscussionRow key={d.public_id} d={d} />)}</ul>
            {list.data && (list.data.next || list.data.previous) ? (
              <div className="mt-3 flex gap-3">
                <Button size="sm" variant="secondary" disabled={!list.data.previous} onClick={() => setPage((p) => p - 1)}>{t("common.previous")}</Button>
                <Button size="sm" variant="secondary" disabled={!list.data.next} onClick={() => setPage((p) => p + 1)}>{t("common.next")}</Button>
              </div>
            ) : null}
          </Card>
        </div>
        <HeadlineFeed canPost={me.data.can_post} />
      </div>
    </div>
  );
}
