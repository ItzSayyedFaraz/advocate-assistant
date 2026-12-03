import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Badge, Card, PageHeader } from "../../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { cn } from "../../lib/cn";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { ReviewSummary } from "../../lib/types";
import { reviewKindLabel, reviewTone } from "./labels";

type Tab = "waiting" | "mine" | "decided";
const QUERY: Record<Tab, string> = {
  waiting: "status=open&mine=false",
  mine: "mine=true",
  decided: "status=approved,rejected,changes_requested,withdrawn&mine=false",
};

export function ReviewsPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>("waiting");
  const reviews = useQuery({ queryKey: ["reviews", tab], queryFn: () => api.get<ReviewSummary[]>(`/reviews/?${QUERY[tab]}`) });
  return (
    <div className="space-y-4">
      <PageHeader title={t("reviews.title")} description={t("reviews.description")} />
      <div role="tablist" aria-label={t("reviews.title")} className="flex w-fit gap-1 rounded-md border border-border p-1">
        {(Object.keys(QUERY) as Tab[]).map((id) => (
          <button key={id} type="button" role="tab" aria-selected={tab === id}
            className={cn("rounded px-3 py-1 text-sm", tab === id ? "bg-primary text-primary-fg" : "hover:bg-surface-muted")}
            onClick={() => setTab(id)}>{t(`reviews.tabs.${id}`)}</button>
        ))}
      </div>
      <Card>
        {reviews.isPending ? <LoadingState label={t("common.loading")} /> : reviews.isError ? (
          <ErrorState message={errorMessage(t, reviews.error)} onRetry={() => void reviews.refetch()} retryLabel={t("common.retry")} />
        ) : reviews.data.length === 0 ? <EmptyState title={t(`reviews.empty.${tab}`)} /> : (
          <ul className="divide-y divide-border">
            {reviews.data.map((r) => (
              <li key={r.public_id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <div className="min-w-0">
                  <Link className="font-semibold text-primary underline" to={`/app/reviews/${r.public_id}`}>{r.title}</Link>
                  <p className="text-sm text-fg-muted">{reviewKindLabel(t, r)} · {r.author_name} · {formatDate(r.created_at)}{r.case ? ` · ${r.case.title}` : ""}</p>
                </div>
                <Badge tone={reviewTone(r.status)}>{t(`reviews.status.${r.status}`)}</Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
