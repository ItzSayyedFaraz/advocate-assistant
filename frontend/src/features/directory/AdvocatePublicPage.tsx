import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { dateInIndia, formatDate, formatINR, timeInIndia } from "../../lib/format";
import { useSiteConfig } from "../../lib/site";
import type { AppointmentInfo, ProblemInfo, PublicAdvocate, Slot } from "../../lib/types";
import { AdvocateFacts, DirectoryClosed } from "./FindAdvocatePage";

export function AdvocatePublicPage() {
  const site = useSiteConfig();
  const { t } = useTranslation();
  if (site.isPending) return <LoadingState label={t("common.loading")} />;
  if (!site.data?.public_directory) return <DirectoryClosed />;
  return <Profile />;
}

function Profile() {
  const { advocateId = "" } = useParams();
  const { t } = useTranslation();
  const profile = useQuery({ queryKey: ["public-advocate", advocateId], queryFn: () => api.get<PublicAdvocate>(`/directory/advocates/${advocateId}/`) });
  if (profile.isPending) return <LoadingState label={t("common.loading")} />;
  if (profile.isError) return <ErrorState message={errorMessage(t, profile.error)} onRetry={() => void profile.refetch()} retryLabel={t("common.retry")} />;
  const a = profile.data;
  return (
    <div className="space-y-4">
      <p><Link className="text-sm text-primary underline" to="/find">← {t("directory.backToList")}</Link></p>
      <PageHeader title={a.full_name} description={t("directory.factualNote")} />
      <Card>
        <div className="mb-3 flex flex-wrap gap-2">
          {a.verified ? <Badge tone="success">{t("directory.verified")}</Badge> : <Badge>{t("directory.notVerified")}</Badge>}
          <Badge>{t("directory.enrolment", { number: a.enrolment_number, date: formatDate(a.enrolment_date) })}</Badge>
        </div>
        <AdvocateFacts a={a} />
        {a.state_bar_council || a.bar_association || a.qualifications ? (
          <p className="mt-3 text-sm text-fg-muted">{[a.state_bar_council, a.bar_association, a.qualifications].filter(Boolean).join(" · ")}</p>
        ) : null}
        <p className="mt-3 text-sm">{a.consultation_fee ? t("directory.feeInfo", { fee: formatINR(Number(a.consultation_fee)) }) : t("directory.noPayments")}</p>
        <p className="mt-1 text-xs text-fg-muted">{t("directory.contactAfterAccept")}</p>
      </Card>
      <Booking advocate={a} />
    </div>
  );
}

function Booking({ advocate }: { advocate: PublicAdvocate }) {
  const { t } = useTranslation();
  const me = useMe().data;
  const [picked, setPicked] = useState<Slot | null>(null);
  const [mode, setMode] = useState("");
  const [held, setHeld] = useState<AppointmentInfo | null>(null);
  const slots = useQuery({ queryKey: ["slots", advocate.public_id], queryFn: () => api.get<Slot[]>(`/directory/advocates/${advocate.public_id}/slots/?days=14`) });
  const hold = useMutation({
    mutationFn: () => api.post<AppointmentInfo>("/appointments/hold/", { advocate: advocate.public_id, start: picked?.start, mode }),
    onSuccess: setHeld,
    onError: () => void slots.refetch(),
  });

  if (held) return <RequestForm appointment={held} advocate={advocate} onExpired={() => { setHeld(null); setPicked(null); void slots.refetch(); }} />;
  const byDay = new Map<string, Slot[]>();
  for (const s of slots.data ?? []) {
    const day = dateInIndia(s.start);
    byDay.set(day, [...(byDay.get(day) ?? []), s]);
  }
  const canBook = me?.account_type === "client";
  return (
    <Card title={t("booking.title")}>
      {slots.isPending ? <LoadingState label={t("common.loading")} /> : slots.isError ? (
        <ErrorState message={errorMessage(t, slots.error)} onRetry={() => void slots.refetch()} retryLabel={t("common.retry")} />
      ) : byDay.size === 0 ? <EmptyState title={t("booking.noSlots")} /> : (
        <div className="space-y-3">
          <p className="text-sm text-fg-muted">{t("booking.pickTime")}</p>
          {[...byDay.entries()].map(([day, list]) => (
            <div key={day}>
              <p className="text-sm font-semibold">{formatDate(day)}</p>
              <div role="group" aria-label={formatDate(day)} className="mt-1 flex flex-wrap gap-2">
                {list.map((s) => (
                  <button key={s.start} type="button" aria-pressed={picked?.start === s.start}
                    onClick={() => { setPicked(s); setMode(s.modes[0] ?? ""); }}
                    className={`rounded-md border px-3 py-1 text-sm ${picked?.start === s.start ? "border-primary bg-primary/10 font-semibold" : "border-border"}`}>
                    {timeInIndia(s.start)}
                  </button>
                ))}
              </div>
            </div>
          ))}
          {picked ? (
            <div className="flex flex-wrap items-end gap-3 border-t border-border pt-3">
              <SelectField label={t("booking.mode")} value={mode} onChange={(e) => setMode(e.target.value)}
                options={picked.modes.map((m) => ({ value: m, label: t(`advocate.modes.${m}`) }))} />
              {canBook ? (
                <Button disabled={hold.isPending || !mode} onClick={() => hold.mutate()}>{t("booking.continue", { time: `${formatDate(dateInIndia(picked.start))} ${timeInIndia(picked.start)}` })}</Button>
              ) : me ? <Alert>{t("booking.clientsOnly")}</Alert> : (
                <p className="text-sm">
                  <Link className="font-semibold text-primary underline" to="/login" state={{ from: `/advocates/${advocate.public_id}` }}>{t("booking.loginToBook")}</Link>{" "}
                  {t("booking.or")} <Link className="text-primary underline" to="/signup">{t("booking.signup")}</Link>
                </p>
              )}
            </div>
          ) : null}
          {hold.error ? <Alert tone="danger">{errorMessage(t, hold.error)}</Alert> : null}
        </div>
      )}
    </Card>
  );
}

