import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Badge, Card, PageHeader } from "../../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import type { ThreadInfo } from "../../lib/types";
import { ChatPanel } from "./ChatPanel";

export function MessagesPage() {
  const { threadId } = useParams();
  const { t } = useTranslation();
  const threads = useQuery({ queryKey: ["chats"], queryFn: () => api.get<ThreadInfo[]>("/chats/"), refetchInterval: 15_000 });
  const current = threads.data?.find((x) => x.public_id === threadId);
  return (
    <div className="space-y-4">
      <PageHeader title={t("chat.title")} description={t("chat.description")} />
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
        <Card title={t("chat.conversations")}>
          {threads.isPending ? <LoadingState label={t("common.loading")} /> : threads.isError ? (
            <ErrorState message={errorMessage(t, threads.error)} onRetry={() => void threads.refetch()} retryLabel={t("common.retry")} />
          ) : threads.data.length === 0 ? <EmptyState title={t("chat.none")} /> : (
            <ul className="divide-y divide-border">
              {threads.data.map((th) => (
                <li key={th.public_id} className="py-2">
                  <Link className={`block rounded px-2 py-1 ${th.public_id === threadId ? "bg-primary/10" : ""}`} to={`/app/messages/${th.public_id}`}>
                    <span className="flex items-center justify-between gap-2">
                      <strong>{th.other.full_name}</strong>
                      {th.unread ? <Badge tone="warning">{t("chat.unread", { count: th.unread })}</Badge> : null}
                    </span>
                    <span className="block text-xs text-fg-muted">{t("chat.forAppointment", { when: formatDateTime(th.appointment.start) })}</span>
                    {th.last_message ? <span className="block truncate text-sm" lang="mr">{th.last_message}</span> : null}
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title={current ? current.other.full_name : t("chat.pick")}>
          {threadId ? (
            <>
              {current ? <p className="mb-2 text-sm"><Link className="text-primary underline" to={`/app/appointments/${current.appointment.public_id}`}>{t("chat.openAppointment")}</Link></p> : null}
              <ChatPanel key={threadId} threadId={threadId} />
            </>
          ) : <p className="text-sm text-fg-muted">{t("chat.pickHint")}</p>}
        </Card>
      </div>
    </div>
  );
}
