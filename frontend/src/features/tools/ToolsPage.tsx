import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import { TOOLS, type CaseListItem, type Paginated, type SignedLink, type ToolCapabilities, type ToolJob, type ToolName } from "../../lib/types";
import { formatSize } from "../files/fileUtils";

const PDF = ".pdf,application/pdf";
const IMAGES = ".jpg,.jpeg,.png,image/jpeg,image/png";
const DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const ACCEPT: Record<ToolName, string> = {
  images_to_pdf: IMAGES, merge: PDF, split: PDF, extract: PDF, reorder: PDF, rotate: PDF, compress: PDF,
  ocr: `${PDF},${IMAGES}`, extract_text: PDF, pdf_to_word: PDF, word_to_pdf: `.docx,${DOCX_MIME}`,
};
const INPUT_MIMES: Record<ToolName, string[]> = {
  images_to_pdf: ["image/jpeg", "image/png"], ocr: ["application/pdf", "image/jpeg", "image/png"], word_to_pdf: [DOCX_MIME],
  merge: ["application/pdf"], split: ["application/pdf"], extract: ["application/pdf"], reorder: ["application/pdf"],
  rotate: ["application/pdf"], compress: ["application/pdf"], extract_text: ["application/pdf"], pdf_to_word: ["application/pdf"],
};
const MULTI: ToolName[] = ["images_to_pdf", "merge"];
const OCR_LANGS = ["mar", "hin", "eng"] as const;

export function ToolsPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const fromUrl = TOOLS.includes(params.get("tool") as ToolName) ? (params.get("tool") as ToolName) : null;
  const caseVersion = params.get("version") ? { id: params.get("version")!, name: params.get("name") ?? "", mime: params.get("mime") ?? "" } : null;
  const [tool, setTool] = useState<ToolName>(fromUrl ?? (caseVersion?.mime === DOCX_MIME ? "word_to_pdf" : "merge"));
  const caps = useQuery({ queryKey: ["tool-capabilities"], queryFn: () => api.get<ToolCapabilities>("/tools/capabilities/") });

  return (
    <div className="space-y-4">
      <PageHeader title={t("tools.title")} description={t("tools.description")} />
      <Alert>{t("tools.originalsKept")}</Alert>
      {caps.data && !caps.data.ocr.available ? <Alert tone="warning">{t("tools.ocrUnavailable")}</Alert> : null}
      <div role="group" aria-label={t("tools.chooseTool")} className="grid gap-2 sm:grid-cols-3 lg:grid-cols-4">
        {TOOLS.map((name) => (
          <button key={name} type="button" aria-pressed={tool === name} onClick={() => setTool(name)}
            className={`rounded-md border p-3 text-left text-sm ${tool === name ? "border-primary bg-primary/10" : "border-border bg-surface hover:bg-surface-muted"}`}>
            <span className="block font-semibold">{t(`tools.names.${name}`)}</span>
            <span className="block text-xs text-fg-muted">{t(`tools.hints.${name}`)}</span>
          </button>
        ))}
      </div>
      <ToolForm key={tool} tool={tool} caps={caps.data} caseVersion={caseVersion && INPUT_MIMES[tool].includes(caseVersion.mime) ? caseVersion : null}
        onClearVersion={() => setParams({})} />
      <JobsList />
    </div>
  );
}

