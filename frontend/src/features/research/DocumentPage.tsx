import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { DocumentDetail } from "../../lib/types";
import { BookmarkEditor, ResearchNav, SourceNote } from "./shared";

export function DocumentPage() {
  const { t } = useTranslation();
  const { documentId = "" } = useParams();
  const [editing, setEditing] = useState(false);
  const q = useQuery({ queryKey: ["research", "document", documentId], queryFn: () => api.get<DocumentDetail>(`/library/documents/${documentId}/`) });
  const open = useMutation({
    mutationFn: () => api.post<{ url: string }>(`/library/documents/${documentId}/file/`, {}),
    onSuccess: (r) => window.open(r.url, "_blank", "noopener"),
  });
  if (q.isPending) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />;
  const d = q.data;
  const mine = d.bookmarks[0];
  return (
    <div className="space-y-4">
      <PageHeader title={d.title} />
      <ResearchNav />
      <Card>
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge>{t(`research.docTypes.${d.doc_type}`)}</Badge>
            {d.authority ? <span className="text-sm">{d.authority}</span> : null}
            {d.reference ? <span className="text-sm text-fg-muted">{d.reference}</span> : null}
          </div>
          <p className="text-sm text-fg-muted">
            {d.issued_date ? t("research.issuedOn", { date: formatDate(d.issued_date) }) : t("research.dateNotGivenDoc")}
            {" · "}{t("research.addedOn", { date: formatDate(d.added_at) })}
            {d.state ? ` · ${d.state}` : ""}
          </p>
          {d.origin_note ? <p className="text-sm">{t("research.origin")}: {d.origin_note}</p> : null}
          <SourceNote prov={d} />
          <div className="flex flex-wrap gap-2">
            {d.has_file ? <Button size="sm" variant="secondary" onClick={() => open.mutate()} disabled={open.isPending}>{t("research.openOriginal")}</Button> : null}
            <Button size="sm" variant="secondary" onClick={() => setEditing((v) => !v)}>{mine ? t("research.editSaved") : t("research.save")}</Button>
          </div>
          {open.isError ? <Alert tone="danger" role="alert">{errorMessage(t, open.error)}</Alert> : null}
          {editing ? <BookmarkEditor target={{ document: d.public_id }} existing={mine} onDone={() => setEditing(false)} /> : null}
          {mine?.note ? <p className="text-sm italic">{t("research.yourNote")}: {mine.note}</p> : null}
        </div>
      </Card>
      <Alert>{t("research.verifyNote")}</Alert>
      {d.text_status !== "ok" ? <Alert tone="warning">{t("research.needsOcrLong")}</Alert> : null}
      <Card title={t("research.paragraphs")}>
        <ol className="space-y-3">
          {d.paragraphs.map((p) => (
            <li key={p.number} id={`p-${p.number}`} className="p-2">
              <div className="flex flex-wrap gap-2 text-xs text-fg-muted">
                <span className="font-semibold text-fg">{t("research.paraShort", { number: p.number })}</span>
                {p.label ? <span>{t("research.printedAs", { label: p.label })}</span> : null}
                <span>{t("research.page", { page: p.page })}</span>
              </div>
              <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed">{p.text}</p>
            </li>
          ))}
        </ol>
      </Card>
    </div>
  );
}
