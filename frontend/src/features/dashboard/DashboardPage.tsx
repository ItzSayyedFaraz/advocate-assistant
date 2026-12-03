import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState, EmptyState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { isOwner, useMe } from "../../lib/auth";
import { amount, pick, useCaseTypes } from "../../lib/cases";
import { errorMessage } from "../../lib/errors";
import { firstOfMonthInIndia, formatDate, formatINR, todayInIndia } from "../../lib/format";
import { localName, useCourts } from "../../lib/reference";
import type { Dashboard, HearingRow, Member } from "../../lib/types";
import { ClientDashboard } from "../client/ClientDashboard";
import { AppHomePage } from "../home/AppHomePage";

function Stat({ label, value, to }: { label: string; value: string | number; to?: string }) {
  const body = (
    <>
      <p className="text-sm text-fg-muted">{label}</p>
      <p className="text-2xl font-semibold">{value}</p>
    </>
  );
  return to ? <Link to={to} className="rounded-[var(--radius-card)] border border-border bg-surface p-4 hover:bg-surface-muted">{body}</Link>
    : <div className="rounded-[var(--radius-card)] border border-border bg-surface p-4">{body}</div>;
}

function HearingList({ rows, empty }: { rows: HearingRow[]; empty: string }) {
  const { i18n } = useTranslation();
  if (!rows.length) return <EmptyState title={empty} />;
  return (
    <ul className="divide-y divide-border">
      {rows.map((h) => (
        <li key={h.hearing} className="py-2">
          <Link className="font-semibold text-primary underline" to={`/app/cases/${h.case.public_id}`}>{h.case.title}</Link>
          <p className="text-sm text-fg-muted">
            {[formatDate(h.hearing_date), h.case.court_case_number || h.case.internal_ref, pick(i18n.resolvedLanguage, h.case.court_name_en, h.case.court_name_mr), h.purpose].filter(Boolean).join(" · ")}
          </p>
        </li>
      ))}
    </ul>
  );
}

function NotYet({ title }: { title: string }) {
  const { t } = useTranslation();
  return <Card title={title}><p className="text-sm text-fg-muted">{t("dashboard.notYet")}</p></Card>;
}

