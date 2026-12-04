import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import {
  deleteWith, REPORT_CATEGORIES, topicName, useForumMe, type DiscussionDetail, type ForumComment, type ForumMe,
  type ForumPerson, type TargetType,
} from "./forum";
import { AuthorName, ForumAccessNotice, PinBadge } from "./ForumPage";

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

function useRefresh(id: string) {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["forum", "discussion", id] });
}

/** Report a post to the moderators (category + optional details). */
function ReportForm({ targetType, target, onDone }: { targetType: TargetType; target: string; onDone: () => void }) {
  const { t } = useTranslation();
  const report = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post("/forum/reports/", body),
  });
  if (report.isSuccess) return <Alert tone="success">{t("forum.reported")}</Alert>;
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    report.mutate({ target_type: targetType, target, category: data.get("category"), details: String(data.get("details") ?? "") });
  }
  return (
    <form onSubmit={submit} className="mt-2 space-y-2 rounded-md border border-border p-3">
      <SelectField label={t("forum.reportReason")} name="category" error={fieldError(report.error, "category")}
        options={REPORT_CATEGORIES.map((c) => ({ value: c, label: t(`forum.reportCategories.${c}`) }))} />
      <TextAreaField label={t("forum.reportDetails")} name="details" rows={2} error={fieldError(report.error, "details")} />
      {report.isError && !fieldError(report.error, "category") && !fieldError(report.error, "details") ? (
        <ErrorState message={errorMessage(t, report.error)} />
      ) : null}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={report.isPending}>{t("forum.sendReport")}</Button>
        <Button size="sm" variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </form>
  );
}

/** Pick people to @mention (forum readers only; the server checks again). */
function MentionPicker({ value, onChange }: { value: ForumPerson[]; onChange: (p: ForumPerson[]) => void }) {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const found = useQuery({
    queryKey: ["forum", "members", q], enabled: q.trim().length >= 2,
    queryFn: () => api.get<ForumPerson[]>(`/forum/members/?q=${encodeURIComponent(q.trim())}`),
  });
  return (
    <div className="space-y-1">
      <TextField label={t("forum.mention")} value={q} onChange={(e) => setQ(e.target.value)} hint={t("forum.mentionHint")} />
      <div className="flex flex-wrap gap-2">
        {found.data?.filter((p) => !value.some((v) => v.public_id === p.public_id)).map((p) => (
          <Button key={p.public_id} size="sm" variant="secondary" onClick={() => { onChange([...value, p]); setQ(""); }}>
            + {p.full_name}
          </Button>
        ))}
      </div>
      {value.length ? (
        <p className="text-sm">
          {t("forum.mentioning")}{" "}
          {value.map((p) => (
            <button key={p.public_id} type="button" className="mr-2 underline" onClick={() => onChange(value.filter((v) => v !== p))}
              aria-label={t("forum.removeMention", { name: p.full_name })}>
              @{p.full_name} ×
            </button>
          ))}
        </p>
      ) : null}
    </div>
  );
}

function CommentForm({ discussionId, parent, onDone }: { discussionId: string; parent?: string; onDone?: () => void }) {
  const { t } = useTranslation();
  const refresh = useRefresh(discussionId);
  const [body, setBody] = useState("");
  const [mentions, setMentions] = useState<ForumPerson[]>([]);
  const post = useMutation({
    mutationFn: () => api.post(`/forum/discussions/${discussionId}/comments/`, {
      body, parent: parent ?? null, mentions: mentions.map((m) => m.public_id),
    }),
    onSuccess: () => { setBody(""); setMentions([]); refresh(); onDone?.(); },
  });
  return (
    <form onSubmit={(e) => { e.preventDefault(); post.mutate(); }} className="space-y-2">
      <TextAreaField label={parent ? t("forum.yourReply") : t("forum.addComment")} rows={3} value={body}
        onChange={(e) => setBody(e.target.value)} error={fieldError(post.error, "body")} />
      <MentionPicker value={mentions} onChange={setMentions} />
      {post.isError && !fieldError(post.error, "body") ? <ErrorState message={errorMessage(t, post.error)} /> : null}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={post.isPending || body.trim().length < 2}>{t("forum.postComment")}</Button>
        {onDone ? <Button size="sm" variant="ghost" onClick={onDone}>{t("common.cancel")}</Button> : null}
      </div>
    </form>
  );
}