function useSecondsLeft(until: string | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return until ? Math.max(0, Math.round((new Date(until).getTime() - now) / 1000)) : 0;
}

function RequestForm({ appointment, advocate, onExpired }: { appointment: AppointmentInfo; advocate: PublicAdvocate; onExpired: () => void }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [note, setNote] = useState("");
  const [problem, setProblem] = useState("");
  const problems = useQuery({ queryKey: ["my-problems"], queryFn: () => api.get<ProblemInfo[]>("/me/problems/") });
  const left = useSecondsLeft(appointment.hold_expires_at);
  const send = useMutation({
    mutationFn: () => api.post<AppointmentInfo>(`/appointments/${appointment.public_id}/request/`, { note, ...(problem ? { problem } : {}) }),
    onSuccess: (a) => navigate(`/app/appointments/${a.public_id}`),
  });
  const when = `${formatDate(dateInIndia(appointment.start))} ${timeInIndia(appointment.start)}`;
  return (
    <Card title={t("booking.requestTitle", { name: advocate.full_name })}>
      <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); send.mutate(); }}>
        <p className="text-sm"><strong>{when}</strong> · {t(`advocate.modes.${appointment.mode}`)}</p>
        <p role="timer" className={`text-sm ${left < 60 ? "text-danger" : "text-fg-muted"}`}>
          {left > 0 ? t("booking.heldFor", { minutes: Math.floor(left / 60), seconds: String(left % 60).padStart(2, "0") }) : t("booking.holdOver")}
        </p>
        <TextAreaField label={t("booking.note")} lang="mr" rows={4} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
        {problems.data?.length ? (
          <SelectField label={t("booking.shareProblem")} value={problem} onChange={(e) => setProblem(e.target.value)}
            options={[{ value: "", label: t("booking.dontShare") }, ...problems.data.map((p) => ({ value: p.public_id, label: `${formatDate(p.created_at)} · ${p.text.slice(0, 60)}` }))]} />
        ) : null}
        <p className="text-xs text-fg-muted">{t("booking.shareNote")}</p>
        {appointment.fee_display ? <p className="text-sm">{t("directory.feeInfo", { fee: formatINR(Number(appointment.fee_display)) })}</p> : null}
        {send.error ? <Alert tone="danger">{errorMessage(t, send.error)}</Alert> : null}
        <div className="flex gap-2">
          {left > 0 ? <Button type="submit" disabled={send.isPending}>{t("booking.send")}</Button> : null}
          <Button variant="ghost" onClick={onExpired}>{left > 0 ? t("booking.chooseAnother") : t("booking.pickAgain")}</Button>
        </div>
      </form>
    </Card>
  );
}
