import type { EventInput } from "@fullcalendar/core";
import dayGridPlugin from "@fullcalendar/daygrid";
import listPlugin from "@fullcalendar/list";
import FullCalendar from "@fullcalendar/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { api } from "../../lib/api";
import { pick } from "../../lib/cases";
import { errorMessage } from "../../lib/errors";
import type { CalendarEvent } from "../../lib/types";

export function CalendarPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.resolvedLanguage ?? "en";
  const navigate = useNavigate();
  const [error, setError] = useState<unknown>(null);

  return (
    <div className="space-y-4">
      <PageHeader title={t("calendar.title")} description={t("calendar.description")} />
      {error ? <Alert tone="danger">{errorMessage(t, error)}</Alert> : null}
      <Card>
        <FullCalendar
          plugins={[dayGridPlugin, listPlugin]}
          initialView="dayGridMonth"
          locale={lang === "mr" ? "mr" : "en-GB"}
          firstDay={1}
          height="auto"
          headerToolbar={{ left: "prev,next today", center: "title", right: "dayGridMonth,dayGridWeek,listWeek" }}
          buttonText={{ today: t("calendar.today"), month: t("calendar.month"), week: t("calendar.week"), list: t("calendar.list") }}
          noEventsText={t("calendar.noEvents")}
          events={(info, success, failure) => {
            const start = info.startStr.slice(0, 10);
            const end = info.endStr.slice(0, 10);
            api.get<{ events: CalendarEvent[] }>(`/calendar/?start=${start}&end=${end}`)
              .then((r) => {
                setError(null);
                success(r.events.map((e): EventInput => e.type === "task" ? {
                  id: e.id, start: e.date, allDay: true,
                  title: `✓ ${e.title}${e.assignee_name ? ` · ${e.assignee_name}` : ""}`,
                  extendedProps: { link: `/app/tasks/${e.task}` },
                  backgroundColor: e.is_done ? "var(--color-fg-muted)" : "var(--color-warning)",
                  borderColor: "transparent",
                } : {
                  id: e.id, start: e.date, allDay: true,
                  title: `${e.title}${e.purpose ? ` · ${e.purpose}` : ""}`,
                  extendedProps: { link: `/app/cases/${e.case}`, court: pick(lang, e.court_name_en, e.court_name_mr) },
                  backgroundColor: e.is_recorded ? "var(--color-success)" : "var(--color-primary)",
                  borderColor: "transparent",
                }));
              })
              .catch((err: unknown) => { setError(err); failure(err instanceof Error ? err : new Error("calendar")); });
          }}
          eventClick={(arg) => { void navigate(String(arg.event.extendedProps.link)); }}
        />
      </Card>
      <p className="text-sm text-fg-muted">{t("calendar.later")}</p>
    </div>
  );
}