function History({ path }: { path: string }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["forum", "history", path], queryFn: () => api.get<{ title?: string; body: string; replaced_at: string }[]>(path) });
  if (q.isPending) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} />;
  return (
    <ol className="mt-2 space-y-2 border-l-2 border-border pl-3 text-sm">
      {q.data.map((e, i) => (
        <li key={i}>
          <p className="text-xs text-fg-muted">{t("forum.replacedAt", { when: formatDateTime(e.replaced_at) })}</p>
          {e.title ? <p className="font-semibold">{e.title}</p> : null}
          <p className="whitespace-pre-wrap">{e.body}</p>
        </li>
      ))}
    </ol>
  );
}

function CommentItem({ c, discussionId, me, open, children }: {
  c: ForumComment; discussionId: string; me: ForumMe; open: boolean; children: React.ReactNode;
}) {
  const { t } = useTranslation();
  const refresh = useRefresh(discussionId);
  const [mode, setMode] = useState<"" | "reply" | "edit" | "report" | "history">("");
  const [body, setBody] = useState(c.body);
  const edit = useMutation({
    mutationFn: () => api.patch(`/forum/comments/${c.public_id}/`, { body }),
    onSuccess: () => { setMode(""); refresh(); },
  });
  const remove = useMutation({ mutationFn: () => api.delete(`/forum/comments/${c.public_id}/`), onSuccess: refresh });
  const toggle = (m: typeof mode) => setMode((x) => (x === m ? "" : m));
  return (
    <li id={`c-${c.public_id}`} className="border-l-2 border-border pl-3">
      <p className="text-xs text-fg-muted">
        <AuthorName person={c.author} /> · {formatDateTime(c.created_at)}{c.edited ? ` · ${t("forum.edited")}` : ""}
      </p>
      {c.status === "deleted" ? <p className="text-sm italic text-fg-muted">{t("forum.commentDeleted")}</p> : null}
      {c.status === "removed" ? (
        <p className="text-sm italic text-danger">
          {t("forum.commentRemoved")}{c.removed_reason ? ` ${t("forum.reason", { reason: c.removed_reason })}` : ""}
        </p>
      ) : null}
      {c.body && mode !== "edit" ? <p className="whitespace-pre-wrap text-sm">{c.body}</p> : null}
      {mode === "edit" ? (
        <form onSubmit={(e) => { e.preventDefault(); edit.mutate(); }} className="space-y-2">
          <TextAreaField label={t("forum.editComment")} rows={3} value={body} onChange={(e) => setBody(e.target.value)}
            error={fieldError(edit.error, "body")} />
          <Button type="submit" size="sm" disabled={edit.isPending}>{t("common.save")}</Button>
        </form>
      ) : null}
      {c.status === "visible" ? (
        <div className="mt-1 flex flex-wrap gap-3 text-xs">
          {open && me.can_post ? <button type="button" className="underline" onClick={() => toggle("reply")}>{t("forum.reply")}</button> : null}
          {c.mine ? <button type="button" className="underline" onClick={() => toggle("edit")}>{t("common.edit")}</button> : null}
          {c.mine ? (
            <button type="button" className="underline" onClick={() => { if (window.confirm(t("forum.confirmDeleteComment"))) remove.mutate(); }}>
              {t("forum.delete")}
            </button>
          ) : null}
          {!c.mine ? <button type="button" className="underline" onClick={() => toggle("report")}>{t("forum.report")}</button> : null}
          {c.edited ? <button type="button" className="underline" onClick={() => toggle("history")}>{t("forum.history")}</button> : null}
        </div>
      ) : null}
      {mode === "reply" ? <CommentForm discussionId={discussionId} parent={c.public_id} onDone={() => setMode("")} /> : null}
      {mode === "report" ? <ReportForm targetType="comment" target={c.public_id} onDone={() => setMode("")} /> : null}
      {mode === "history" ? <History path={`/forum/comments/${c.public_id}/history/`} /> : null}
      {children}
    </li>
  );
}

