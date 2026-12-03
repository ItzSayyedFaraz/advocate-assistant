import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EditorContent, useEditor, type Editor, type JSONContent } from "@tiptap/react";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import TextAlign from "@tiptap/extension-text-align";
import StarterKit from "@tiptap/starter-kit";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { API_BASE, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import { TEMPLATE_CATEGORIES, type DiffRow, type DraftDetail, type MyCopyDoc, type RichDoc } from "../../lib/types";
import { DictationPanel } from "../dictation/DictationPanel";
import { langForDraft, textToParagraphs } from "../dictation/speech";
import { DiffView } from "../documents/DocParts";
import { PhoneticTyping, setPhoneticEnabled, type Conversion } from "../phonetic/extension";
import { PhoneticBar } from "../phonetic/PhoneticBar";
import { BlockId } from "./extensions";
import { FindReplace } from "./FindReplace";
import { PageSetupPanel } from "./PageSetupPanel";
import { Toolbar } from "./Toolbar";

const AUTOSAVE_MS = 3000;
const PLACEHOLDER = /\{\{\s*([a-z_]+)\s*\}\}/g;

function time(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return `${formatDate(d)} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

type Panel = null | "find" | "setup" | "versions" | "template" | "dictate";

export function DraftEditorPage() {
  const { draftId = "" } = useParams();
  const { t } = useTranslation();
  const qc = useQueryClient();
  const draft = useQuery({ queryKey: ["draft", draftId], queryFn: () => api.get<DraftDetail>(`/drafts/${draftId}/`) });
  const mine = useQuery({
    queryKey: ["draft", draftId, "my-copy"],
    queryFn: () => api.post<MyCopyDoc>(`/drafts/${draftId}/my-copy/`, {}),
    enabled: draft.isSuccess,
    staleTime: Infinity,
  });

  if (draft.isPending || (draft.isSuccess && mine.isPending)) return <LoadingState label={t("common.loading")} />;
  if (draft.isError) return <ErrorState message={errorMessage(t, draft.error)} onRetry={() => void draft.refetch()} retryLabel={t("common.retry")} />;
  if (mine.isError) return <ErrorState message={errorMessage(t, mine.error)} onRetry={() => void mine.refetch()} retryLabel={t("common.retry")} />;
  if (!mine.data) return null;
  return <EditorScreen draft={draft.data} copy={mine.data} reload={() => {
    void qc.invalidateQueries({ queryKey: ["draft", draftId] });
  }} />;
}

function EditorScreen({ draft, copy, reload }: { draft: DraftDetail; copy: MyCopyDoc; reload: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const editable = copy.status === "open";
  const [panel, setPanel] = useState<Panel>(null);
  const [dirty, setDirty] = useState(false);
  const [autosavedAt, setAutosavedAt] = useState<string | null>(null);
  const [showRestore, setShowRestore] = useState(Boolean(copy.autosave_doc));
  const [message, setMessage] = useState("");
  const [note, setNote] = useState("");
  const [placeholdersLeft, setPlaceholdersLeft] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const timer = useRef<number | null>(null);
  const [phonetic, setPhonetic] = useState(false);
  const [conversion, setConversion] = useState<Conversion | null>(null);
  const setup = draft.page_setup;

  const extensions = useMemo(() => [
    StarterKit.configure({ link: false }),
    TextAlign.configure({ types: ["heading", "paragraph"] }),
    Table.configure({ resizable: false }), TableRow, TableHeader, TableCell,
    BlockId,
    PhoneticTyping.configure({ onConvert: setConversion }),
  ], []);

  const scanPlaceholders = useCallback((ed: Editor) => {
    const found = new Set<string>();
    for (const m of ed.getText().matchAll(PLACEHOLDER)) found.add(m[1] ?? "");
    setPlaceholdersLeft([...found].filter(Boolean));
  }, []);

  const autosave = useMutation({
    mutationFn: (doc: JSONContent) => api.post<{ autosaved_at: string }>(`/copies/${copy.copy}/doc/`, { doc, autosave: true }),
    onSuccess: (r) => { setAutosavedAt(r.autosaved_at); setDirty(false); },
  });

  const editor = useEditor({
    extensions,
    content: copy.doc as JSONContent,
    editable,
    editorProps: { attributes: { class: "legal-editor", lang: draft.language, "aria-label": t("editor.area"), role: "textbox", "aria-multiline": "true" } },
    onCreate: ({ editor: ed }) => scanPlaceholders(ed),
    onUpdate: ({ editor: ed }) => {
      setDirty(true);
      scanPlaceholders(ed);
      if (timer.current) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => autosave.mutate(ed.getJSON()), AUTOSAVE_MS);
    },
  });
  useEffect(() => () => { if (timer.current) window.clearTimeout(timer.current); }, []);

  const refreshAll = () => {
    reload();
    void qc.invalidateQueries({ queryKey: ["draft", draft.public_id, "my-copy"] });
  };
  const saveVersion = useMutation({
    mutationFn: () => api.post(`/copies/${copy.copy}/doc/`, { doc: editor?.getJSON(), message }),
    onSuccess: () => { setMessage(""); setDirty(false); setNotice(t("editor.versionSaved")); refreshAll(); },
  });
  const publish = useMutation({
    mutationFn: () => api.post(`/copies/${copy.copy}/publish/`, { message }),
    onSuccess: () => { setNotice(t("editor.published")); refreshAll(); },
  });
  const submit = useMutation({
    mutationFn: () => api.post<{ public_id: string }>(`/copies/${copy.copy}/submit/`, { note }),
    onSuccess: () => { setNote(""); refreshAll(); },
  });
  const fill = useMutation({
    mutationFn: () => api.post<{ doc: RichDoc; missing_placeholders: string[] }>(`/drafts/${draft.public_id}/fill/`, { doc: editor?.getJSON() }),
    onSuccess: (r) => {
      editor?.commands.setContent(r.doc as JSONContent, { emitUpdate: true });
      setNotice(r.missing_placeholders.length ? t("editor.filledWithGaps", { names: r.missing_placeholders.join(", ") }) : t("editor.filled"));
    },
  });
  const presetBlocks = useMutation({
    mutationFn: () => api.get<{ blocks: Record<string, string>; missing_placeholders: string[] }>(`/drafts/${draft.public_id}/preset-blocks/`),
  });
  const insertBlock = (name: string) => {
    const text = presetBlocks.data?.blocks[name];
    if (!text || !editor) return;
    const paragraphs = text.split("\n").map((line) => ({ type: "paragraph", content: line ? [{ type: "text", text: line }] : [] }));
    editor.chain().focus().insertContent(paragraphs).run();
  };
  const toDownloads = useMutation({
    mutationFn: (fmt: "pdf" | "docx") => api.post(`/drafts/${draft.public_id}/save-to-downloads/`, { fmt }),
    onSuccess: () => setNotice(t("editor.savedToDownloads")),
  });

  if (!editor) return <LoadingState label={t("common.loading")} />;
  const exportUrl = (fmt: "pdf" | "docx", source = "official", inline = false) =>
    `${API_BASE}/drafts/${draft.public_id}/export/?fmt=${fmt}&source=${source}${inline ? "&inline=true" : ""}`;
  const paperWidth = setup.paper === "Legal" ? 216 : 210;

  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to={`/app/cases/${draft.case.public_id}`}>← {draft.case.title}</Link></p>
      <PageHeader title={draft.title} description={t("editor.description")} />
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge>{t(`languages.${draft.language}`, { defaultValue: draft.language })}</Badge>
        {draft.template ? <Badge tone={draft.template.approval_status === "unverified" ? "warning" : "success"}>{draft.template.title} · {t(`library.status.${draft.template.approval_status}`)}</Badge> : null}
        {draft.preset ? <Badge tone={draft.preset.approval_status === "unverified" ? "warning" : "success"}>{t("editor.preset")}: {t(`library.status.${draft.preset.approval_status}`)}</Badge> : null}
        <span aria-live="polite" className="text-fg-muted">
          {!editable ? t("editor.readOnly") : autosave.isPending ? t("editor.autosaving") : dirty ? t("editor.unsaved") : autosavedAt ? t("editor.autosavedAt", { time: time(autosavedAt) }) : t("editor.upToDate")}
        </span>
      </div>
      {draft.template?.approval_status === "unverified" ? <Alert tone="warning">{t("library.unverifiedTemplateNote")}</Alert> : null}
      {showRestore && copy.autosave_doc && editable ? (
        <Alert tone="warning">
          {t("editor.restorePrompt", { time: time(copy.autosaved_at) })}{" "}
          <Button size="sm" variant="secondary" onClick={() => { editor.commands.setContent(copy.autosave_doc as JSONContent); setShowRestore(false); setDirty(true); }}>{t("editor.restore")}</Button>{" "}
          <Button size="sm" variant="ghost" onClick={() => setShowRestore(false)}>{t("editor.discard")}</Button>
        </Alert>
      ) : null}
      {copy.is_behind && editable ? <Alert tone="warning">{t("editor.behind")} <Link className="text-primary underline" to={`/app/copies/${copy.copy}`}>{t("editor.updateCopyLink")}</Link></Alert> : null}
      {copy.open_review ? <Alert>{t("editor.inReview")} <Link className="text-primary underline" to={`/app/reviews/${copy.open_review}`}>{t("approvals.viewRequest")}</Link></Alert> : null}
      {placeholdersLeft.length ? <Alert tone="warning">{t("editor.placeholdersLeft", { names: placeholdersLeft.map((p) => `{{${p}}}`).join(", ") })}</Alert> : null}
      {notice ? <Alert tone="success">{notice}</Alert> : null}

      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant={panel === "find" ? "primary" : "secondary"} onClick={() => setPanel(panel === "find" ? null : "find")}>{t("editor.findReplace")}</Button>
        <Button size="sm" variant={panel === "setup" ? "primary" : "secondary"} onClick={() => setPanel(panel === "setup" ? null : "setup")}>{t("editor.pageSetup")}</Button>
        {editable ? <Button size="sm" variant={phonetic ? "primary" : "secondary"} aria-pressed={phonetic} onClick={() => { setPhoneticEnabled(editor, !phonetic); setPhonetic(!phonetic); setConversion(null); editor.commands.focus(); }}>{t("phonetic.toggle")}</Button> : null}
        {editable ? <Button size="sm" variant={panel === "dictate" ? "primary" : "secondary"} onClick={() => setPanel(panel === "dictate" ? null : "dictate")}>🎤 {t("dictation.dictate")}</Button> : null}
        <Button size="sm" variant={panel === "versions" ? "primary" : "secondary"} onClick={() => setPanel(panel === "versions" ? null : "versions")}>{t("editor.versions")}</Button>
        {editable ? <Button size="sm" variant="secondary" disabled={fill.isPending} onClick={() => fill.mutate()}>{t("editor.fillFromCase")}</Button> : null}
        {editable && draft.preset ? <Button size="sm" variant="secondary" disabled={presetBlocks.isPending} onClick={() => presetBlocks.mutate()}>{t("editor.presetBlocks")}</Button> : null}
        <Button size="sm" variant={panel === "template" ? "primary" : "secondary"} onClick={() => setPanel(panel === "template" ? null : "template")}>{t("editor.saveAsTemplate")}</Button>
      </div>
      {fill.error ? <Alert tone="danger">{errorMessage(t, fill.error)}</Alert> : null}
      {presetBlocks.data ? (
        <div className="flex flex-wrap items-center gap-2 rounded-md border border-border p-2 text-sm">
          <span>{t("editor.insertAtCursor")}</span>
          {Object.keys(presetBlocks.data.blocks).map((name) => (
            <Button key={name} size="sm" variant="secondary" onClick={() => insertBlock(name)}>{t(`editor.blocks.${name}`, { defaultValue: name })}</Button>
          ))}
        </div>
      ) : null}
      {panel === "dictate" && editable ? (
        <DictationPanel defaultLang={langForDraft(draft.language)} insertLabel={t("dictation.insertAtCursor")} onClose={() => setPanel(null)}
          onInsert={(text) => { editor.chain().focus().insertContent(textToParagraphs(text)).run(); setNotice(t("dictation.inserted")); }} />
      ) : null}
      {panel === "setup" ? <PageSetupPanel draft={draft} onClose={() => setPanel(null)} /> : null}
      {panel === "versions" ? <Versions draft={draft} /> : null}
      {panel === "template" ? <SaveAsTemplate draftId={draft.public_id} onDone={(msg) => { setNotice(msg); setPanel(null); }} /> : null}

      <div className="overflow-hidden rounded-md border border-border">
        {editable ? <Toolbar editor={editor} /> : null}
        {editable && phonetic ? <PhoneticBar editor={editor} conversion={conversion} onChange={setConversion} /> : null}
        {panel === "find" && editable ? <FindReplace editor={editor} onClose={() => setPanel(null)} /> : null}
        <div className="overflow-x-auto bg-surface-muted p-3 sm:p-6">
          <div className="mx-auto bg-white text-black shadow-sm" style={{
            maxWidth: `${paperWidth * 3.78}px`,
            padding: `${setup.margins.top * 3.78 * 0.6}px ${setup.margins.right * 3.78 * 0.6}px ${setup.margins.bottom * 3.78 * 0.6}px ${setup.margins.left * 3.78 * 0.6}px`,
            fontFamily: `'${setup.font_family}', sans-serif`, fontSize: `${setup.font_size}pt`, lineHeight: setup.line_spacing,
          }}>
            {setup.header ? <p className="mb-4 text-center text-xs text-neutral-500">{setup.header}</p> : null}
            <EditorContent editor={editor} />
            {setup.footer || setup.page_numbers ? <p className="mt-6 flex justify-between text-xs text-neutral-500"><span>{setup.footer}</span>{setup.page_numbers ? <span>{t("editor.pageNumberPreview")}</span> : null}</p> : null}
          </div>
        </div>
      </div>

      {editable ? (
        <Card title={t("editor.saveTitle")}>
          <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (message.trim()) saveVersion.mutate(); }}>
            <TextField label={t("documents.commitMessage")} lang="mr" value={message} onChange={(e) => setMessage(e.target.value)} />
            <Button type="submit" disabled={!message.trim() || saveVersion.isPending}>{t("documents.saveVersion")}</Button>
          </form>
          {saveVersion.error ? <div className="mt-2"><Alert tone="danger">{errorMessage(t, saveVersion.error)}</Alert></div> : null}
          <div className="mt-4 border-t border-border pt-4">
            {draft.can_change_main ? (
              <div className="space-y-2">
                <p className="text-sm text-fg-muted">{t("editor.publishHint")}</p>
                <Button variant="secondary" disabled={dirty || publish.isPending} onClick={() => publish.mutate()}>{t("editor.publish")}</Button>
                {dirty ? <p className="text-xs text-fg-muted">{t("editor.saveFirst")}</p> : null}
                {publish.error ? <Alert tone="danger">{errorMessage(t, publish.error)}</Alert> : null}
              </div>
            ) : (
              <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); submit.mutate(); }}>
                <p className="text-sm text-fg-muted">{t("editor.submitHint")}</p>
                <TextAreaField label={t("documents.submitNote")} value={note} onChange={(e) => setNote(e.target.value)} />
                <Button type="submit" disabled={dirty || submit.isPending}>{t("documents.submit")}</Button>
                {dirty ? <p className="text-xs text-fg-muted">{t("editor.saveFirst")}</p> : null}
                {submit.error ? <Alert tone="danger">{errorMessage(t, submit.error)}</Alert> : null}
              </form>
            )}
          </div>
        </Card>
      ) : null}

      <Card title={t("editor.exportTitle")}>
        <p className="mb-3 text-sm text-fg-muted">{t("editor.exportHint", { message: draft.official.message })}</p>
        <div className="flex flex-wrap gap-2">
          <a className="rounded-md border border-border px-3 py-2 text-sm font-semibold" href={exportUrl("pdf")} download>{t("editor.exportPdf")}</a>
          <a className="rounded-md border border-border px-3 py-2 text-sm font-semibold" href={exportUrl("docx")} download>{t("editor.exportDocx")}</a>
          <a className="rounded-md border border-border px-3 py-2 text-sm font-semibold" href={exportUrl("pdf", "official", true)} target="_blank" rel="noopener noreferrer">{t("editor.print")}</a>
          <a className="rounded-md border border-border px-3 py-2 text-sm" href={exportUrl("pdf", copy.copy)} download>{t("editor.exportMyCopy")}</a>
          <Button size="sm" variant="ghost" disabled={toDownloads.isPending} onClick={() => toDownloads.mutate("pdf")}>{t("editor.toDownloadsPdf")}</Button>
          <Button size="sm" variant="ghost" disabled={toDownloads.isPending} onClick={() => toDownloads.mutate("docx")}>{t("editor.toDownloadsDocx")}</Button>
        </div>
        {toDownloads.error ? <div className="mt-2"><Alert tone="danger">{errorMessage(t, toDownloads.error)}</Alert></div> : null}
      </Card>
    </div>
  );
}

function Versions({ draft }: { draft: DraftDetail }) {
  const { t } = useTranslation();
  const history = draft.history;
  const [from, setFrom] = useState(history[1]?.public_id ?? "");
  const [to, setTo] = useState(history[0]?.public_id ?? "");
  const compare = useQuery({
    queryKey: ["compare", draft.record, from, to],
    queryFn: () => api.get<{ rows: DiffRow[] }>(`/records/${draft.record}/compare/?from=${from}&to=${to}`),
    enabled: Boolean(from && to && from !== to),
  });
  const options = history.map((h) => ({ value: h.public_id, label: `${formatDate(h.created_at)} · ${h.message} · ${h.author_name}` }));
  return (
    <Card title={t("editor.versions")}>
      <ol className="mb-4 divide-y divide-border text-sm">
        {history.map((h) => (
          <li key={h.public_id} className="py-1">
            <strong>{h.message}</strong> · {h.author_name}{h.approved_by_name ? ` · ${t("documents.approvedBy", { name: h.approved_by_name })}` : ""} · {formatDate(h.created_at)}
          </li>
        ))}
      </ol>
      {history.length > 1 ? (
        <div className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField label={t("editor.compareFrom")} value={from} onChange={(e) => setFrom(e.target.value)} options={options} />
            <SelectField label={t("editor.compareTo")} value={to} onChange={(e) => setTo(e.target.value)} options={options} />
          </div>
          {compare.isPending && compare.fetchStatus !== "idle" ? <LoadingState label={t("common.loading")} /> : null}
          {compare.isError ? <Alert tone="danger">{errorMessage(t, compare.error)}</Alert> : null}
          {compare.data ? <DiffView rows={compare.data.rows.filter((r) => r.status !== "same")} /> : null}
        </div>
      ) : <p className="text-sm text-fg-muted">{t("editor.oneVersion")}</p>}
    </Card>
  );
}

function SaveAsTemplate({ draftId, onDone }: { draftId: string; onDone: (msg: string) => void }) {
  const { t } = useTranslation();
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<string>("other");
  const save = useMutation({
    mutationFn: () => api.post(`/drafts/${draftId}/save-as-template/`, { title, category }),
    onSuccess: () => onDone(t("editor.templateSaved")),
  });
  return (
    <form className="flex flex-wrap items-end gap-2 rounded-md border border-border p-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <TextField label={t("library.templateTitle")} value={title} onChange={(e) => setTitle(e.target.value)} />
      <SelectField label={t("library.category")} value={category} onChange={(e) => setCategory(e.target.value)}
        options={TEMPLATE_CATEGORIES.map((c) => ({ value: c, label: t(`library.categories.${c}`) }))} />
      <Button type="submit" disabled={save.isPending}>{t("editor.saveAsTemplate")}</Button>
      <p className="w-full text-xs text-fg-muted">{t("editor.templateFromOfficial")}</p>
      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
    </form>
  );
}
