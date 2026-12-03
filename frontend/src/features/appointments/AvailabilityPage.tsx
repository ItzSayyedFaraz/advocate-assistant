import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import type { AvailabilityInfo, AvailabilityRuleInfo } from "../../lib/types";

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6];

export function AvailabilityPage() {
  const { t } = useTranslation();
  const current = useQuery({ queryKey: ["availability"], queryFn: () => api.get<AvailabilityInfo>("/me/availability/") });
  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader title={t("availability.title")} description={t("availability.description")} />
      {current.isPending ? <LoadingState label={t("common.loading")} /> : current.isError ? (
        <ErrorState message={errorMessage(t, current.error)} onRetry={() => void current.refetch()} retryLabel={t("common.retry")} />
      ) : <AvailabilityForm initial={current.data} />}
    </div>
  );
}

function AvailabilityForm({ initial }: { initial: AvailabilityInfo }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const strip = (r: AvailabilityRuleInfo) => ({ ...r, start_time: r.start_time.slice(0, 5), end_time: r.end_time.slice(0, 5) });
  const [rules, setRules] = useState<AvailabilityRuleInfo[]>(initial.rules.map(strip));
  const [daysOff, setDaysOff] = useState(initial.days_off);
  const [offDate, setOffDate] = useState("");
  const [offNote, setOffNote] = useState("");
  const save = useMutation({
    mutationFn: () => api.put<AvailabilityInfo>("/me/availability/", { rules, days_off: daysOff }),
    onSuccess: (v) => { qc.setQueryData(["availability"], v); setRules(v.rules.map(strip)); setDaysOff(v.days_off); },
  });
  const update = (i: number, patch: Partial<AvailabilityRuleInfo>) => setRules(rules.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const toggleMode = (i: number, m: string) => {
    const modes = rules[i]!.modes.includes(m) ? rules[i]!.modes.filter((x) => x !== m) : [...rules[i]!.modes, m];
    update(i, { modes });
  };
  return (
    <>
      <Card title={t("availability.weekly")}>
        <p className="mb-3 text-sm text-fg-muted">{t("availability.weeklyHint")}</p>
        {rules.length === 0 ? <p className="mb-3 text-sm">{t("availability.none")}</p> : null}
        <ul className="space-y-3">
          {rules.map((r, i) => (
            <li key={i} className="grid items-end gap-2 rounded-md border border-border p-2 sm:grid-cols-6">
              <SelectField label={t("availability.day")} value={String(r.weekday)} onChange={(e) => update(i, { weekday: Number(e.target.value) })}
                options={WEEKDAYS.map((d) => ({ value: String(d), label: t(`availability.weekdays.${d}`) }))} />
              <TextField label={t("availability.from")} type="time" value={r.start_time} onChange={(e) => update(i, { start_time: e.target.value })} />
              <TextField label={t("availability.to")} type="time" value={r.end_time} onChange={(e) => update(i, { end_time: e.target.value })} />
              <SelectField label={t("availability.slot")} value={String(r.slot_minutes)} onChange={(e) => update(i, { slot_minutes: Number(e.target.value) })}
                options={[15, 20, 30, 45, 60, 90].map((m) => ({ value: String(m), label: t("availability.minutes", { count: m }) }))} />
              <fieldset className="text-sm">
                <legend className="font-semibold">{t("availability.modes")}</legend>
                {["in_person", "online"].map((m) => (
                  <label key={m} className="flex items-center gap-1">
                    <input type="checkbox" checked={r.modes.includes(m)} onChange={() => toggleMode(i, m)} />{t(`advocate.modes.${m}`)}
                  </label>
                ))}
              </fieldset>
              <Button size="sm" variant="ghost" onClick={() => setRules(rules.filter((_, j) => j !== i))}>{t("common.remove")}</Button>
            </li>
          ))}
        </ul>
        <Button className="mt-3" size="sm" variant="secondary"
          onClick={() => setRules([...rules, { weekday: 0, start_time: "17:00", end_time: "19:00", slot_minutes: 30, modes: ["in_person", "online"] }])}>
          {t("availability.add")}
        </Button>
      </Card>
      <Card title={t("availability.daysOff")}>
        <ul className="mb-3 space-y-1 text-sm">
          {daysOff.map((d) => (
            <li key={d.date} className="flex items-center justify-between gap-2">
              <span>{d.date}{d.note ? ` — ${d.note}` : ""}</span>
              <Button size="sm" variant="ghost" onClick={() => setDaysOff(daysOff.filter((x) => x.date !== d.date))}>{t("common.remove")}</Button>
            </li>
          ))}
        </ul>
        <div className="flex flex-wrap items-end gap-2">
          <TextField label={t("availability.date")} type="date" value={offDate} onChange={(e) => setOffDate(e.target.value)} />
          <TextField label={t("availability.note")} value={offNote} onChange={(e) => setOffNote(e.target.value)} />
          <Button size="sm" variant="secondary" disabled={!offDate || daysOff.some((d) => d.date === offDate)}
            onClick={() => { setDaysOff([...daysOff, { date: offDate, note: offNote }]); setOffDate(""); setOffNote(""); }}>{t("availability.addDayOff")}</Button>
        </div>
      </Card>
      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      {save.isSuccess ? <Alert tone="success">{t("common.saved")}</Alert> : null}
      <Button disabled={save.isPending} onClick={() => save.mutate()}>{t("common.save")}</Button>
    </>
  );
}