function ToolForm({ tool, caps, caseVersion, onClearVersion }: {
  tool: ToolName; caps: ToolCapabilities | undefined; caseVersion: { id: string; name: string } | null; onClearVersion: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [files, setFiles] = useState<File[]>([]);
  const [inputKey, setInputKey] = useState(0);
  const [pages, setPages] = useState("");
  const [order, setOrder] = useState("");
  const [splitMode, setSplitMode] = useState("each");
  const [angle, setAngle] = useState("90");
  const [level, setLevel] = useState("light");
  const [pageSize, setPageSize] = useState("A4");
  const [langs, setLangs] = useState<string[]>(["mar", "eng"]);
  const multi = MULTI.includes(tool);

  const params = (): Record<string, unknown> => {
    switch (tool) {
      case "split": return { mode: splitMode, pages };
      case "extract": return { pages };
      case "rotate": return { pages, angle: Number(angle) };
      case "reorder": return { order };
      case "compress": return { level };
      case "images_to_pdf": return { page_size: pageSize };
      case "ocr": return { languages: langs };
      default: return {};
    }
  };
  const start = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("tool", tool);
      form.append("params", JSON.stringify(params()));
      files.forEach((f) => form.append("files", f));
      if (caseVersion) form.append("versions", caseVersion.id);
      return api.upload<ToolJob>("/tools/jobs/", form);
    },
    onSuccess: () => { setFiles([]); setInputKey((k) => k + 1); void qc.invalidateQueries({ queryKey: ["tool-jobs"] }); },
  });
  const move = (i: number, d: -1 | 1) => setFiles((fs) => {
    const next = [...fs];
    const [item] = next.splice(i, 1);
    next.splice(i + d, 0, item!);
    return next;
  });
  const count = files.length + (caseVersion ? 1 : 0);
  const ready = count > 0 && (multi || count === 1) && (tool !== "merge" || count >= 2) && (tool !== "ocr" || langs.length > 0);

  return (
    <Card title={t(`tools.names.${tool}`)}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (ready) start.mutate(); }}>
        {caseVersion ? (
          <p className="text-sm">
            {t("tools.fromCaseFiles", { name: caseVersion.name })}{" "}
            <Button size="sm" variant="ghost" onClick={onClearVersion}>{t("tools.useUploadInstead")}</Button>
          </p>
        ) : null}
        {!caseVersion || multi ? (
          <label className="grid gap-1 text-sm">
            <span className="font-semibold">{multi ? t("tools.chooseFiles") : t("files.chooseFile")}</span>
            <input key={inputKey} type="file" multiple={multi} accept={ACCEPT[tool]}
              onChange={(e) => setFiles((prev) => (multi ? [...prev, ...Array.from(e.target.files ?? [])] : Array.from(e.target.files ?? []).slice(0, 1)))} />
            <span className="text-xs text-fg-muted">
              {t(`tools.accepts.${tool}`)} {caps ? t("tools.limits", { mb: caps.limits.max_file_mb, files: caps.limits.max_files, pages: caps.limits.max_pages }) : ""}
            </span>
          </label>
        ) : null}
        {multi && files.length ? (
          <ol className="divide-y divide-border rounded border border-border text-sm" aria-label={t("tools.fileOrder")}>
            {files.map((f, i) => (
              <li key={`${f.name}-${i}`} className="flex items-center justify-between gap-2 px-2 py-1">
                <span>{i + 1}. {f.name} · {formatSize(f.size)}</span>
                <span className="flex gap-1">
                  <Button size="sm" variant="ghost" aria-label={t("tools.moveUp", { name: f.name })} disabled={i === 0} onClick={() => move(i, -1)}>↑</Button>
                  <Button size="sm" variant="ghost" aria-label={t("tools.moveDown", { name: f.name })} disabled={i === files.length - 1} onClick={() => move(i, 1)}>↓</Button>
                  <Button size="sm" variant="ghost" aria-label={t("tools.removeFile", { name: f.name })} onClick={() => setFiles((fs) => fs.filter((_, j) => j !== i))}>✕</Button>
                </span>
              </li>
            ))}
          </ol>
        ) : null}

        <div className="grid gap-3 sm:grid-cols-3">
          {tool === "split" ? (
            <>
              <SelectField label={t("tools.splitMode")} value={splitMode} onChange={(e) => setSplitMode(e.target.value)}
                options={[{ value: "each", label: t("tools.splitEach") }, { value: "ranges", label: t("tools.splitRanges") }]} />
              {splitMode === "ranges" ? <TextField label={t("tools.ranges")} placeholder="1-3; 4-6" value={pages} onChange={(e) => setPages(e.target.value)} /> : null}
            </>
          ) : null}
          {tool === "extract" ? <TextField label={t("tools.pagesToKeep")} placeholder="1-3, 5" value={pages} onChange={(e) => setPages(e.target.value)} /> : null}
          {tool === "rotate" ? (
            <>
              <TextField label={t("tools.pagesToRotate")} placeholder={t("tools.allPages")} value={pages} onChange={(e) => setPages(e.target.value)} />
              <SelectField label={t("tools.angle")} value={angle} onChange={(e) => setAngle(e.target.value)}
                options={[{ value: "90", label: t("tools.angles.90") }, { value: "180", label: t("tools.angles.180") }, { value: "270", label: t("tools.angles.270") }]} />
            </>
          ) : null}
          {tool === "reorder" ? <TextField label={t("tools.newOrder")} placeholder="3, 1, 2" value={order} onChange={(e) => setOrder(e.target.value)} /> : null}
          {tool === "compress" ? (
            <SelectField label={t("tools.level")} value={level} onChange={(e) => setLevel(e.target.value)}
              options={[{ value: "light", label: t("tools.levels.light") }, { value: "strong", label: t("tools.levels.strong") }]} />
          ) : null}
          {tool === "images_to_pdf" ? (
            <SelectField label={t("tools.pageSize")} value={pageSize} onChange={(e) => setPageSize(e.target.value)}
              options={[{ value: "A4", label: "A4" }, { value: "original", label: t("tools.originalSize") }]} />
          ) : null}
        </div>
        {tool === "ocr" ? (
          <fieldset className="text-sm">
            <legend className="font-semibold">{t("tools.ocrLanguages")}</legend>
            <div className="mt-1 flex flex-wrap gap-4">
              {OCR_LANGS.map((l) => (
                <label key={l} className="flex items-center gap-2">
                  <input type="checkbox" checked={langs.includes(l)} disabled={caps ? !caps.ocr.languages.includes(l) : false}
                    onChange={(e) => setLangs((prev) => (e.target.checked ? [...prev, l] : prev.filter((x) => x !== l)))} />
                  {t(`tools.langs.${l}`)}
                </label>
              ))}
            </div>
            <p className="mt-1 text-xs text-fg-muted">{t("tools.ocrHint", { pages: caps?.limits.ocr_max_pages ?? 100 })}</p>
          </fieldset>
        ) : null}
        {(tool === "pdf_to_word" || tool === "word_to_pdf") && caps?.word_conversion === "builtin" ? <Alert tone="warning">{t("tools.builtinConversion")}</Alert> : null}
        {start.error ? <Alert tone="danger">{errorMessage(t, start.error)}</Alert> : null}
        {start.isSuccess ? <Alert tone="success">{t("tools.started")}</Alert> : null}
        <Button type="submit" disabled={!ready || start.isPending}>{t("tools.start")}</Button>
      </form>
    </Card>
  );
}

