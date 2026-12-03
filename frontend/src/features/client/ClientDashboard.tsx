import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import { useSiteConfig } from "../../lib/site";
import type { ClientDashboardData, SignedLink } from "../../lib/types";
import { AppointmentList } from "../appointments/AppointmentsPage";
import { formatSize } from "../files/fileUtils";

/** Client home: appointments, messages, files advocates sent (B2.5). */
export function ClientDashboard() {
  const { t } = useTranslation();
  const me = useMe().data;
  const site = useSiteConfig();
  const data = useQuery({ queryKey: ["client-dashboard"], queryFn: () => api.get<ClientDashboardData>("/client/dashboard/"), refetchInterval: 30_000 });
  const open = useMutation({
    mutationFn: (id: string) => api.get<SignedLink>(`/chat-messages/${id}/link/`),
    onSuccess: (link) => window.location.assign(link.url),
  });
  if (data.isPending) return <LoadingState label={t("common.loading")} />;
  if (data.isError) return <ErrorState message={errorMessage(t, data.error)} onRetry={() => void data.refetch()} retryLabel={t("common.retry")} />;
  const d = data.data;
  return (
    <div className="space-y-4">
      <PageHeader title={t("clientHome.title", { name: me?.full_name ?? "" })} description={t("clientHome.description")} />
      {site.data?.public_directory ? (
        <p className="flex flex-wrap gap-3">
          <Link className="rounded-md bg-primary px-4 py-2 font-semibold text-primary-fg" to="/find">{t("nav.findAdvocate")}</Link>
          <Link className="rounded-md border border-border px-4 py-2 font-semibold" to="/describe">{t("nav.describe")}</Link>
        </p>
      ) : <Alert>{t("directory.closed")}</Alert>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title={t("clientHome.upcoming")}>
          {d.upcoming.length ? <AppointmentList items={d.upcoming} /> : <EmptyState title={t("appointments.noneUpcoming")} />}
        </Card>
        <Card title={t("clientHome.messages")} actions={d.unread_messages ? <Badge tone="warning">{t("chat.unread", { count: d.unread_messages })}</Badge> : undefined}>
          {d.threads.length ? (
            <ul className="divide-y divide-border text-sm">
              {d.threads.map((th) => (
                <li key={th.public_id} className="py-2">
                  <Link className="text-primary underline" to={`/app/messages/${th.public_id}`}>{th.other.full_name}</Link>
                  {th.unread ? <Badge tone="warning">{t("chat.unread", { count: th.unread })}</Badge> : null}
                  {th.last_message ? <span className="block truncate text-fg-muted" lang="mr">{th.last_message}</span> : null}
                </li>
              ))}
            </ul>
          ) : <EmptyState title={t("chat.none")} />}
        </Card>
        <Card title={t("clientHome.sharedFiles")}>
          {d.shared_files.length ? (
            <ul className="divide-y divide-border text-sm">
              {d.shared_files.map((f) => (
                <li key={f.message} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>{f.name} · {formatSize(f.size)} · {f.from} · {formatDateTime(f.created_at)}</span>
                  <button type="button" className="text-primary underline" disabled={open.isPending} onClick={() => open.mutate(f.message)}>{t("files.download")}</button>
                </li>
              ))}
            </ul>
          ) : <EmptyState title={t("clientHome.noFiles")} />}
          {open.error ? <Alert tone="danger">{errorMessage(t, open.error)}</Alert> : null}
        </Card>
        <Card title={t("clientHome.past")}>
          {d.past.length ? <AppointmentList items={d.past} /> : <EmptyState title={t("appointments.nonePast")} />}
        </Card>
      </div>
      <p className="text-xs text-fg-muted">{t("clientHome.hearingsLater")}</p>
    </div>
  );
}
