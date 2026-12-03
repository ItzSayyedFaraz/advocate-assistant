import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { AboutData, ResearchBookmark, ResearchFolder, TopicFollowInfo } from "../../lib/types";
import { BookmarkEditor, CitationLine, DocumentTitle, JudgmentTitle, ResearchNav, SectionTitle } from "./shared";
import { useFolders } from "./useFolders";

export function SavedPage() {
  const { t } = useTranslation();
  const [folder, setFolder] = useState("");
  const folders = useFolders();
  const bookmarks = useQuery({
    queryKey: ["research", "bookmarks", folder],
    queryFn: () => api.get<ResearchBookmark[]>(`/library/bookmarks/${folder ? `?folder=${folder}` : ""}`),
  });
  return (
    <div className="space-y-4">
      <PageHeader title={t("research.saved")} description={t("research.savedDescription")} />
      <ResearchNav />
      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <FolderPanel folders={folders.data ?? []} selected={folder} onSelect={setFolder} />
        <Card title={t("research.savedItems")}>
          {bookmarks.isPending ? <LoadingState label={t("common.loading")} /> : bookmarks.isError ? (
            <ErrorState message={errorMessage(t, bookmarks.error)} onRetry={() => void bookmarks.refetch()} retryLabel={t("common.retry")} />
          ) : bookmarks.data.length === 0 ? <EmptyState title={t("research.nothingSaved")}>{t("research.nothingSavedHint")}</EmptyState> : (
            <ul className="divide-y divide-border">
              {bookmarks.data.map((b) => <SavedItem key={b.public_id} b={b} />)}
            </ul>
          )}
        </Card>
      </div>
      <FollowsPanel />
    </div>
  );
}

function SavedItem({ b }: { b: ResearchBookmark }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  return (
    <li className="space-y-1 py-3">
      {b.type === "judgment" && b.judgment ? (
        <>
          <JudgmentTitle j={b.judgment} paragraph={b.paragraph?.number} />
          <div><CitationLine j={b.judgment} /></div>
          {b.paragraph ? <p className="text-sm"><span className="font-semibold">{t("research.paraShort", { number: b.paragraph.number })}</span> {b.paragraph.text}</p> : null}
        </>
      ) : b.section ? <SectionTitle s={b.section} /> : b.document ? <DocumentTitle d={b.document} /> : null}
      <p className="text-xs text-fg-muted">
        {b.folder ? `${b.folder.name} · ` : ""}{t("research.savedOn", { date: formatDate(b.created_at) })}
      </p>
      {b.note ? <p className="text-sm italic">{t("research.yourNote")}: {b.note}</p> : null}
      <Button size="sm" variant="ghost" onClick={() => setEditing((v) => !v)}>{t("research.editSaved")}</Button>
      {editing ? (
        <BookmarkEditor
          target={b.judgment ? { judgment: b.judgment.public_id } : b.document ? { document: b.document.public_id } : { act: b.section!.act.code, section: b.section!.number }}
          existing={b} onDone={() => setEditing(false)} />
      ) : null}
    </li>
  );
}