function CommentTree({ d, me }: { d: DiscussionDetail; me: ForumMe }) {
  const byParent = new Map<string | null, ForumComment[]>();
  for (const c of d.comments) byParent.set(c.parent, [...(byParent.get(c.parent) ?? []), c]);
  const open = d.status === "visible";
  const render = (parent: string | null) => {
    const rows = byParent.get(parent) ?? [];
    if (!rows.length) return null;
    return (
      <ul className="mt-2 space-y-3">
        {rows.map((c) => (
          <CommentItem key={c.public_id} c={c} discussionId={d.public_id} me={me} open={open}>{render(c.public_id)}</CommentItem>
        ))}
      </ul>
    );
  };
  return render(null);
}

function Stances({ d, me }: { d: DiscussionDetail; me: ForumMe }) {
  const { t } = useTranslation();
  const refresh = useRefresh(d.public_id);
  const mine = d.stances.find((s) => s.mine);
  const [position, setPosition] = useState<"agree" | "disagree">(mine?.position ?? "agree");
  const [reason, setReason] = useState(mine?.reason ?? "");
  const [reporting, setReporting] = useState("");
  const save = useMutation({
    mutationFn: () => api.put(`/forum/discussions/${d.public_id}/stance/`, { position, reason }),
    onSuccess: refresh,
  });
  const withdraw = useMutation({ mutationFn: () => api.delete(`/forum/discussions/${d.public_id}/stance/`), onSuccess: refresh });
  const side = (pos: "agree" | "disagree") => d.stances.filter((s) => s.position === pos);
  return (
    <Card title={t("forum.stances.title")}>
      <p className="mb-3 text-xs text-fg-muted">{t("forum.stances.note")}</p>
      <div className="grid gap-4 sm:grid-cols-2">
        {(["agree", "disagree"] as const).map((pos) => (
          <section key={pos} aria-label={t(`forum.stances.${pos}`)}>
            <h3 className="font-semibold">{t(`forum.stances.${pos}Count`, { count: pos === "agree" ? d.agree_count : d.disagree_count })}</h3>
            <ul className="mt-2 space-y-2">
              {side(pos).map((s) => (
                <li key={s.public_id} className="rounded-md border border-border p-2 text-sm">
                  <p className="text-xs text-fg-muted"><AuthorName person={s.author} /></p>
                  {s.status === "removed" ? <p className="italic text-danger">{t("forum.reasonRemoved", { reason: s.removed_reason })}</p> : null}
                  <p className="whitespace-pre-wrap">{s.reason}</p>
                  {!s.mine && s.status === "visible" ? (
                    <button type="button" className="text-xs underline" onClick={() => setReporting(s.public_id)}>{t("forum.report")}</button>
                  ) : null}
                  {reporting === s.public_id ? <ReportForm targetType="stance" target={s.public_id} onDone={() => setReporting("")} /> : null}
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {me.can_post && !d.mine && d.status === "visible" ? (
        <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="mt-4 space-y-2 border-t border-border pt-3">
          <fieldset className="flex gap-4 text-sm">
            <legend className="mb-1 font-semibold">{t("forum.stances.yourView")}</legend>
            {(["agree", "disagree"] as const).map((pos) => (
              <label key={pos} className="flex items-center gap-1">
                <input type="radio" name="position" checked={position === pos} onChange={() => setPosition(pos)} />
                {t(`forum.stances.${pos}`)}
              </label>
            ))}
          </fieldset>
          <TextAreaField label={t("forum.stances.reason")} rows={3} value={reason} onChange={(e) => setReason(e.target.value)}
            error={fieldError(save.error, "reason")} />
          <p className="text-xs text-fg-muted">{t("forum.stances.reasonHint", { count: reason.trim().length })}</p>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={save.isPending || reason.trim().length < 20}>
              {mine ? t("forum.stances.update") : t("forum.stances.submit")}
            </Button>
            {mine?.status === "visible" ? <Button size="sm" variant="ghost" onClick={() => withdraw.mutate()}>{t("forum.stances.withdraw")}</Button> : null}
          </div>
        </form>
      ) : null}
    </Card>
  );
}

function PollCard({ d, me }: { d: DiscussionDetail; me: ForumMe }) {
  const { t } = useTranslation();
  const refresh = useRefresh(d.public_id);
  const vote = useMutation({ mutationFn: (option: number) => api.post(`/forum/discussions/${d.public_id}/poll/vote/`, { option }), onSuccess: refresh });
  const p = d.poll;
  if (!p) return null;
  const canVote = me.can_post && p.my_vote === null && !p.closed && d.status === "visible";
  return (
    <Card title={t("forum.poll")}>
      <p className="font-semibold">{p.question}</p>
      <p className="text-xs text-fg-muted">
        {p.closed ? t("forum.pollClosed") : p.closes_at ? t("forum.pollClosesAt", { when: formatDateTime(p.closes_at) }) : t("forum.pollOpen")}
        {" · "}{t("forum.pollTotal", { count: p.total })}
      </p>
      <ul className="mt-2 space-y-2">
        {p.options.map((o) => {
          const pct = p.total ? Math.round((o.votes / p.total) * 100) : 0;
          return (
            <li key={o.id} className="text-sm">
              <div className="flex items-center justify-between gap-2">
                <span>{o.text}{p.my_vote === o.id ? ` (${t("forum.yourVote")})` : ""}</span>
                {canVote ? <Button size="sm" variant="secondary" disabled={vote.isPending} onClick={() => vote.mutate(o.id)}>{t("forum.vote")}</Button>
                  : <span>{t("forum.pollResult", { votes: o.votes, pct })}</span>}
              </div>
              <div className="mt-1 h-2 rounded bg-surface-muted"><div className="h-2 rounded bg-primary" style={{ width: `${pct}%` }} /></div>
            </li>
          );
        })}
      </ul>
      {vote.isError ? <ErrorState message={errorMessage(t, vote.error)} /> : null}
    </Card>
  );
}

function AppealBox({ d }: { d: DiscussionDetail }) {
  const { t } = useTranslation();
  const refresh = useRefresh(d.public_id);
  const [text, setText] = useState("");
  const appeal = useMutation({ mutationFn: () => api.post("/forum/appeals/", { action: d.appeal?.action, text }), onSuccess: refresh });
  if (!d.appeal) return null;
  if (d.appeal.state) return <Alert>{t(`forum.appealState.${d.appeal.state}`)}</Alert>;
  if (!d.appeal.can_appeal) return null;
  return (
    <form onSubmit={(e) => { e.preventDefault(); appeal.mutate(); }} className="space-y-2">
      <TextAreaField label={t("forum.appealText")} rows={3} value={text} onChange={(e) => setText(e.target.value)} error={fieldError(appeal.error, "text")} />
      <Button type="submit" size="sm" disabled={appeal.isPending || text.trim().length < 10}>{t("forum.sendAppeal")}</Button>
    </form>
  );
}

function EditForm({ d, onDone }: { d: DiscussionDetail; onDone: () => void }) {
  const { t } = useTranslation();
  const refresh = useRefresh(d.public_id);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.patch(`/forum/discussions/${d.public_id}/`, body),
    onSuccess: () => { refresh(); onDone(); },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    save.mutate({ title: String(data.get("title") ?? ""), body: String(data.get("body") ?? "") });
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      <TextField label={t("forum.titleField")} name="title" defaultValue={d.title} error={fieldError(save.error, "title")} />
      <TextAreaField label={t("forum.bodyField")} name="body" rows={8} defaultValue={d.body} error={fieldError(save.error, "body")} />
      <p className="text-xs text-fg-muted">{t("forum.editNote")}</p>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>{t("common.save")}</Button>
        <Button size="sm" variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </form>
  );
}

export function DiscussionPage() {
  const { t, i18n } = useTranslation();
  const { discussionId = "" } = useParams();
  const navigate = useNavigate();
  const me = useForumMe();
  const refresh = useRefresh(discussionId);
  const q = useQuery({
    queryKey: ["forum", "discussion", discussionId], enabled: Boolean(me.data?.can_read),
    queryFn: () => api.get<DiscussionDetail>(`/forum/discussions/${discussionId}/`),
  });
  const [mode, setMode] = useState<"" | "edit" | "report" | "history">("");
  const act = useMutation({
    mutationFn: async (what: string) => {
      const base = `/forum/discussions/${discussionId}`;
      const d = q.data!;
      if (what === "pin") return api.post(`${base}/pin/`);
      if (what === "unpin") return api.delete(`${base}/pin/`);
      if (what === "bookmark") return d.bookmarked ? api.delete(`${base}/bookmark/`) : api.post(`${base}/bookmark/`);
      if (what === "follow") {
        const body = { kind: "discussion", target: discussionId };
        return d.following ? deleteWith("/forum/follows/", body) : api.post("/forum/follows/", body);
      }
      if (what === "followAuthor") {
        const body = { kind: "advocate", target: d.author.public_id };
        return d.following_author ? deleteWith("/forum/follows/", body) : api.post("/forum/follows/", body);
      }
      if (what === "delete") return api.delete(`${base}/`);
      return null;
    },
    onSuccess: (_, what) => (what === "delete" ? void navigate("/app/forum") : refresh()),
  });
  const download = useMutation({
    mutationFn: (id: string) => api.get<{ url: string }>(`/forum/attachments/${id}/link/`),
    onSuccess: (r) => { window.location.assign(r.url); },
  });

  if (me.isPending || (me.data?.can_read && q.isPending)) return <LoadingState label={t("common.loading")} />;
  if (me.isError) return <ErrorState message={errorMessage(t, me.error)} />;
  if (!me.data.can_read) return <ErrorState message={t("forum.noAccess")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />;
  const d = q.data!;
  const visible = d.status === "visible";

  return (
    <div className="space-y-4">
      <Link to="/app/forum" className="text-sm underline">← {t("forum.title")}</Link>
      <ForumAccessNotice me={me.data} />
      <Card>
        <div className="flex flex-wrap items-center gap-2">
          <PinBadge pin={d.pin} />
          <Badge>{topicName(d.topic, i18n.resolvedLanguage)}</Badge>
          {d.status === "removed" ? <Badge tone="danger">{t("forum.removed")}</Badge> : null}
        </div>
        <h1 className="mt-2 text-2xl font-semibold">{d.title}</h1>
        <p className="mt-1 text-sm text-fg-muted">
          <AuthorName person={d.author} /> · {formatDateTime(d.created_at)}
          {d.edited ? ` · ${t("forum.edited")}` : ""}{d.court ? ` · ${d.court.name_en}` : ""}
          {d.pinned_until ? ` · ${t("forum.pinnedUntil", { when: formatDateTime(d.pinned_until) })}` : ""}
        </p>
        {d.status === "removed" ? (
          <div className="mt-3 space-y-2">
            <Alert tone="danger">{t("forum.removedNotice", { reason: d.removed_reason })}</Alert>
            <AppealBox d={d} />
          </div>
        ) : null}
        {d.headline ? (
          <p className="mt-3 text-sm">
            {t("forum.aboutHeadline")}:{" "}
            <a href={d.headline.source_url} target="_blank" rel="noopener noreferrer nofollow" className="underline">{d.headline.title}</a>
            {" "}({d.headline.source_name})
          </p>
        ) : null}
        {d.judgment ? (
          <p className="mt-2 text-sm">
            {t("forum.aboutJudgment")}:{" "}
            <Link className="underline" to={`/app/research/judgments/${d.judgment.public_id}`}>{d.judgment.case_name}</Link>
            {d.judgment.citation ? ` (${d.judgment.citation})` : ""}
          </p>
        ) : null}
        {mode === "edit" ? <div className="mt-4"><EditForm d={d} onDone={() => setMode("")} /></div>
          : <p className="mt-4 whitespace-pre-wrap">{d.body}</p>}
        {d.tags.length ? <div className="mt-3 flex flex-wrap gap-1">{d.tags.map((tag) => <Badge key={tag}>#{tag}</Badge>)}</div> : null}
        {d.attachments.length ? (
          <ul className="mt-3 space-y-1 text-sm">
            {d.attachments.map((a) => (
              <li key={a.public_id}>
                📎 <button type="button" className="underline" onClick={() => download.mutate(a.public_id)}>{a.name}</button>
                <span className="text-fg-muted"> ({Math.ceil(a.size / 1024)} KB)</span>
              </li>
            ))}
          </ul>
        ) : null}
        {visible ? (
          <div className="mt-4 flex flex-wrap gap-2 border-t border-border pt-3">
            {d.mine ? <Button size="sm" variant="secondary" onClick={() => setMode(mode === "edit" ? "" : "edit")}>{t("common.edit")}</Button> : null}
            {d.mine && me.data.can_post && d.pin !== "site" ? (
              d.pin === "own"
                ? <Button size="sm" variant="secondary" onClick={() => act.mutate("unpin")}>{t("forum.unpin")}</Button>
                : <Button size="sm" variant="secondary" onClick={() => act.mutate("pin")}>
                    {t("forum.pinOwn", { hours: me.data.own_pin_hours })}
                  </Button>
            ) : null}
            <Button size="sm" variant="secondary" onClick={() => act.mutate("bookmark")}>{d.bookmarked ? t("forum.unbookmark") : t("forum.bookmark")}</Button>
            <Button size="sm" variant="secondary" onClick={() => act.mutate("follow")}>{d.following ? t("forum.unfollow") : t("forum.follow")}</Button>
            {!d.mine ? (
              <Button size="sm" variant="secondary" onClick={() => act.mutate("followAuthor")}>
                {d.following_author ? t("forum.unfollowAuthor", { name: d.author.full_name }) : t("forum.followAuthor", { name: d.author.full_name })}
              </Button>
            ) : null}
            {d.edit_count ? <Button size="sm" variant="ghost" onClick={() => setMode(mode === "history" ? "" : "history")}>{t("forum.historyCount", { count: d.edit_count })}</Button> : null}
            {!d.mine ? <Button size="sm" variant="ghost" onClick={() => setMode(mode === "report" ? "" : "report")}>{t("forum.report")}</Button> : null}
            {d.mine ? (
              <Button size="sm" variant="danger" onClick={() => { if (window.confirm(t("forum.confirmDelete"))) act.mutate("delete"); }}>
                {t("forum.delete")}
              </Button>
            ) : null}
          </div>
        ) : null}
        {act.isError ? <div className="mt-2"><ErrorState message={errorMessage(t, act.error)} /></div> : null}
        {mode === "report" ? <ReportForm targetType="discussion" target={d.public_id} onDone={() => setMode("")} /> : null}
        {mode === "history" ? <History path={`/forum/discussions/${d.public_id}/history/`} /> : null}
      </Card>
      <PollCard d={d} me={me.data} />
      <Stances d={d} me={me.data} />
      <Card title={t("forum.commentsCount", { count: d.comment_count })}>
        {visible && me.data.can_post ? <CommentForm discussionId={d.public_id} /> : null}
        <CommentTree d={d} me={me.data} />
      </Card>
    </div>
  );
}
