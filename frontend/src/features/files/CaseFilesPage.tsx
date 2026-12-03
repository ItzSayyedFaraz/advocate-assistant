import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { hasPermission, useMe } from "../../lib/auth";
import { cn } from "../../lib/cn";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { CaseDetail, CaseDocumentInfo, DocVersion, FolderInfo, SignedLink } from "../../lib/types";
import { ACCEPT, formatSize } from "./fileUtils";

export function CaseFilesPage() {
  const { caseId = "" } = useParams();
  const { t } = useTranslation();
  const me = useMe().data;
  const canUpload = hasPermission(me, "documents.upload");
  const [folder, setFolder] = useState("");
  const [q, setQ] = useState("");
  const [archived, setArchived] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const caseInfo = useQuery({ queryKey: ["case", caseId], queryFn: () => api.get<CaseDetail>(`/cases/${caseId}/`) });
  const folders = useQuery({ queryKey: ["case", caseId, "folders"], queryFn: () => api.get<FolderInfo[]>(`/cases/${caseId}/folders/`) });
  const params = new URLSearchParams({ ...(folder ? { folder } : {}), ...(q ? { q } : {}), ...(archived ? { archived: "true" } : {}) });
  const docs = useQuery({
    queryKey: ["case", caseId, "documents", params.toString()],
    queryFn: () => api.get<CaseDocumentInfo[]>(`/cases/${caseId}/documents/?${params.toString()}`),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to={`/app/cases/${caseId}`}>← {caseInfo.data?.title ?? t("cases.title")}</Link></p>
      <PageHeader title={t("files.title")} description={t("files.description")} />
      <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
        <Folders caseId={caseId} folders={folders.data ?? []} current={folder} onPick={(f) => { setFolder(f); setSelected(null); }} canEdit={canUpload} />
        <div className="space-y-4">
          {canUpload ? <UploadForm caseId={caseId} folders={folders.data ?? []} defaultFolder={folder === "none" ? "" : folder} /> : null}
          <Card>
            <div className="mb-3 flex flex-wrap items-end gap-3">
              <TextField label={t("files.search")} value={q} onChange={(e) => setQ(e.target.value)} />
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={archived} onChange={(e) => setArchived(e.target.checked)} />{t("files.showArchived")}</label>
            </div>
            <p className="mb-2 text-xs text-fg-muted">{t("files.searchHint")}</p>
            {docs.isPending ? <LoadingState label={t("common.loading")} /> : docs.isError ? (
              <ErrorState message={errorMessage(t, docs.error)} onRetry={() => void docs.refetch()} retryLabel={t("common.retry")} />
            ) : docs.data.length === 0 ? <EmptyState title={q ? t("files.noMatch") : t("files.empty")} /> : (
              <ul className="divide-y divide-border">
                {docs.data.map((d) => (
                  <li key={d.public_id} className="py-2">
                    <button type="button" className={cn("w-full text-left", selected === d.public_id && "font-semibold")} aria-expanded={selected === d.public_id}
                      onClick={() => setSelected(selected === d.public_id ? null : d.public_id)}>
                      <span className="text-primary underline">{d.title}</span>
                      <span className="ml-2 text-xs text-fg-muted">
                        {d.current_version ? `v${d.current_version.number} · ${formatSize(d.current_version.size)} · ${formatDate(d.updated_at)}` : ""}{d.folder ? ` · ${d.folder.name}` : ""}
                      </span>
                    </button>
                    {d.tags.length ? <div className="mt-1 flex flex-wrap gap-1">{d.tags.map((tg) => <Badge key={tg}>{tg}</Badge>)}</div> : null}
                    {selected === d.public_id ? <DocumentPanel docId={d.public_id} folders={folders.data ?? []} canUpload={canUpload} /> : null}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}

function Folders({ caseId, folders, current, onPick, canEdit }: {
  caseId: string; folders: FolderInfo[]; current: string; onPick: (f: string) => void; canEdit: boolean;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const create = useMutation({
    mutationFn: () => api.post(`/cases/${caseId}/folders/`, { name }),
    onSuccess: () => { setName(""); void qc.invalidateQueries({ queryKey: ["case", caseId, "folders"] }); },
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/folders/${id}/`),
    onSuccess: () => { onPick(""); void qc.invalidateQueries({ queryKey: ["case", caseId, "folders"] }); },
  });
  const item = (value: string, label: string, count?: number) => (
    <li key={value || "all"}>
      <button type="button" aria-current={current === value ? "true" : undefined} onClick={() => onPick(value)}
        className={cn("flex w-full justify-between rounded px-2 py-1 text-left text-sm", current === value ? "bg-primary/15 font-semibold text-primary" : "hover:bg-surface-muted")}>
        <span>{label}</span>{count !== undefined ? <span className="text-fg-muted">{count}</span> : null}
      </button>
    </li>
  );
  return (
    <Card title={t("files.folders")}>
      <ul className="space-y-1">
        {item("", t("files.allFiles"))}
        {item("none", t("files.noFolder"))}
        {folders.map((f) => item(f.public_id, f.name, f.document_count))}
      </ul>
      {canEdit && current && current !== "none" ? (
        <Button size="sm" variant="ghost" className="mt-2" disabled={remove.isPending} onClick={() => remove.mutate(current)}>{t("files.deleteFolder")}</Button>
      ) : null}
      {remove.error ? <Alert tone="danger">{errorMessage(t, remove.error)}</Alert> : null}
      {canEdit ? (
        <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}>
          <TextField label={t("files.newFolder")} value={name} onChange={(e) => setName(e.target.value)} />
          <Button type="submit" size="sm" disabled={!name.trim() || create.isPending}>{t("files.addFolder")}</Button>
          {create.error ? <Alert tone="danger">{errorMessage(t, create.error)}</Alert> : null}
        </form>
      ) : null}
    </Card>
  );
}

function UploadForm({ caseId, folders, defaultFolder }: { caseId: string; folders: FolderInfo[]; defaultFolder: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [tags, setTags] = useState("");
  const [folder, setFolder] = useState(defaultFolder);
  const [inputKey, setInputKey] = useState(0);
  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.append("file", file);
      form.append("title", title);
      form.append("tags", tags);
      if (folder) form.append("folder", folder);
      return api.upload<CaseDocumentInfo>(`/cases/${caseId}/documents/`, form);
    },
    onSuccess: () => {
      setFile(null); setTitle(""); setTags(""); setInputKey((k) => k + 1);
      void qc.invalidateQueries({ queryKey: ["case", caseId] });
    },
  });
  return (
    <Card title={t("files.upload")}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); if (file) upload.mutate(); }}>
        <label className="grid gap-1 text-sm sm:col-span-2">
          <span className="font-semibold">{t("files.chooseFile")}</span>
          <input key={inputKey} type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <span className="text-xs text-fg-muted">{t("files.allowed")}</span>
        </label>
        <TextField label={t("files.docTitle")} lang="mr" value={title} onChange={(e) => setTitle(e.target.value)} />
        <TextField label={t("files.tags")} value={tags} onChange={(e) => setTags(e.target.value)} />
        <SelectField label={t("files.folder")} value={folder} onChange={(e) => setFolder(e.target.value)}
          options={[{ value: "", label: t("files.noFolder") }, ...folders.map((f) => ({ value: f.public_id, label: f.name }))]} />
        <div className="flex items-end"><Button type="submit" disabled={!file || upload.isPending}>{upload.isPending ? t("common.pleaseWait") : t("files.uploadButton")}</Button></div>
        {upload.error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, upload.error)}</Alert></div> : null}
      </form>
    </Card>
  );
}

function toolsLink(v: DocVersion, title: string, tool?: string): string {
  const q = new URLSearchParams({ version: v.public_id, name: `${title} · v${v.number}`, mime: v.mime, ...(tool ? { tool } : {}) });
  return `/app/tools?${q.toString()}`;
}

function DocumentPanel({ docId, folders, canUpload }: { docId: string; folders: FolderInfo[]; canUpload: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [preview, setPreview] = useState<{ version: DocVersion; url?: string; text?: string } | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState("");
  const doc = useQuery({ queryKey: ["document", docId], queryFn: () => api.get<CaseDocumentInfo>(`/documents/${docId}/`) });
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["document", docId] }); void qc.invalidateQueries({ queryKey: ["case"] }); };
  const open = useMutation({
    mutationFn: async ({ v, mode }: { v: DocVersion; mode: "preview" | "download" }) => {
      if (mode === "preview" && !v.previewable) {
        const r = await api.get<{ text: string }>(`/document-versions/${v.public_id}/text/`);
        return { v, mode, text: r.text };
      }
      const link = await api.get<SignedLink>(`/document-versions/${v.public_id}/link/?inline=${mode === "preview"}`);
      return { v, mode, url: link.url };
    },
    onSuccess: (r) => {
      if (r.mode === "download" && r.url) { window.location.assign(r.url); return; }
      setPreview({ version: r.v, ...(r.url ? { url: r.url } : {}), ...(r.text !== undefined ? { text: r.text } : {}) });
    },
  });
  const newVersion = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.append("file", file);
      form.append("note", note);
      return api.upload(`/documents/${docId}/versions/`, form);
    },
    onSuccess: () => { setFile(null); setNote(""); refresh(); },
  });
  const move = useMutation({ mutationFn: (folder: string) => api.patch(`/documents/${docId}/`, { folder: folder || null }), onSuccess: refresh });
  const archive = useMutation({ mutationFn: (archived: boolean) => api.post(`/documents/${docId}/archive/`, { archived }), onSuccess: refresh });

  if (doc.isPending) return <LoadingState label={t("common.loading")} />;
  if (doc.isError) return <Alert tone="danger">{errorMessage(t, doc.error)}</Alert>;
  const d = doc.data;
  const canArchive = Boolean(d.can_archive);
  return (
    <div className="mt-3 space-y-3 rounded-md border border-border bg-surface-muted p-3 text-sm">
      <ol className="divide-y divide-border">
        {(d.versions ?? []).map((v) => (
          <li key={v.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span>v{v.number} · {v.original_name} · {formatSize(v.size)} · {v.uploaded_by_name} · {formatDate(v.created_at)}{v.note ? ` · ${v.note}` : ""}</span>
            <span className="flex gap-1">
              <Button size="sm" variant="secondary" disabled={open.isPending || (!v.previewable && !v.has_text)} onClick={() => open.mutate({ v, mode: "preview" })}>{t("files.preview")}</Button>
              <Button size="sm" variant="secondary" disabled={open.isPending} onClick={() => open.mutate({ v, mode: "download" })}>{t("files.download")}</Button>
              {!v.has_text && v.mime !== "application/vnd.openxmlformats-officedocument.wordprocessingml.document" ? (
                <Link className="rounded-md border border-border px-2 py-1 text-xs font-semibold text-primary" to={toolsLink(v, d.title, "ocr")}>{t("tools.makeSearchable")}</Link>
              ) : null}
              <Link className="rounded-md border border-border px-2 py-1 text-xs" to={toolsLink(v, d.title)}>{t("tools.openInTools")}</Link>
            </span>
          </li>
        ))}
      </ol>
      {open.error ? <Alert tone="danger">{errorMessage(t, open.error)}</Alert> : null}
      {preview ? (
        <div className="space-y-2">
          <div className="flex items-center justify-between"><strong>{t("files.previewOf", { n: preview.version.number })}</strong><Button size="sm" variant="ghost" onClick={() => setPreview(null)}>{t("common.close")}</Button></div>
          {preview.url && preview.version.mime === "application/pdf" ? <iframe title={t("files.previewOf", { n: preview.version.number })} src={preview.url} className="h-[70vh] w-full rounded border border-border bg-white" /> : null}
          {preview.url && preview.version.mime.startsWith("image/") ? <img src={preview.url} alt={d.title} className="max-h-[70vh] rounded border border-border" /> : null}
          {preview.text !== undefined ? <pre lang="mr" className="max-h-[60vh] overflow-auto whitespace-pre-wrap rounded border border-border bg-surface p-3 font-sans">{preview.text || t("files.noText")}</pre> : null}
          {preview.text !== undefined ? <p className="text-xs text-fg-muted">{t("files.textPreviewNote")}</p> : null}
        </div>
      ) : null}
      {canUpload && !d.archived_at ? (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (file) newVersion.mutate(); }}>
          <label className="grid gap-1"><span>{t("files.newVersion")}</span><input type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></label>
          <TextField label={t("files.versionNote")} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button type="submit" size="sm" disabled={!file || newVersion.isPending}>{t("files.uploadVersion")}</Button>
        </form>
      ) : null}
      {newVersion.error ? <Alert tone="danger">{errorMessage(t, newVersion.error)}</Alert> : null}
      <div className="flex flex-wrap items-end gap-2">
        {canUpload ? (
          <SelectField label={t("files.moveTo")} value={d.folder?.public_id ?? ""} onChange={(e) => move.mutate(e.target.value)}
            options={[{ value: "", label: t("files.noFolder") }, ...folders.map((f) => ({ value: f.public_id, label: f.name }))]} />
        ) : null}
        {canArchive ? (
          <Button size="sm" variant="ghost" disabled={archive.isPending} onClick={() => archive.mutate(!d.archived_at)}>{d.archived_at ? t("files.restore") : t("files.archive")}</Button>
        ) : null}
      </div>
      <p className="text-xs text-fg-muted">{t("files.keptNote")}</p>
    </div>
  );
}