export function DashboardPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.resolvedLanguage;
  const me = useMe().data;
  const active = me?.membership?.status === "active";
  const [from, setFrom] = useState(firstOfMonthInIndia());
  const [to, setTo] = useState(todayInIndia());
  const [court, setCourt] = useState("");
  const [caseType, setCaseType] = useState("");
  const [member, setMember] = useState("");
  const qs = new URLSearchParams({ from, to, ...(court ? { court } : {}), ...(caseType ? { case_type: caseType } : {}), ...(member ? { member } : {}) });
  const dash = useQuery({ queryKey: ["dashboard", qs.toString()], queryFn: () => api.get<Dashboard>(`/dashboard/?${qs.toString()}`), enabled: active });
  const courts = useCourts();
  const types = useCaseTypes();
  const members = useQuery({ queryKey: ["chamber", "members"], queryFn: () => api.get<Member[]>("/chambers/current/members/"), enabled: active && isOwner(me) });
  if (!me) return null;
  if (me?.account_type === "client") return <ClientDashboard />;
  if (!active) return <AppHomePage />;

  return (
    <div className="space-y-6">
      <PageHeader title={t("home.welcomeUser", { name: me.full_name })} description={me.membership?.chamber.name} />
      <Card>
        <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
          <TextField label={t("dashboard.from")} type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          <TextField label={t("dashboard.to")} type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          <SelectField label={t("cases.court")} value={court} onChange={(e) => setCourt(e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(courts.data ?? []).map((c) => ({ value: c.code, label: localName(c, lang) }))]} />
          <SelectField label={t("cases.caseType")} value={caseType} onChange={(e) => setCaseType(e.target.value)}
            options={[{ value: "", label: t("common.all") }, ...(types.data ?? []).map((ct) => ({ value: String(ct.id), label: pick(lang, ct.name_en, ct.name_mr) }))]} />
          {members.data ? (
            <SelectField label={t("dashboard.junior")} value={member} onChange={(e) => setMember(e.target.value)}
              options={[{ value: "", label: t("common.all") }, ...members.data.filter((m) => m.role !== "owner").map((m) => ({ value: m.public_id, label: m.full_name }))]} />
          ) : null}
        </div>
      </Card>
      {dash.isPending ? <LoadingState label={t("common.loading")} /> : dash.isError ? (
        <ErrorState message={errorMessage(t, dash.error)} onRetry={() => void dash.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <Stat label={t("dashboard.total")} value={dash.data.counts.total} to="/app/cases" />
            <Stat label={t("cases.status.active")} value={dash.data.counts.active} to="/app/cases?status=active" />
            <Stat label={t("cases.status.pending")} value={dash.data.counts.pending} to="/app/cases?status=pending" />
            <Stat label={t("cases.status.disposed")} value={dash.data.counts.disposed} to="/app/cases?status=disposed" />
            <Stat label={t("dashboard.disposedInPeriod")} value={dash.data.counts.disposed_in_period} />
          </div>
          {dash.data.finance ? (
            <div className="grid gap-3 sm:grid-cols-3">
              <Stat label={t("dashboard.receivedInPeriod")} value={formatINR(amount(dash.data.finance.received_in_period))} />
              <Stat label={t("ledger.outstanding")} value={formatINR(amount(dash.data.finance.outstanding))} />
              <Stat label={t("dashboard.agreedTotal")} value={formatINR(amount(dash.data.finance.agreed_total))} />
            </div>
          ) : null}
          <div className="grid gap-6 lg:grid-cols-2">
            <Card title={t("dashboard.hearingsToday")}><HearingList rows={dash.data.hearings_today} empty={t("dashboard.noHearingsToday")} /></Card>
            <Card title={t("dashboard.overdue", { count: dash.data.overdue_diary.count })}>
              <p className="mb-2 text-sm text-fg-muted">{t("dashboard.overdueHint")}</p>
              <HearingList rows={dash.data.overdue_diary.items} empty={t("dashboard.noOverdue")} />
            </Card>
            <Card title={t("dashboard.next7")}><HearingList rows={dash.data.hearings_next_7_days} empty={t("dashboard.noUpcoming")} /></Card>
            <Card title={t("dashboard.outcomes")}>
              <dl className="grid grid-cols-2 gap-2 text-sm">
                {(["allowed", "dismissed", "settled", "withdrawn", "other"] as const).map((o) => (
                  <div key={o} className="flex justify-between gap-2"><dt>{t(`cases.outcome.${o}`)}</dt><dd className="font-semibold">{dash.data.outcomes[o]}</dd></div>
                ))}
              </dl>
            </Card>
            <Card title={t("dashboard.tasksToday")} actions={<Link className="text-sm text-primary underline" to="/app/tasks">{t("dashboard.allTasks")}</Link>}>
              <p className="mb-2 text-sm text-fg-muted">{t("dashboard.tasksSummary", { today: dash.data.tasks_today.due_today, overdue: dash.data.tasks_today.overdue })}</p>
              {dash.data.tasks_today.items.length === 0 ? <p className="text-sm text-fg-muted">{t("dashboard.noTasksToday")}</p> : (
                <ul className="divide-y divide-border text-sm">
                  {dash.data.tasks_today.items.map((x) => (
                    <li key={x.public_id} className="py-2">
                      <Link className="font-semibold text-primary underline" to={`/app/tasks/${x.public_id}`}>{x.title}</Link>
                      <span className="text-fg-muted"> · {formatDate(x.deadline)} · {x.assignee_name}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <Card title={t("dashboard.pendingReviews", { count: dash.data.pending_reviews.count })} actions={<Link className="text-sm text-primary underline" to="/app/reviews">{t("dashboard.allReviews")}</Link>}>
              {dash.data.pending_reviews.items.length === 0 ? <p className="text-sm text-fg-muted">{t("dashboard.noPendingReviews")}</p> : (
                <ul className="divide-y divide-border text-sm">
                  {dash.data.pending_reviews.items.map((r) => (
                    <li key={r.public_id} className="py-2">
                      <Link className="font-semibold text-primary underline" to={`/app/reviews/${r.public_id}`}>{r.title}</Link>
                      <span className="text-fg-muted"> · {r.kind === "action" ? t(`reviews.actions.${r.action}`) : t(`reviews.kinds.${r.kind}`)} · {r.author_name}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
            <NotYet title={t("dashboard.appointmentsToday")} />
          </div>
          <Card title={t("dashboard.recent")}>
            {dash.data.recent_activity.length === 0 ? <EmptyState title={t("timeline.empty")} /> : (
              <ul className="space-y-1 text-sm">
                {dash.data.recent_activity.map((a, i) => (
                  <li key={i}>
                    {formatDate(a.created_at)} · <Link className="text-primary underline" to={`/app/cases/${a.case.public_id}`}>{a.case.title}</Link> · {t(`timeline.${a.kind}`, { defaultValue: a.kind, next: "", status: "", outcome: "", amount: "", receipt: "", client: "", channel: "", stage: "" })} — {a.actor_name}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}
