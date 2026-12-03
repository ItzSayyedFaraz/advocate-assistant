import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatINR } from "../../lib/format";
import { SPOKEN_LANGUAGES, localName, useCourts, usePracticeAreas } from "../../lib/reference";
import { useSiteConfig } from "../../lib/site";
import type { DirectoryPage, PublicAdvocate } from "../../lib/types";

const FILTERS = ["district", "practice_area", "court", "language", "mode", "min_experience", "verified", "available_within", "q"] as const;

/** Shown instead of the directory while it is switched off (legal review pending). */
export function DirectoryClosed() {
  const { t } = useTranslation();
  return (
    <div className="max-w-2xl space-y-4">
      <PageHeader title={t("directory.title")} />
      <Alert>{t("directory.closed")}</Alert>
      <p className="text-sm"><Link className="text-primary underline" to="/how-it-works">{t("info.how.title")}</Link></p>
    </div>
  );
}

export function FindAdvocatePage() {
  const site = useSiteConfig();
  const { t } = useTranslation();
  if (site.isPending) return <LoadingState label={t("common.loading")} />;
  if (!site.data?.public_directory) return <DirectoryClosed />;
  return <Directory />;
}

function Directory() {
  const { t, i18n } = useTranslation();
  const [params, setParams] = useSearchParams();
  const areas = usePracticeAreas();
  const courts = useCourts();
  const query = new URLSearchParams();
  FILTERS.forEach((f) => { const v = params.get(f); if (v) query.set(f, v); });
  if (params.get("page")) query.set("page", params.get("page")!);
  const list = useQuery({
    queryKey: ["directory", query.toString()],
    queryFn: () => api.get<DirectoryPage>(`/directory/advocates/?${query.toString()}`),
    placeholderData: keepPreviousData,
  });
  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value); else next.delete(key);
    next.delete("page");
    setParams(next, { replace: true });
  };
  const districts = [...new Set((courts.data ?? []).map((c) => c.district).filter(Boolean))].sort();
  const page = Number(params.get("page") ?? 1);
  const pages = list.data ? Math.max(1, Math.ceil(list.data.count / list.data.page_size)) : 1;

  return (
    <div className="space-y-4">
      <PageHeader title={t("directory.title")} description={t("directory.description")} />
      <Card>
        <form className="grid gap-3 sm:grid-cols-3 lg:grid-cols-4" onSubmit={(e) => e.preventDefault()} aria-label={t("directory.filters")}>
          <SelectField label={t("directory.district")} value={params.get("district") ?? ""} onChange={(e) => set("district", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...districts.map((d) => ({ value: d, label: d }))]} />
          <SelectField label={t("directory.practiceArea")} value={params.get("practice_area") ?? ""} onChange={(e) => set("practice_area", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(areas.data ?? []).map((a) => ({ value: a.code, label: localName(a, i18n.resolvedLanguage) }))]} />
          <SelectField label={t("directory.court")} value={params.get("court") ?? ""} onChange={(e) => set("court", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(courts.data ?? []).map((c) => ({ value: c.code, label: localName(c, i18n.resolvedLanguage) }))]} />
          <SelectField label={t("directory.language")} value={params.get("language") ?? ""} onChange={(e) => set("language", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...SPOKEN_LANGUAGES.map((l) => ({ value: l, label: t(`spokenLanguages.${l}`) }))]} />
          <SelectField label={t("directory.mode")} value={params.get("mode") ?? ""} onChange={(e) => set("mode", e.target.value)}
            options={[{ value: "", label: t("common.all") }, { value: "online", label: t("advocate.modes.online") }, { value: "in_person", label: t("advocate.modes.in_person") }]} />
          <SelectField label={t("directory.experience")} value={params.get("min_experience") ?? ""} onChange={(e) => set("min_experience", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...[2, 5, 10, 15, 20].map((y) => ({ value: String(y), label: t("directory.atLeastYears", { count: y }) }))]} />
          <SelectField label={t("directory.available")} value={params.get("available_within") ?? ""} onChange={(e) => set("available_within", e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...[3, 7, 14].map((d) => ({ value: String(d), label: t("directory.withinDays", { count: d }) }))]} />
          <TextField label={t("directory.name")} value={params.get("q") ?? ""} onChange={(e) => set("q", e.target.value)} />
          <label className="flex items-center gap-2 text-sm sm:col-span-3 lg:col-span-4">
            <input type="checkbox" checked={params.get("verified") === "true"} onChange={(e) => set("verified", e.target.checked ? "true" : "")} />
            {t("directory.verifiedOnly")}
          </label>
        </form>
      </Card>
      <p className="text-xs text-fg-muted">{t("directory.orderNote")}</p>
      {list.isPending ? <LoadingState label={t("common.loading")} /> : list.isError ? (
        <ErrorState message={errorMessage(t, list.error)} onRetry={() => void list.refetch()} retryLabel={t("common.retry")} />
      ) : list.data.results.length === 0 ? <EmptyState title={t("directory.none")} /> : (
        <>
          <p className="text-sm text-fg-muted" aria-live="polite">{t("directory.found", { count: list.data.count })}</p>
          <ul className="grid gap-3 md:grid-cols-2">
            {list.data.results.map((a) => <AdvocateCard key={a.public_id} a={a} />)}
          </ul>
          {pages > 1 ? (
            <div className="flex items-center gap-2">
              <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page - 1)); setParams(n); }}>{t("common.previous")}</Button>
              <span className="text-sm">{t("directory.pageOf", { page, pages })}</span>
              <Button size="sm" variant="secondary" disabled={page >= pages} onClick={() => { const n = new URLSearchParams(params); n.set("page", String(page + 1)); setParams(n); }}>{t("common.next")}</Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

export function AdvocateFacts({ a }: { a: PublicAdvocate }) {
  const { t, i18n } = useTranslation();
  return (
    <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
      <dt className="text-fg-muted">{t("directory.experienceLabel")}</dt>
      <dd>{a.years_of_experience !== null ? t("directory.yearsSinceEnrolment", { count: a.years_of_experience }) : "—"}</dd>
      <dt className="text-fg-muted">{t("directory.practiceAreas")}</dt>
      <dd>{a.practice_areas.map((p) => localName(p, i18n.resolvedLanguage)).join(", ") || "—"}</dd>
      <dt className="text-fg-muted">{t("directory.courts")}</dt>
      <dd>{[...a.courts.map((c) => localName(c, i18n.resolvedLanguage)), a.other_courts].filter(Boolean).join(", ") || "—"}</dd>
      <dt className="text-fg-muted">{t("directory.languages")}</dt>
      <dd>{a.languages.map((l) => t(`spokenLanguages.${l}`, { defaultValue: l })).join(", ") || "—"}</dd>
      <dt className="text-fg-muted">{t("directory.office")}</dt>
      <dd>{[a.city, a.district !== a.city ? a.district : "", a.state].filter(Boolean).join(", ")}</dd>
      <dt className="text-fg-muted">{t("directory.consultation")}</dt>
      <dd>
        {a.consultation_modes.map((m) => t(`advocate.modes.${m}`)).join(", ") || "—"}
        {a.consultation_fee ? ` · ${t("directory.fee", { fee: formatINR(Number(a.consultation_fee)) })}` : ""}
      </dd>
    </dl>
  );
}

function AdvocateCard({ a }: { a: PublicAdvocate }) {
  const { t, i18n } = useTranslation();
  const reason = [
    a.practice_areas[0] ? t("directory.reasonArea", { area: localName(a.practice_areas[0], i18n.resolvedLanguage) }) : "",
    a.district ? t("directory.reasonPlace", { place: a.district }) : "",
  ].filter(Boolean).join(" · ");
  return (
    <li className="space-y-2 rounded-[var(--radius-card)] border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link className="text-lg font-semibold text-primary underline" to={`/advocates/${a.public_id}`}>{a.full_name}</Link>
        {a.verified ? <Badge tone="success">{t("directory.verified")}</Badge> : <Badge>{t("directory.notVerified")}</Badge>}
      </div>
      {reason ? <p className="text-sm">{reason}</p> : null}
      <AdvocateFacts a={a} />
      <Link className="inline-block rounded-md bg-primary px-3 py-1.5 text-sm font-semibold text-primary-fg" to={`/advocates/${a.public_id}`}>{t("directory.viewAndBook")}</Link>
    </li>
  );
}
