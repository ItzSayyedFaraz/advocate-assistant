import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { AppNotification, Paginated } from "../../lib/types";

export function NotificationsPage() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const list = useInfiniteQuery({
    queryKey: ["notifications", "list"],
    initialPageParam: 1,
    queryFn: ({ pageParam }) => api.get<Paginated<AppNotification>>(`/notifications/?page=${pageParam}`),
    getNextPageParam: (last, pages) => (last.next ? pages.length + 1 : undefined),
  });
  const prefs = useQuery({ queryKey: ["notifications", "prefs"], queryFn: () => api.get<{ email_hearing_reminders: boolean }>("/notifications/preferences/") });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["notifications"] });
  const read = useMutation({ mutationFn: (id: number) => api.post(`/notifications/${id}/read/`), onSuccess: refresh });
  const readAll = useMutation({ mutationFn: () => api.post("/notifications/read-all/"), onSuccess: refresh });
  const setPref = useMutation({
    mutationFn: (v: boolean) => api.patch("/notifications/preferences/", { email_hearing_reminders: v }),
    onSuccess: refresh,
  });
  const rows = list.data?.pages.flatMap((p) => p.results) ?? [];

  return (
    <div className="space-y-6">
      <PageHeader title={t("notifications.title")} />
      <Card>
        {prefs.data ? (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={prefs.data.email_hearing_reminders} disabled={setPref.isPending}
              onChange={(e) => setPref.mutate(e.target.checked)} />
            {t("notifications.emailPref")}
          </label>
        ) : null}
        {setPref.error ? <Alert tone="danger">{errorMessage(t, setPref.error)}</Alert> : null}
      </Card>
      <Card actions={rows.some((r) => !r.is_read) ? <Button size="sm" variant="secondary" onClick={() => readAll.mutate()}>{t("notifications.readAll")}</Button> : null}>
        {list.isPending ? <LoadingState label={t("common.loading")} /> : list.isError ? (
          <ErrorState message={errorMessage(t, list.error)} onRetry={() => void list.refetch()} retryLabel={t("common.retry")} />
        ) : rows.length === 0 ? <EmptyState title={t("notifications.empty")} /> : (
          <ul className="divide-y divide-border">
            {rows.map((n) => (
              <li key={n.id} className={`flex flex-wrap items-start justify-between gap-2 py-3 ${n.is_read ? "text-fg-muted" : ""}`}>
                <div>
                  <p className={n.is_read ? "" : "font-semibold"}>
                    {n.link ? <Link className="underline" to={n.link} onClick={() => !n.is_read && read.mutate(n.id)}>{n.title}</Link> : n.title}
                  </p>
                  <p className="text-sm">{n.body}</p>
                  <p className="text-xs text-fg-muted">{formatDate(n.created_at)}</p>
                </div>
                {!n.is_read ? <Button size="sm" variant="ghost" onClick={() => read.mutate(n.id)}>{t("notifications.markRead")}</Button> : null}
              </li>
            ))}
          </ul>
        )}
        {list.hasNextPage ? <Button variant="secondary" className="mt-3" onClick={() => void list.fetchNextPage()}>{t("audit.loadMore")}</Button> : null}
      </Card>
    </div>
  );
}
