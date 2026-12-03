import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import type { ActDetail, ActInfo, SectionDetail, SectionMappingInfo } from "../../lib/types";
import { BookmarkEditor, ResearchNav, SectionTitle, SourceNote } from "./shared";

export function ActsPage() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["research", "acts"], queryFn: () => api.get<ActInfo[]>("/library/acts/") });
  return (
    <div className="space-y-4">
      <PageHeader title={t("research.bareActs")} description={t("research.actsDescription")} />
      <ResearchNav />
      <Card>
        {q.isPending ? <LoadingState label={t("common.loading")} /> : q.isError ? (
          <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
        ) : q.data.length === 0 ? <EmptyState title={t("research.noActs")}>{t("research.noActsHint")}</EmptyState> : (
          <ul className="divide-y divide-border">
            {q.data.map((a) => (
              <li key={a.code} className="space-y-1 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Link className="font-semibold text-primary underline" to={`/app/research/acts/${a.code}`}>{a.short_title}</Link>
                  {a.status === "repealed" ? <Badge tone="warning">{t("research.repealed")}</Badge> : <Badge tone="success">{t("research.inForce")}</Badge>}
                </div>
                <p className="text-sm text-fg-muted">
                  {[a.act_number && t("research.actNo", { number: a.act_number }), t("research.sectionCount", { count: a.sections }),
                    a.text_as_on && t("research.textAsOn", { date: a.text_as_on })].filter(Boolean).join(" · ")}
                </p>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

export function ActPage() {
  const { t } = useTranslation();
  const { code = "" } = useParams();
  const [filter, setFilter] = useState("");
  const q = useQuery({ queryKey: ["research", "act", code], queryFn: () => api.get<ActDetail>(`/library/acts/${code}/`) });
  if (q.isPending) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />;
  const a = q.data;
  const f = filter.trim().toLowerCase();
  const shown = a.sections.filter((s) => !f || s.number.toLowerCase() === f || s.heading.toLowerCase().includes(f));
  return (
    <div className="space-y-4">
      <PageHeader title={a.short_title} description={a.text_as_on ? t("research.textAsOn", { date: a.text_as_on }) : undefined} />
      <ResearchNav />
      {a.status === "repealed" ? <Alert tone="warning">{a.status_note || t("research.repealed")}</Alert> : null}
      <SourceNote prov={a} />
      <Card title={t("research.sections")}>
        <TextField label={t("research.findSection")} value={filter} onChange={(e) => setFilter(e.target.value)} />
        {shown.length === 0 ? <EmptyState title={t("research.noResults")} /> : (
          <ul className="mt-3 space-y-1">
            {shown.map((s, i) => {
              const heading = s.chapter && (i === 0 || shown[i - 1]!.chapter !== s.chapter) ? s.chapter : "";
              return (
                <li key={s.number}>
                  {heading ? <p className="mt-3 text-xs font-semibold uppercase text-fg-muted">{heading}</p> : null}
                  <Link className="text-sm text-primary underline" to={`/app/research/acts/${a.code}/sections/${encodeURIComponent(s.number)}`}>
                    {t("research.sectionShort", { number: s.number })} — {s.heading}
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}

function MappingList({ title, items }: { title: string; items: SectionMappingInfo[] }) {
  const { t } = useTranslation();
  if (!items.length) return null;
  return (
    <Card title={title}>
      <ul className="space-y-2">
        {items.map((m, i) => (
          <li key={i} className="space-y-1">
            {m.section ? <SectionTitle s={m.section} /> : <span>{t(`research.relation.${m.relation}`)}</span>}
            <p className="text-xs text-fg-muted">
              {t(`research.relation.${m.relation}`)}{m.note ? ` · ${m.note}` : ""} · {t("research.mappingSource")}: {m.source_url
                ? <a className="underline" href={m.source_url} target="_blank" rel="noreferrer">{m.source_name}</a> : m.source_name}
            </p>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function SectionPage() {
  const { t } = useTranslation();
  const { code = "", number = "" } = useParams();
  const [editing, setEditing] = useState(false);
  const q = useQuery({
    queryKey: ["research", "section", code, number],
    queryFn: () => api.get<SectionDetail>(`/library/acts/${code}/sections/${encodeURIComponent(number)}/`),
  });
  if (q.isPending) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />;
  const s = q.data;
  const mine = s.bookmarks[0];
  const noMapping = !s.old_equivalents.length && !s.new_equivalents.length;
  return (
    <div className="space-y-4">
      <PageHeader title={`${t("research.sectionShort", { number: s.number })} — ${s.heading}`} description={s.act.short_title} />
      <ResearchNav />
      {s.act.status === "repealed" ? <Alert tone="warning">{s.act_detail.status_note || t("research.repealed")}</Alert> : null}
      <Card actions={
        <Button size="sm" variant="secondary" onClick={() => setEditing((v) => !v)}>{mine ? t("research.editSaved") : t("research.save")}</Button>
      }>
        {s.chapter ? <p className="text-xs font-semibold uppercase text-fg-muted">{s.chapter}</p> : null}
        <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed">{s.text}</p>
        {mine?.note ? <p className="mt-2 text-sm italic">{t("research.yourNote")}: {mine.note}</p> : null}
        {editing ? <BookmarkEditor target={{ act: s.act.code, section: s.number }} existing={mine} onDone={() => setEditing(false)} /> : null}
        <div className="mt-3 flex justify-between text-sm">
          {s.previous ? <Link className="text-primary underline" to={`/app/research/acts/${s.act.code}/sections/${encodeURIComponent(s.previous)}`}>← {t("research.sectionShort", { number: s.previous })}</Link> : <span />}
          {s.next ? <Link className="text-primary underline" to={`/app/research/acts/${s.act.code}/sections/${encodeURIComponent(s.next)}`}>{t("research.sectionShort", { number: s.next })} →</Link> : null}
        </div>
      </Card>
      <MappingList title={t("research.newEquivalents")} items={s.new_equivalents} />
      <MappingList title={t("research.oldEquivalents")} items={s.old_equivalents} />
      {noMapping ? <p className="text-sm text-fg-muted">{t("research.noMapping")}</p> : null}
      <Alert>{t("research.verifyNote")}</Alert>
      <SourceNote prov={s.act_detail} extra={s.act_detail.text_as_on ? t("research.textAsOn", { date: s.act_detail.text_as_on }) : undefined} />
    </div>
  );
}
