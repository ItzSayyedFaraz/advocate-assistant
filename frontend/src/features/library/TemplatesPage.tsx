import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { EditorContent, useEditor, type JSONContent } from "@tiptap/react";
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import TextAlign from "@tiptap/extension-text-align";
import StarterKit from "@tiptap/starter-kit";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { isOwner, useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { TEMPLATE_CATEGORIES, type TemplateInfo } from "../../lib/types";

export function TemplatesPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const [category, setCategory] = useState("");
  const [language, setLanguage] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const params = new URLSearchParams({ ...(category ? { category } : {}), ...(language ? { language } : {}) });
  const templates = useQuery({ queryKey: ["templates", params.toString()], queryFn: () => api.get<TemplateInfo[]>(`/templates/?${params.toString()}`) });
  return (
    <div className="space-y-4">
      <PageHeader title={t("library.title")} description={t("library.description")} />
      <Alert tone="warning">{t("library.unverifiedTemplateNote")}</Alert>
      <div className="flex flex-wrap gap-3">
        <SelectField label={t("library.category")} value={category} onChange={(e) => setCategory(e.target.value)}
          options={[{ value: "", label: t("common.all") }, ...TEMPLATE_CATEGORIES.map((c) => ({ value: c, label: t(`library.categories.${c}`) }))]} />
        <SelectField label={t("library.language")} value={language} onChange={(e) => setLanguage(e.target.value)}
          options={[{ value: "", label: t("common.all") }, { value: "mr", label: "मराठी" }, { value: "en", label: "English" }]} />
      </div>
      <Card>
        {templates.isPending ? <LoadingState label={t("common.loading")} /> : templates.isError ? (
          <ErrorState message={errorMessage(t, templates.error)} onRetry={() => void templates.refetch()} retryLabel={t("common.retry")} />
        ) : templates.data.length === 0 ? <EmptyState title={t("library.empty")} /> : (
          <ul className="divide-y divide-border">
            {templates.data.map((tpl) => (
              <li key={tpl.public_id} className="py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button type="button" className="text-left font-semibold text-primary underline" aria-expanded={open === tpl.public_id}
                    onClick={() => setOpen(open === tpl.public_id ? null : tpl.public_id)}>{tpl.title}</button>
                  <span className="flex flex-wrap gap-1">
                    <Badge>{t(`library.categories.${tpl.category}`)}</Badge>
                    <Badge>{tpl.language === "mr" ? "मराठी" : tpl.language === "hi" ? "हिन्दी" : "English"}</Badge>
                    <Badge tone={tpl.approval_status === "unverified" ? "warning" : "success"}>{t(`library.status.${tpl.approval_status}`)}</Badge>
                    {tpl.is_builtin ? <Badge>{t("library.builtin")}</Badge> : <Badge>{t("library.ours")}</Badge>}
                  </span>
                </div>
                {tpl.approved_by_name ? <p className="text-xs text-fg-muted">{t("library.approvedBy", { name: tpl.approved_by_name })}</p> : null}
                {open === tpl.public_id ? <TemplatePreview id={tpl.public_id} canApprove={isOwner(me) && tpl.approval_status === "unverified"} canRemove={!tpl.is_builtin} /> : null}
              </li>
            ))}
          </ul>
        )}
      </Card>
      <p className="text-sm text-fg-muted">{t("library.howToUse")}</p>
    </div>
  );
}

function TemplatePreview({ id, canApprove, canRemove }: { id: string; canApprove: boolean; canRemove: boolean }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const tpl = useQuery({ queryKey: ["template", id], queryFn: () => api.get<TemplateInfo>(`/templates/${id}/`) });
  const approve = useMutation({ mutationFn: () => api.post(`/templates/${id}/approve/`, {}), onSuccess: () => void qc.invalidateQueries({ queryKey: ["templates"] }) });
  const remove = useMutation({ mutationFn: () => api.delete(`/templates/${id}/`), onSuccess: () => void qc.invalidateQueries({ queryKey: ["templates"] }) });
  if (tpl.isPending) return <LoadingState label={t("common.loading")} />;
  if (tpl.isError) return <Alert tone="danger">{errorMessage(t, tpl.error)}</Alert>;
  return (
    <div className="mt-2 space-y-2">
      {tpl.data.placeholders.length ? <p className="text-xs text-fg-muted">{t("library.fillsIn", { names: tpl.data.placeholders.map((p) => `{{${p}}}`).join(", ") })}</p> : null}
      <ReadOnlyDoc doc={tpl.data.body as JSONContent} language={tpl.data.language} />
      <div className="flex gap-2">
        {canApprove ? <Button size="sm" disabled={approve.isPending} onClick={() => { if (window.confirm(t("library.approveConfirm"))) approve.mutate(); }}>{t("library.approve")}</Button> : null}
        {canRemove ? <Button size="sm" variant="ghost" disabled={remove.isPending} onClick={() => remove.mutate()}>{t("library.remove")}</Button> : null}
      </div>
      {approve.error ? <Alert tone="danger">{errorMessage(t, approve.error)}</Alert> : null}
      {remove.error ? <Alert tone="danger">{errorMessage(t, remove.error)}</Alert> : null}
    </div>
  );
}

export function ReadOnlyDoc({ doc, language }: { doc: JSONContent; language: string }) {
  const editor = useEditor({
    extensions: [StarterKit.configure({ link: false }), TextAlign.configure({ types: ["heading", "paragraph"] }), Table, TableRow, TableHeader, TableCell],
    content: doc,
    editable: false,
    editorProps: { attributes: { class: "legal-editor", lang: language } },
  });
  return <div className="max-h-[60vh] overflow-auto rounded border border-border bg-white p-4 text-black" style={{ fontFamily: "'Noto Sans Devanagari', sans-serif" }}><EditorContent editor={editor} /></div>;
}
