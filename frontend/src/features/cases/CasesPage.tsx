import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { hasPermission, useMe } from "../../lib/auth";
import { pick, useCaseTypes, useTags } from "../../lib/cases";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import { localName, useCourts } from "../../lib/reference";
import type { CaseListItem, Member, Paginated, SavedFilter } from "../../lib/types";

const FILTER_KEYS = ["q", "status", "court", "case_type", "tag", "source", "member", "priority", "next_from", "next_to", "ordering"] as const;

const statusTone = { active: "success", pending: "warning", disposed: "info" } as const;

export function CasesPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.resolvedLanguage;
  const me = useMe().data;
  const qc = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [page, setPage] = useState(1);
  const [filterName, setFilterName] = useState("");
  const filters = Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k) ?? ""])) as Record<(typeof FILTER_KEYS)[number], string>;
  const query = new URLSearchParams(Object.entries(filters).filter(([, v]) => v));
  query.set("page", String(page));

  const cases = useQuery({
    queryKey: ["cases", query.toString()],
    queryFn: () => api.get<Paginated<CaseListItem>>(`/cases/?${query.toString()}`),
    placeholderData: keepPreviousData,
  });
  const courts = useCourts();
  const types = useCaseTypes();
  const tags = useTags();
  const members = useQuery({ queryKey: ["chamber", "members"], queryFn: () => api.get<Member[]>("/chambers/current/members/") });
  const saved = useQuery({ queryKey: ["saved-filters"], queryFn: () => api.get<SavedFilter[]>("/saved-filters/") });
  const saveFilter = useMutation({
    mutationFn: () => api.post("/saved-filters/", { name: filterName, params: Object.fromEntries(Object.entries(filters).filter(([, v]) => v)) }),
    onSuccess: () => { setFilterName(""); void qc.invalidateQueries({ queryKey: ["saved-filters"] }); },
  });
  const deleteFilter = useMutation({
    mutationFn: (id: string) => api.delete(`/saved-filters/${id}/`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["saved-filters"] }),
  });

  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    setPage(1);
    setParams(next, { replace: true });
  };
  const any = Object.values(filters).some(Boolean);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeader title={t("cases.title")} />
        {hasPermission(me, "cases.create") ? <Link to="/app/cases/new" className="rounded-md bg-primary px-4 py-2 text-sm font-semibold text-primary-fg hover:bg-primary-hover">{t("cases.new")}</Link> : null}
      </div>

      <Card>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <TextField label={t("common.search")} type="search" placeholder={t("cases.searchHint")} value={filters.q} onChange={(e) => set("q", e.target.value)} className="sm:col-span-2" />
          <SelectField label={t("cases.statusLabel")} value={filters.status} onChange={(e) => set("status", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(["active", "pending", "disposed"] as const).map((s) => ({ value: s, label: t(`cases.status.${s}`) }))]} />
          <SelectField label={t("cases.court")} value={filters.court} onChange={(e) => set("court", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(courts.data ?? []).map((c) => ({ value: c.code, label: localName(c, lang) }))]} />
          <SelectField label={t("cases.caseType")} value={filters.case_type} onChange={(e) => set("case_type", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(types.data ?? []).map((ct) => ({ value: String(ct.id), label: pick(lang, ct.name_en, ct.name_mr) }))]} />
          <SelectField label={t("cases.tag")} value={filters.tag} onChange={(e) => set("tag", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(tags.data ?? []).map((tg) => ({ value: tg.name, label: tg.name }))]} />
          <SelectField label={t("cases.source")} value={filters.source} onChange={(e) => set("source", e.target.value)}
            options={[{ value: "", label: t("common.all") }, { value: "own_client", label: t("cases.sources.own_client") }, { value: "platform", label: t("cases.sources.platform") }]} />
          <SelectField label={t("cases.assignedTo")} value={filters.member} onChange={(e) => set("member", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(members.data ?? []).filter((m) => m.role !== "owner").map((m) => ({ value: m.public_id, label: m.full_name }))]} />
          <SelectField label={t("cases.priorityLabel")} value={filters.priority} onChange={(e) => set("priority", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(["urgent", "high", "normal", "low"] as const).map((p) => ({ value: p, label: t(`cases.priority.${p}`) }))]} />
          <TextField label={t("cases.nextFrom")} type="date" value={filters.next_from} onChange={(e) => set("next_from", e.target.value)} />
          <TextField label={t("cases.nextTo")} type="date" value={filters.next_to} onChange={(e) => set("next_to", e.target.value)} />
          <SelectField label={t("cases.sortBy")} value={filters.ordering} onChange={(e) => set("ordering", e.target.value)}
            options={[{ value: "", label: t("cases.sort.nextDate") }, { value: "-created_at", label: t("cases.sort.newest") }, { value: "title", label: t("cases.sort.title") }]} />
        </div>
        <div className="mt-4 flex flex-wrap items-end gap-2">
          {any ? <Button size="sm" variant="ghost" onClick={() => setParams(new URLSearchParams(), { replace: true })}>{t("cases.clearFilters")}</Button> : null}
          {any ? (
            <>
              <TextField label={t("cases.filterName")} value={filterName} onChange={(e) => setFilterName(e.target.value)} />
              <Button size="sm" variant="secondary" disabled={!filterName.trim() || saveFilter.isPending} onClick={() => saveFilter.mutate()}>{t("cases.saveFilter")}</Button>
            </>
          ) : null}
        </div>
        {saved.data && saved.data.length ? (
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-fg-muted">{t("cases.savedFilters")}:</span>
            {saved.data.map((f) => (
              <span key={f.public_id} className="inline-flex items-center gap-1 rounded-full border border-border px-2 py-0.5">
                <button type="button" className="text-primary underline" onClick={() => setParams(new URLSearchParams(f.params), { replace: true })}>{f.name}</button>
                <button type="button" aria-label={t("cases.deleteFilter", { name: f.name })} className="text-fg-muted" onClick={() => deleteFilter.mutate(f.public_id)}>×</button>
              </span>
            ))}
          </div>
        ) : null}
      </Card>

      <Card>
        {cases.isPending ? <LoadingState label={t("common.loading")} /> : cases.isError ? (
          <ErrorState message={errorMessage(t, cases.error)} onRetry={() => void cases.refetch()} retryLabel={t("common.retry")} />
        ) : cases.data.results.length === 0 ? <EmptyState title={any ? t("common.noMatches") : t("cases.empty")} /> : (
          <>
            <p className="mb-2 text-sm text-fg-muted">{t("cases.count", { count: cases.data.count })}</p>
            <ul className="divide-y divide-border">
              {cases.data.results.map((c) => (
                <li key={c.public_id} className="grid gap-1 py-3 sm:grid-cols-[1fr_auto] sm:items-center">
                  <div className="min-w-0">
                    <Link className="font-semibold text-primary underline" to={`/app/cases/${c.public_id}`}>{c.title}</Link>
                    <p className="text-sm text-fg-muted">
                      {[c.court_case_number || c.internal_ref, pick(lang, c.court_name_en || c.court_other, c.court_name_mr || c.court_other),
                        pick(lang, c.stage_name_en, c.stage_name_mr), c.client_names.join(", ")].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    {c.priority === "urgent" || c.priority === "high" ? <Badge tone="danger">{t(`cases.priority.${c.priority}`)}</Badge> : null}
                    <Badge tone={statusTone[c.status]}>{t(`cases.status.${c.status}`)}</Badge>
                    <span>{c.next_hearing_date ? t("cases.nextOn", { date: formatDate(c.next_hearing_date) }) : t("cases.noNextDate")}</span>
                  </div>
                </li>
              ))}
            </ul>
            <div className="mt-4 flex gap-2">
              <Button size="sm" variant="secondary" disabled={!cases.data.previous} onClick={() => setPage((p) => p - 1)}>{t("common.previous")}</Button>
              <Button size="sm" variant="secondary" disabled={!cases.data.next} onClick={() => setPage((p) => p + 1)}>{t("common.next")}</Button>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
