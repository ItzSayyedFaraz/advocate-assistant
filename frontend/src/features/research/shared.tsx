import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge } from "../../components/ui/Card";
import { SelectField, TextAreaField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import { useMe } from "../../lib/auth";
import type { DocumentSummary, JudgmentSummary, Provenance, ResearchBookmark, SectionSummary } from "../../lib/types";
import { useFolders } from "./useFolders";

/** Where an item came from: source, licence, retrieved date, version (required on every item). */
export function SourceNote({ prov, extra }: { prov: Provenance; extra?: string | undefined }) {
  const { t } = useTranslation();
  return (
    <p className="text-xs text-fg-muted">
      {prov.source.attribution}{" "}
      <a className="underline" href={prov.source.url} target="_blank" rel="noreferrer">{t("research.sourceLink")}</a>
      {" · "}{t("research.licence", { licence: prov.licence })}
      {" · "}{t("research.retrieved", { date: formatDate(prov.retrieved_at) })}
      {" · "}{t("research.version", { version: prov.version })}
      {extra ? ` · ${extra}` : ""}
    </p>
  );
}

export function JudgmentDates({ j }: { j: Pick<JudgmentSummary, "decision_date" | "added_at"> }) {
  const { t } = useTranslation();
  return (
    <span className="text-sm text-fg-muted">
      {j.decision_date ? t("research.judgmentDated", { date: formatDate(j.decision_date) }) : t("research.dateNotGiven")}
      {" · "}{t("research.addedOn", { date: formatDate(j.added_at) })}
    </span>
  );
}

export function JudgmentTitle({ j, paragraph }: { j: JudgmentSummary; paragraph?: number | null | undefined }) {
  return (
    <Link className="font-semibold text-primary underline" to={`/app/research/judgments/${j.public_id}${paragraph ? `#p-${paragraph}` : ""}`}>
      {j.case_name}
    </Link>
  );
}

export function CitationLine({ j }: { j: JudgmentSummary }) {
  const parts = [j.court_name, j.neutral_citation, j.reported_citation, j.case_number].filter(Boolean);
  return <span className="text-sm">{parts.join(" · ")}</span>;
}

export function SectionTitle({ s }: { s: SectionSummary }) {
  const { t } = useTranslation();
  return (
    <span className="flex flex-wrap items-center gap-2">
      <Link className="font-semibold text-primary underline" to={`/app/research/acts/${s.act.code}/sections/${encodeURIComponent(s.number)}`}>
        {t("research.sectionShort", { number: s.number })} — {s.heading}
      </Link>
      <span className="text-sm text-fg-muted">{s.act.short_title}</span>
      {s.act.status === "repealed" ? <Badge tone="warning">{t("research.repealed")}</Badge> : null}
    </span>
  );
}

/** Save (or update) a bookmark with folder + private note. */
export function BookmarkEditor({ target, existing, onDone }: {
  target: { judgment: string; paragraph?: number } | { act: string; section: string } | { document: string };
  existing?: ResearchBookmark | undefined;
  onDone?: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const folders = useFolders();
  const [note, setNote] = useState(existing?.note ?? "");
  const [folder, setFolder] = useState(existing?.folder?.public_id ?? "");
  const save = useMutation({
    mutationFn: () => existing
      ? api.patch<ResearchBookmark>(`/library/bookmarks/${existing.public_id}/`, { note, folder: folder || null })
      : api.post<ResearchBookmark>("/library/bookmarks/", { ...target, note, folder: folder || null }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["research"] }); onDone?.(); },
  });
  const remove = useMutation({
    mutationFn: () => api.delete(`/library/bookmarks/${existing!.public_id}/`),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["research"] }); onDone?.(); },
  });
  return (
    <form className="mt-2 space-y-2 rounded-md border border-border p-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <SelectField label={t("research.folder")} value={folder} onChange={(e) => setFolder(e.target.value)}
        options={[{ value: "", label: t("research.noFolder") }, ...(folders.data ?? []).map((f) => ({ value: f.public_id, label: f.name }))]} />
      <TextAreaField label={t("research.privateNote")} value={note} maxLength={5000} onChange={(e) => setNote(e.target.value)} />
      {save.isError ? <Alert tone="danger" role="alert">{errorMessage(t, save.error)}</Alert> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>{existing ? t("research.updateSaved") : t("research.save")}</Button>
        {existing ? <Button size="sm" variant="secondary" onClick={() => remove.mutate()} disabled={remove.isPending}>{t("research.removeSaved")}</Button> : null}
        {onDone ? <Button size="sm" variant="ghost" onClick={onDone}>{t("common.cancel")}</Button> : null}
      </div>
    </form>
  );
}

export function DocumentTitle({ d, paragraph }: { d: DocumentSummary; paragraph?: number | null | undefined }) {
  return (
    <Link className="font-semibold text-primary underline" to={`/app/research/documents/${d.public_id}${paragraph ? `#p-${paragraph}` : ""}`}>
      {d.title}
    </Link>
  );
}

export function ResearchNav() {
  const { t } = useTranslation();
  const me = useMe().data;
  return (
    <nav aria-label={t("research.sectionsNav")} className="flex flex-wrap gap-3 text-sm">
      <Link className="text-primary underline" to="/app/research">{t("research.search")}</Link>
      <Link className="text-primary underline" to="/app/research/acts">{t("research.bareActs")}</Link>
      <Link className="text-primary underline" to="/app/research/saved">{t("research.saved")}</Link>
      <Link className="text-primary underline" to="/app/research/about">{t("research.aboutData")}</Link>
      {me?.account_type === "admin" ? <Link className="text-primary underline" to="/app/research/admin">{t("research.admin.title")}</Link> : null}
    </nav>
  );
}
