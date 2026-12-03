import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { SelectField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { isOwner, useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDate } from "../../lib/format";
import type { AuditEvent, Paginated } from "../../lib/types";
import { useActiveMembers } from "../tasks/tasks";

const FILTERS = ["", "auth", "chamber", "member", "invite", "verification", "advocate_profile", "file", "task", "review", "record", "document", "draft"] as const;

function formatTime(iso: string): string {
  const d = new Date(iso);
  return `${formatDate(d)} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

export function AuditPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const [filter, setFilter] = useState<string>("");
  const [member, setMember] = useState<string>("");
  const owner = isOwner(me);
  const members = useActiveMembers(owner);
  const events = useInfiniteQuery({
    queryKey: ["chamber", "audit", filter, member],
    initialPageParam: 1,
    queryFn: ({ pageParam }) =>
      api.get<Paginated<AuditEvent>>(`/chambers/current/audit/?page=${pageParam}${filter ? `&action=${filter}` : ""}${member ? `&member=${member}` : ""}`),
    getNextPageParam: (last, pages) => (last.next ? pages.length + 1 : undefined),
    enabled: owner,
  });
  if (!me) return null;
  if (!owner) return <Alert>{t("audit.ownerOnly")}</Alert>;
  const rows = events.data?.pages.flatMap((p) => p.results) ?? [];

  return (
    <div className="space-y-6">
      <PageHeader title={t("audit.title")} description={t("audit.description")} />
      <Card>
        <div className="mb-4 grid max-w-xl gap-3 sm:grid-cols-2">
          <SelectField label={t("audit.filter")} value={filter} onChange={(e) => setFilter(e.target.value)}
            options={FILTERS.map((f) => ({ value: f, label: t(`audit.filters.${f || "all"}`) }))} />
          <SelectField label={t("audit.memberFilter")} value={member} onChange={(e) => setMember(e.target.value)}
            options={[{ value: "", label: t("audit.everyone") }, ...(members.data ?? []).map((m) => ({ value: m.public_id, label: m.full_name }))]} />
        </div>
        {events.isPending ? <LoadingState label={t("common.loading")} /> : events.isError ? (
          <ErrorState message={errorMessage(t, events.error)} onRetry={() => void events.refetch()} retryLabel={t("common.retry")} />
        ) : rows.length === 0 ? <EmptyState title={t("audit.empty")} /> : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-fg-muted">
                  <tr><th className="py-2 pr-4">{t("audit.when")}</th><th className="py-2 pr-4">{t("audit.who")}</th><th className="py-2">{t("audit.what")}</th></tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {rows.map((e) => (
                    <tr key={e.id}>
                      <td className="py-2 pr-4 whitespace-nowrap">{formatTime(e.created_at)}</td>
                      <td className="py-2 pr-4">{e.actor_name ?? t("audit.system")}</td>
                      <td className="py-2">{t(`audit.actions.${e.action.replace(".", "_")}`, { defaultValue: e.action })}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {events.hasNextPage ? (
              <Button variant="secondary" className="mt-4" disabled={events.isFetchingNextPage} onClick={() => void events.fetchNextPage()}>
                {t("audit.loadMore")}
              </Button>
            ) : null}
          </>
        )}
      </Card>
    </div>
  );
}
