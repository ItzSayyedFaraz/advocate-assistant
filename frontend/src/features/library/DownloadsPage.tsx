import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { DownloadInfo, LetterheadInfo, SignedLink } from "../../lib/types";
import { ACCEPT, formatSize } from "../files/fileUtils";

const KINDS = ["letterhead", "vakalatnama", "format", "export", "other"] as const;

export function DownloadsPage() {
  const { t } = useTranslation();
  return (
    <div className="space-y-6">
      <PageHeader title={t("downloads.title")} description={t("downloads.description")} />
      <LetterheadCard />
      <Files />
    </div>
  );
}

function LetterheadCard() {
  const { t } = useTranslation();
  const current = useQuery({ queryKey: ["letterhead"], queryFn: () => api.get<LetterheadInfo>("/me/letterhead/") });
  return (
    <Card title={t("downloads.letterhead")}>
      <p className="mb-3 text-sm text-fg-muted">{t("downloads.letterheadHint")}</p>
      {current.isPending ? <LoadingState label={t("common.loading")} /> : current.isError ? (
        <ErrorState message={errorMessage(t, current.error)} onRetry={() => void current.refetch()} retryLabel={t("common.retry")} />
      ) : <LetterheadForm initial={current.data} />}
    </Card>
  );
}

function LetterheadForm({ initial }: { initial: LetterheadInfo }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [form, setForm] = useState<LetterheadInfo>(initial);
  const save = useMutation({
    mutationFn: (v: LetterheadInfo) => api.put<LetterheadInfo>("/me/letterhead/", v),
    onSuccess: (v) => { qc.setQueryData(["letterhead"], v); setForm(v); },
  });
  return (
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(form); }}>
      {!form.saved ? <div className="sm:col-span-2"><Alert>{t("downloads.suggested")}</Alert></div> : null}
      {(["heading", "subheading", "address", "contact"] as const).map((k) => (
        <TextField key={k} label={t(`downloads.lh.${k}`)} lang="mr" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
      ))}
      <div className="rounded border border-border bg-white p-3 text-center text-black sm:col-span-2" aria-label={t("downloads.previewLabel")}>
        <p className="text-lg font-bold">{form.heading}</p>
        {[form.subheading, form.address, form.contact].filter(Boolean).map((x) => <p key={x} className="text-sm">{x}</p>)}
      </div>
      {save.error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, save.error)}</Alert></div> : null}
      {save.isSuccess ? <div className="sm:col-span-2"><Alert tone="success">{t("common.saved")}</Alert></div> : null}
      <div><Button type="submit" disabled={save.isPending}>{t("common.save")}</Button></div>
    </form>
  );
}

function Files() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const items = useQuery({ queryKey: ["downloads"], queryFn: () => api.get<DownloadInfo[]>("/downloads/") });
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState<string>("format");
  const [inputKey, setInputKey] = useState(0);
  const upload = useMutation({
    mutationFn: () => {
      const form = new FormData();
      if (file) form.append("file", file);
      form.append("title", title);
      form.append("kind", kind);
      return api.upload("/downloads/", form);
    },
    onSuccess: () => { setFile(null); setTitle(""); setInputKey((k) => k + 1); void qc.invalidateQueries({ queryKey: ["downloads"] }); },
  });
  const download = useMutation({
    mutationFn: (id: string) => api.get<SignedLink>(`/downloads/${id}/link/`),
    onSuccess: (link) => window.location.assign(link.url),
  });
  const remove = useMutation({
    mutationFn: (id: string) => api.delete(`/downloads/${id}/`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["downloads"] }),
  });
  return (
    <Card title={t("downloads.files")}>
      <form className="mb-4 grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); if (file) upload.mutate(); }}>
        <label className="grid gap-1 text-sm sm:col-span-3">
          <span className="font-semibold">{t("files.chooseFile")}</span>
          <input key={inputKey} type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <span className="text-xs text-fg-muted">{t("files.allowed")}</span>
        </label>
        <TextField label={t("files.docTitle")} lang="mr" value={title} onChange={(e) => setTitle(e.target.value)} />
        <SelectField label={t("downloads.kind")} value={kind} onChange={(e) => setKind(e.target.value)} options={KINDS.map((k) => ({ value: k, label: t(`downloads.kinds.${k}`) }))} />
        <div className="flex items-end"><Button type="submit" disabled={!file || upload.isPending}>{t("files.uploadButton")}</Button></div>
        {upload.error ? <div className="sm:col-span-3"><Alert tone="danger">{errorMessage(t, upload.error)}</Alert></div> : null}
      </form>
      {items.isPending ? <LoadingState label={t("common.loading")} /> : items.isError ? (
        <ErrorState message={errorMessage(t, items.error)} onRetry={() => void items.refetch()} retryLabel={t("common.retry")} />
      ) : items.data.length === 0 ? <EmptyState title={t("downloads.empty")} /> : (
        <ul className="divide-y divide-border text-sm">
          {items.data.map((d) => (
            <li key={d.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span><strong>{d.title}</strong> <Badge>{t(`downloads.kinds.${d.kind}`)}</Badge> <span className="text-fg-muted">{formatSize(d.size)} · {formatDate(d.created_at)}</span></span>
              <span className="flex gap-1">
                <Button size="sm" variant="secondary" disabled={download.isPending} onClick={() => download.mutate(d.public_id)}>{t("files.download")}</Button>
                <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => { if (window.confirm(t("downloads.deleteConfirm"))) remove.mutate(d.public_id); }}>{t("downloads.delete")}</Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {download.error ? <Alert tone="danger">{errorMessage(t, download.error)}</Alert> : null}
    </Card>
  );
}
