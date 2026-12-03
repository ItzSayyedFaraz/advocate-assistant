import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { DocumentHit, JudgmentHit, SearchPage, SectionHit, TopicFollowInfo } from "../../lib/types";
import { CitationLine, DocumentTitle, JudgmentDates, JudgmentTitle, ResearchNav, SectionTitle } from "./shared";

const FILTERS = ["court_level", "court", "judge", "case_name", "citation", "from", "to", "added_after", "act", "section",
  "state", "language", "level", "doc_type", "authority"] as const;
type Kind = "judgments" | "acts" | "documents";
const DOC_TYPES = ["rules", "notification", "circular", "report", "form", "other"] as const;

export function ResearchSearchPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const raw = params.get("type");
  const type: Kind = raw === "acts" || raw === "documents" ? raw : "judgments";
  const [showFilters, setShowFilters] = useState(FILTERS.some((f) => params.get(f)));
  const query = params.toString();
  const hasQuery = FILTERS.some((f) => params.get(f)) || Boolean(params.get("q"));
  const results = useQuery({
    queryKey: ["research", "search", query],
    queryFn: () => api.get<SearchPage<JudgmentHit | SectionHit | DocumentHit>>(`/library/search/?${query}`),
    enabled: hasQuery || type !== "acts",
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const next = new URLSearchParams();
    for (const [k, v] of data.entries()) if (typeof v === "string" && v.trim()) next.set(k, v.trim());
    next.set("type", type);
    setParams(next);
  }
  function setPage(page: number) {
    const next = new URLSearchParams(params);
    next.set("page", String(page));
    setParams(next);
  }
  function setType(next: Kind) {
    const p = new URLSearchParams();
    if (params.get("q")) p.set("q", params.get("q")!);
    p.set("type", next);
    setParams(p);
  }

  const data = results.data;
  const pages = data ? Math.max(1, Math.ceil(data.count / data.page_size)) : 1;
  return (
    <div className="space-y-4">
      <PageHeader title={t("research.title")} description={t("research.description")} />
      <ResearchNav />
      <div className="flex gap-2" role="group" aria-label={t("research.lookIn")}>
        <Button size="sm" variant={type === "judgments" ? "primary" : "secondary"} aria-pressed={type === "judgments"} onClick={() => setType("judgments")}>{t("research.judgments")}</Button>
        <Button size="sm" variant={type === "acts" ? "primary" : "secondary"} aria-pressed={type === "acts"} onClick={() => setType("acts")}>{t("research.bareActs")}</Button>
        <Button size="sm" variant={type === "documents" ? "primary" : "secondary"} aria-pressed={type === "documents"} onClick={() => setType("documents")}>{t("research.documents")}</Button>
      </div>
      <Card>
        <form key={query} className="space-y-3" onSubmit={submit} role="search">
          <div className="grid gap-3 sm:grid-cols-[1fr_12rem]">
            <TextField label={t("research.query")} name="q" defaultValue={params.get("q") ?? ""} placeholder={t("research.queryPlaceholder")} />
            <SelectField label={t("research.mode")} name="mode" defaultValue={params.get("mode") ?? "keyword"} options={[
              { value: "keyword", label: t("research.modes.keyword") },
              { value: "phrase", label: t("research.modes.phrase") },
              { value: "semantic", label: t("research.modes.semantic") },
            ]} />
          </div>
          <Button size="sm" variant="ghost" aria-expanded={showFilters} onClick={() => setShowFilters((v) => !v)}>{t("research.filters")}</Button>
          {showFilters ? (type === "judgments" ? (
            <div className="grid gap-3 sm:grid-cols-3">
              <SelectField label={t("research.courtLevel")} name="court_level" defaultValue={params.get("court_level") ?? ""} options={[
                { value: "", label: t("research.anyCourt") }, { value: "supreme", label: t("research.supreme") }, { value: "high", label: t("research.high") },
              ]} />
              <TextField label={t("research.court")} name="court" defaultValue={params.get("court") ?? ""} />
              <TextField label={t("research.judge")} name="judge" defaultValue={params.get("judge") ?? ""} />
              <TextField label={t("research.caseName")} name="case_name" defaultValue={params.get("case_name") ?? ""} />
              <TextField label={t("research.citation")} name="citation" defaultValue={params.get("citation") ?? ""} />
              <TextField label={t("research.from")} name="from" type="date" defaultValue={params.get("from") ?? ""} />
              <TextField label={t("research.to")} name="to" type="date" defaultValue={params.get("to") ?? ""} />
              <TextField label={t("research.addedAfter")} name="added_after" type="date" defaultValue={params.get("added_after") ?? ""} />
              <TextField label={t("research.state")} name="state" defaultValue={params.get("state") ?? ""} />
              <LanguageFilter value={params.get("language") ?? ""} />
            </div>
          ) : type === "acts" ? (
            <div className="grid gap-3 sm:grid-cols-3">
              <TextField label={t("research.actCode")} name="act" defaultValue={params.get("act") ?? ""} hint={t("research.actCodeHint")} />
              <TextField label={t("research.sectionNumber")} name="section" defaultValue={params.get("section") ?? ""} />
              <SelectField label={t("research.actLevel")} name="level" defaultValue={params.get("level") ?? ""} options={[
                { value: "", label: t("research.anyLevel") }, { value: "central", label: t("research.central") }, { value: "state", label: t("research.stateLaw") },
              ]} />
              <TextField label={t("research.state")} name="state" defaultValue={params.get("state") ?? ""} />
            </div>
          ) : (
            <div className="grid gap-3 sm:grid-cols-3">
              <SelectField label={t("research.docType")} name="doc_type" defaultValue={params.get("doc_type") ?? ""} options={[
                { value: "", label: t("research.anyDocType") }, ...DOC_TYPES.map((d) => ({ value: d, label: t(`research.docTypes.${d}`) })),
              ]} />
              <TextField label={t("research.authority")} name="authority" defaultValue={params.get("authority") ?? ""} />
              <TextField label={t("research.state")} name="state" defaultValue={params.get("state") ?? ""} />
              <LanguageFilter value={params.get("language") ?? ""} />
              <TextField label={t("research.addedAfter")} name="added_after" type="date" defaultValue={params.get("added_after") ?? ""} />
            </div>
          )) : null}
          <Button type="submit">{t("research.searchButton")}</Button>
          {params.get("mode") === "semantic" ? <p className="text-xs text-fg-muted">{t("research.semanticNote")}</p> : null}
        </form>
      </Card>

      {type === "judgments" && params.get("q") ? <FollowButton query={params.get("q")!} courtLevel={params.get("court_level") ?? ""} /> : null}

      <Card>
        {!hasQuery && type === "acts" ? <EmptyState title={t("research.typeToSearchActs")} /> :
          results.isPending ? <LoadingState label={t("common.loading")} /> :
          results.isError ? <ErrorState message={errorMessage(t, results.error)} onRetry={() => void results.refetch()} retryLabel={t("common.retry")} /> :
          data!.results.length === 0 ? <EmptyState title={t("research.noResults")}>{t("research.noResultsHint")}</EmptyState> : (
            <div className="space-y-3">
              <p className="text-sm text-fg-muted" aria-live="polite">{t("research.resultCount", { count: data!.count })}</p>
              <ul className="divide-y divide-border">
                {data!.results.map((hit) => "doc_type" in hit ? (
                  <li key={hit.public_id} className="space-y-1 py-3">
                    <DocumentTitle d={hit} paragraph={hit.paragraph?.number} />
                    <div className="flex flex-wrap items-center gap-2 text-sm">
                      <Badge>{t(`research.docTypes.${hit.doc_type}`)}</Badge>
                      {[hit.authority, hit.reference, hit.state].filter(Boolean).join(" · ")}
                    </div>
                    <span className="text-sm text-fg-muted">
                      {hit.issued_date ? t("research.issuedOn", { date: formatDate(hit.issued_date) }) : t("research.dateNotGivenDoc")}
                      {" · "}{t("research.addedOn", { date: formatDate(hit.added_at) })}
                    </span>
                    {hit.snippet ? <p className="text-sm">{hit.snippet}</p> : null}
                  </li>
                ) : "public_id" in hit ? (
                  <li key={hit.public_id} className="space-y-1 py-3">
                    <JudgmentTitle j={hit} paragraph={hit.paragraph?.number} />
                    <div className="flex flex-wrap items-center gap-2"><CitationLine j={hit} />
                      {hit.text_status === "needs_ocr" ? <Badge tone="warning">{t("research.needsOcr")}</Badge> : null}
                    </div>
                    <JudgmentDates j={hit} />
                    {hit.snippet ? (
                      <p className="text-sm">
                        {hit.paragraph ? <span className="mr-1 font-semibold">{t("research.paraShort", { number: hit.paragraph.number })}</span> : null}
                        {hit.snippet}
                      </p>
                    ) : null}
                  </li>
                ) : (
                  <li key={`${hit.act.code}-${hit.number}`} className="space-y-1 py-3">
                    <SectionTitle s={hit} />
                    {hit.snippet ? <p className="text-sm">{hit.snippet}</p> : null}
                  </li>
                ))}
              </ul>
              {pages > 1 ? (
                <div className="flex items-center gap-2">
                  <Button size="sm" variant="secondary" disabled={data!.page <= 1} onClick={() => setPage(data!.page - 1)}>{t("research.previous")}</Button>
                  <span className="text-sm">{t("research.pageOf", { page: data!.page, pages })}</span>
                  <Button size="sm" variant="secondary" disabled={data!.page >= pages} onClick={() => setPage(data!.page + 1)}>{t("research.next")}</Button>
                </div>
              ) : null}
            </div>
          )}
      </Card>
    </div>
  );
}

function FollowButton({ query, courtLevel }: { query: string; courtLevel: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const follow = useMutation({
    mutationFn: () => api.post<TopicFollowInfo>("/library/follows/", { query, court_level: courtLevel, frequency: "weekly" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["research", "follows"] }),
  });
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" variant="secondary" onClick={() => follow.mutate()} disabled={follow.isPending || follow.isSuccess}>
        {t("research.followTopic", { query })}
      </Button>
      {follow.isSuccess ? <span role="status" className="text-sm text-success">{t("research.following")}</span> : null}
      {follow.isError ? <Alert tone="danger" role="alert">{errorMessage(t, follow.error)}</Alert> : null}
    </div>
  );
}

function LanguageFilter({ value }: { value: string }) {
  const { t } = useTranslation();
  return (
    <SelectField label={t("research.language")} name="language" defaultValue={value} options={[
      { value: "", label: t("research.anyLanguage") }, { value: "en", label: "English" }, { value: "hi", label: "हिन्दी" },
      { value: "mr", label: "मराठी" },
    ]} />
  );
}
