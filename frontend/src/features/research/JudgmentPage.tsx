import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import type { JudgmentDetail } from "../../lib/types";
import { BookmarkEditor, CitationLine, JudgmentDates, ResearchNav, SourceNote } from "./shared";

export function JudgmentPage() {
  const { t } = useTranslation();
  const { judgmentId = "" } = useParams();
  const { hash } = useLocation();
  const q = useQuery({ queryKey: ["research", "judgment", judgmentId], queryFn: () => api.get<JudgmentDetail>(`/library/judgments/${judgmentId}/`) });
  const [editing, setEditing] = useState<number | "whole" | null>(null);

  useEffect(() => {
    if (q.data && hash.startsWith("#p-")) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: "start" });
  }, [q.data, hash]);

  if (q.isPending) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />;
  const j = q.data;
  const saved = new Map(j.bookmarks.filter((b) => b.paragraph).map((b) => [b.paragraph!.number, b]));
  const whole = j.bookmarks.find((b) => !b.paragraph);
  return (
    <div className="space-y-4">
      <PageHeader title={j.case_name} />
      <ResearchNav />
      <Card>
        <div className="space-y-2">
          <CitationLine j={j} />
          <div><JudgmentDates j={j} /></div>
          {j.judges.length ? <p className="text-sm">{t("research.bench")}: {j.judges.join(", ")}</p> : null}
          {j.disposal ? <p className="text-sm">{t("research.disposal")}: {j.disposal}</p> : null}
          <SourceNote prov={j} />
          <div className="flex flex-wrap gap-2">
            <a className="text-sm text-primary underline" href={j.source_url} target="_blank" rel="noreferrer">{t("research.openOriginal")}</a>
            <Button size="sm" variant="secondary" onClick={() => setEditing(editing === "whole" ? null : "whole")}>
              {whole ? t("research.savedJudgment") : t("research.saveJudgment")}
            </Button>
          </div>
          {editing === "whole" ? <BookmarkEditor target={{ judgment: j.public_id }} existing={whole} onDone={() => setEditing(null)} /> : null}
        </div>
      </Card>
      <Alert>{t("research.verifyNote")}</Alert>
      {j.text_status === "needs_ocr" ? <Alert tone="warning">{t("research.needsOcrLong")}</Alert> : null}
      <Card title={t("research.paragraphs")}>
        <ol className="space-y-3">
          {j.paragraphs.map((p) => {
            const mark = saved.get(p.number);
            return (
              <li key={p.number} id={`p-${p.number}`} className={mark ? "rounded-md border-l-4 border-warning bg-warning/10 p-2" : "p-2"}>
                <div className="flex flex-wrap items-center gap-2 text-xs text-fg-muted">
                  <span className="font-semibold text-fg">{t("research.paraShort", { number: p.number })}</span>
                  {p.label ? <span>{t("research.printedAs", { label: p.label })}</span> : null}
                  <span>{t("research.page", { page: p.page })}</span>
                  {mark ? <Badge tone="warning">{t("research.highlighted")}</Badge> : null}
                  <Button size="sm" variant="ghost" aria-label={t("research.saveParagraph", { number: p.number })}
                    onClick={() => setEditing(editing === p.number ? null : p.number)}>
                    {mark ? t("research.editSaved") : t("research.highlight")}
                  </Button>
                </div>
                <p className="mt-1 whitespace-pre-wrap text-sm leading-relaxed">{p.text}</p>
                {mark?.note ? <p className="mt-1 text-sm italic">{t("research.yourNote")}: {mark.note}</p> : null}
                {editing === p.number ? <BookmarkEditor target={{ judgment: j.public_id, paragraph: p.number }} existing={mark} onDone={() => setEditing(null)} /> : null}
              </li>
            );
          })}
        </ol>
      </Card>
    </div>
  );
}