function FolderPanel({ folders, selected, onSelect }: { folders: ResearchFolder[]; selected: string; onSelect: (id: string) => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => api.post<ResearchFolder>("/library/folders/", { name }),
    onSuccess: () => { setName(""); void qc.invalidateQueries({ queryKey: ["research", "folders"] }); },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/library/folders/${id}/`),
    onSuccess: () => { onSelect(""); void qc.invalidateQueries({ queryKey: ["research"] }); },
  });
  function submit(e: FormEvent) { e.preventDefault(); if (name.trim()) create.mutate(); }
  return (
    <Card title={t("research.folders")}>
      <ul className="space-y-1 text-sm">
        <li><Button size="sm" variant={selected === "" ? "primary" : "ghost"} aria-pressed={selected === ""} onClick={() => onSelect("")}>{t("research.allSaved")}</Button></li>
        {folders.map((f) => (
          <li key={f.public_id} className="flex items-center justify-between gap-1">
            <Button size="sm" variant={selected === f.public_id ? "primary" : "ghost"} aria-pressed={selected === f.public_id} onClick={() => onSelect(f.public_id)}>
              {f.name} ({f.count ?? 0})
            </Button>
            <Button size="sm" variant="ghost" aria-label={t("research.deleteFolder", { name: f.name })} onClick={() => remove.mutate(f.public_id)}>✕</Button>
          </li>
        ))}
      </ul>
      <form className="mt-3 space-y-2" onSubmit={submit}>
        <TextField label={t("research.newFolder")} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        <Button size="sm" type="submit" disabled={create.isPending}>{t("research.createFolder")}</Button>
        {create.isError ? <Alert tone="danger" role="alert">{errorMessage(t, create.error)}</Alert> : null}
      </form>
      <p className="mt-2 text-xs text-fg-muted">{t("research.folderDeleteNote")}</p>
    </Card>
  );
}

function FollowsPanel() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const follows = useQuery({ queryKey: ["research", "follows"], queryFn: () => api.get<TopicFollowInfo[]>("/library/follows/") });
  const [query, setQuery] = useState("");
  const add = useMutation({
    mutationFn: () => api.post("/library/follows/", { query, frequency: "weekly" }),
    onSuccess: () => { setQuery(""); void qc.invalidateQueries({ queryKey: ["research", "follows"] }); },
  });
  const update = useMutation({
    mutationFn: ({ id, frequency }: { id: string; frequency: string }) => api.patch(`/library/follows/${id}/`, { frequency }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["research", "follows"] }),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/library/follows/${id}/`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["research", "follows"] }),
  });
  return (
    <Card title={t("research.followedTopics")}>
      <p className="mb-2 text-sm text-fg-muted">{t("research.followsDescription")}</p>
      {follows.isPending ? <LoadingState label={t("common.loading")} /> : follows.isError ? (
        <ErrorState message={errorMessage(t, follows.error)} onRetry={() => void follows.refetch()} retryLabel={t("common.retry")} />
      ) : follows.data.length === 0 ? <EmptyState title={t("research.noFollows")} /> : (
        <ul className="divide-y divide-border">
          {follows.data.map((f) => (
            <li key={f.public_id} className="flex flex-wrap items-end justify-between gap-2 py-2">
              <span className="font-semibold">“{f.query}”</span>
              <span className="flex items-end gap-2">
                <SelectField label={t("research.frequency")} value={f.frequency}
                  onChange={(e) => update.mutate({ id: f.public_id, frequency: e.target.value })}
                  options={[{ value: "weekly", label: t("research.weekly") }, { value: "monthly", label: t("research.monthly") }]} />
                <Button size="sm" variant="danger" onClick={() => remove.mutate(f.public_id)}>{t("research.unfollow")}</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (query.trim()) add.mutate(); }}>
        <TextField label={t("research.followNew")} value={query} maxLength={200} onChange={(e) => setQuery(e.target.value)} />
        <Button size="sm" type="submit" disabled={add.isPending}>{t("research.follow")}</Button>
      </form>
      {add.isError ? <Alert tone="danger" role="alert">{errorMessage(t, add.error)}</Alert> : null}
    </Card>
  );
}

export function AboutDataPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["research", "about"], queryFn: () => api.get<AboutData>("/library/about/") });
  return (
    <div className="space-y-4">
      <PageHeader title={t("research.aboutData")} description={t("research.aboutDescription")} />
      <ResearchNav />
      <Card>
        {q.isPending ? <LoadingState label={t("common.loading")} /> : q.isError ? (
          <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
        ) : q.data.sources.length === 0 ? <EmptyState title={t("research.libraryEmpty")} /> : (
          <ul className="space-y-3">
            {q.data.sources.map((s) => (
              <li key={s.code}>
                <a className="font-semibold text-primary underline" href={s.url} target="_blank" rel="noreferrer">{s.name}</a>
                <p className="text-sm">{s.attribution}</p>
                <p className="text-xs text-fg-muted">
                  {t("research.licence", { licence: s.licence })} · {t("research.judgmentCount", { count: s.judgments })} · {t("research.actCount", { count: s.acts })} · {t("research.documentCount", { count: s.documents })}
                  {s.last_added ? ` · ${t("research.lastAdded", { date: formatDate(s.last_added) })}` : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Alert>{t("research.noHeadnotes")}</Alert>
    </div>
  );
}