function JobsList() {
  const { t } = useTranslation();
  const jobs = useQuery({
    queryKey: ["tool-jobs"],
    queryFn: () => api.get<ToolJob[]>("/tools/jobs/"),
    refetchInterval: (q) => (q.state.data?.some((j) => j.status === "queued" || j.status === "running") ? 1500 : false),
  });
  return (
    <Card title={t("tools.myJobs")}>
      {jobs.isPending ? <LoadingState label={t("common.loading")} /> : jobs.isError ? (
        <ErrorState message={errorMessage(t, jobs.error)} onRetry={() => void jobs.refetch()} retryLabel={t("common.retry")} />
      ) : jobs.data.length === 0 ? <EmptyState title={t("tools.noJobs")} /> : (
        <ul className="divide-y divide-border">
          {jobs.data.map((job) => <JobRow key={job.public_id} job={job} />)}
        </ul>
      )}
    </Card>
  );
}

const STATUS_TONE = { queued: "info", running: "info", done: "success", failed: "danger" } as const;

function JobRow({ job }: { job: ToolJob }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [saving, setSaving] = useState(false);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["tool-jobs"] });
  const download = useMutation({
    mutationFn: () => api.get<SignedLink>(`/tools/jobs/${job.public_id}/link/`),
    onSuccess: (link) => window.location.assign(link.url),
  });
  const remove = useMutation({ mutationFn: () => api.delete(`/tools/jobs/${job.public_id}/`), onSuccess: refresh });
  const save = useMutation({
    mutationFn: (body: Record<string, string>) => api.post<{ target: string; case?: string }>(`/tools/jobs/${job.public_id}/save/`, body),
    onSuccess: () => setSaving(false),
  });
  const active = job.status === "queued" || job.status === "running";
  const savable = job.result_mime === "application/pdf" || job.result_mime === "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  const label = `${t(`tools.names.${job.tool}`)}: ${job.inputs.map((i) => i.document ? `${i.document.title} v${i.version}` : i.name).join(", ")}`;

  return (
    <li className="space-y-2 py-3 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span><strong>{label}</strong> <span className="text-fg-muted">· {formatDate(job.created_at)}</span></span>
        <Badge tone={STATUS_TONE[job.status]}>{t(`tools.status.${job.status}`)}</Badge>
      </div>
      {active ? (
        <div className="h-2 w-full overflow-hidden rounded bg-surface-muted" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}>
          <div className="h-full bg-primary transition-all" style={{ width: `${Math.max(job.progress, 3)}%` }} />
        </div>
      ) : null}
      {job.status === "failed" ? <Alert tone="danger">{t(`tools.errors.${job.error_code}`, { defaultValue: job.error_message, ...job.params })}</Alert> : null}
      {job.status === "done" ? (
        <>
          <p className="text-fg-muted">
            {job.result_name} · {formatSize(job.result_size)}{job.result_pages ? ` · ${t("tools.pages", { count: job.result_pages })}` : ""}
          </p>
          {job.warnings.map((w) => (
            <Alert key={w.code} tone={w.code === "confidence" || w.code === "compressed" || w.code === "had_text" ? "info" : "warning"}>
              {t(`tools.warnings.${w.code}`, { ...w.params, before: w.params.before ? formatSize(Number(w.params.before)) : "", after: w.params.after ? formatSize(Number(w.params.after)) : "" })}
            </Alert>
          ))}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" disabled={download.isPending} onClick={() => download.mutate()}>{t("files.download")}</Button>
            {savable ? <Button size="sm" variant="secondary" onClick={() => setSaving(!saving)}>{t("tools.save")}</Button> : null}
            <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => { if (window.confirm(t("tools.deleteConfirm"))) remove.mutate(); }}>{t("tools.delete")}</Button>
          </div>
          {saving ? <SaveForm job={job} pending={save.isPending} onSave={(body) => save.mutate(body)} /> : null}
          {save.isSuccess ? (
            <Alert tone="success">
              {save.data.target === "downloads" ? <>{t("tools.savedToDownloads")} <Link className="underline" to="/app/downloads">{t("nav.downloads")}</Link></>
                : <>{t("tools.savedToCase")} <Link className="underline" to={`/app/cases/${save.data.case}/files`}>{t("files.title")}</Link></>}
            </Alert>
          ) : null}
          {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
        </>
      ) : null}
      {job.status === "failed" ? <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => remove.mutate()}>{t("tools.delete")}</Button> : null}
      {download.error ? <Alert tone="danger">{errorMessage(t, download.error)}</Alert> : null}
    </li>
  );
}

