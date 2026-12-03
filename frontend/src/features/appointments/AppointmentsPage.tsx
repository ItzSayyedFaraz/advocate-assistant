import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Button } from "../../components/ui/Button";
import { Badge, Card, PageHeader } from "../../components/ui/Card";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import type { AppointmentInfo } from "../../lib/types";
import { STATUS_TONE } from "./status";


export function AppointmentsPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const [when, setWhen] = useState<"upcoming" | "past">("upcoming");
  const list = useQuery({ queryKey: ["appointments", when], queryFn: () => api.get<AppointmentInfo[]>(`/appointments/?when=${when}`) });
  const isAdvocate = me?.account_type === "advocate" || me?.account_type === "junior";
  return (
    <div className="space-y-4">
      <PageHeader title={t("appointments.title")} description={isAdvocate ? t("appointments.advocateDescription") : t("appointments.clientDescription")} />
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant={when === "upcoming" ? "primary" : "secondary"} aria-pressed={when === "upcoming"} onClick={() => setWhen("upcoming")}>{t("appointments.upcoming")}</Button>
        <Button size="sm" variant={when === "past" ? "primary" : "secondary"} aria-pressed={when === "past"} onClick={() => setWhen("past")}>{t("appointments.past")}</Button>
        {isAdvocate ? <Link className="self-center text-sm text-primary underline" to="/app/availability">{t("availability.title")}</Link> : null}
        {me?.account_type === "client" ? <Link className="self-center text-sm text-primary underline" to="/find">{t("nav.findAdvocate")}</Link> : null}
      </div>
      <Card>
        {list.isPending ? <LoadingState label={t("common.loading")} /> : list.isError ? (
          <ErrorState message={errorMessage(t, list.error)} onRetry={() => void list.refetch()} retryLabel={t("common.retry")} />
        ) : list.data.length === 0 ? <EmptyState title={when === "upcoming" ? t("appointments.noneUpcoming") : t("appointments.nonePast")} /> : (
          <AppointmentList items={list.data} />
        )}
      </Card>
    </div>
  );
}

export function AppointmentList({ items }: { items: AppointmentInfo[] }) {
  const { t } = useTranslation();
  return (
    <ul className="divide-y divide-border">
      {items.map((a) => (
        <li key={a.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
          <Link className="font-semibold text-primary underline" to={`/app/appointments/${a.public_id}`}>
            {formatDateTime(a.start)} · {a.my_role === "advocate" ? a.client.full_name : a.advocate.full_name}
          </Link>
          <span className="flex gap-1">
            <Badge>{t(`advocate.modes.${a.mode}`)}</Badge>
            <Badge tone={STATUS_TONE[a.status]}>{t(`appointments.status.${a.status}`)}</Badge>
          </span>
        </li>
      ))}
    </ul>
  );
}