function SaveForm({ job, pending, onSave }: { job: ToolJob; pending: boolean; onSave: (body: Record<string, string>) => void }) {
  const { t } = useTranslation();
  const [target, setTarget] = useState(job.can_save_version ? "version" : job.case ? "case" : "downloads");
  const [caseId, setCaseId] = useState(job.case?.public_id ?? "");
  const [title, setTitle] = useState(job.result_name.replace(/\.[a-z]+$/i, ""));
  const cases = useQuery({ queryKey: ["cases", "for-tools"], queryFn: () => api.get<Paginated<CaseListItem>>("/cases/"), enabled: target === "case" });
  const source = job.inputs[0]?.document;
  return (
    <form className="grid gap-3 rounded-md border border-border p-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); onSave({ target, case: caseId, title }); }}>
      <SelectField label={t("tools.saveWhere")} value={target} onChange={(e) => setTarget(e.target.value)} options={[
        ...(job.can_save_version && source ? [{ value: "version", label: t("tools.asNewVersion", { title: source.title }) }] : []),
        { value: "case", label: t("tools.asNewDocument") },
        { value: "downloads", label: t("nav.downloads") },
      ]} />
      {target === "case" ? (
        <SelectField label={t("dictation.case")} value={caseId} onChange={(e) => setCaseId(e.target.value)}
          options={[{ value: "", label: cases.isPending ? t("common.loading") : t("dictation.chooseCase") },
            ...(job.case && !cases.data?.results.some((c) => c.public_id === job.case?.public_id) ? [{ value: job.case.public_id, label: job.case.title }] : []),
            ...(cases.data?.results ?? []).map((c) => ({ value: c.public_id, label: c.title }))]} />
      ) : null}
      {target !== "version" ? <TextField label={t("files.docTitle")} lang="mr" value={title} onChange={(e) => setTitle(e.target.value)} /> : null}
      <div className="flex items-end"><Button type="submit" size="sm" disabled={pending || (target === "case" && !caseId)}>{t("common.save")}</Button></div>
      <p className="text-xs text-fg-muted sm:col-span-3">{t("tools.saveNote")}</p>
    </form>
  );
}
