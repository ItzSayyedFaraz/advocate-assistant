import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import type { AnswerFeedback, AnswerItem, FeedbackKind, ResearchMessageInfo } from "../../lib/types";

const STATEMENT_KINDS: FeedbackKind[] = ["useful_source", "wrong_source", "wrong_statement"];

function useMark(msg: ResearchMessageInfo) {
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["assistant", "session"] });
  const give = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post<AnswerFeedback>(`/ai/messages/${msg.public_id}/feedback/`, body),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: (id: string) => api.delete(`/ai/feedback/${id}/`), onSuccess: refresh });
  return { give, remove };
}

/** Marks on one statement: useful source / wrong source / wrong statement (one mark per statement). */
export function StatementFeedback({ msg, item }: { msg: ResearchMessageInfo; item: AnswerItem }) {
  const { t } = useTranslation();
  const { give, remove } = useMark(msg);
  if (msg.status !== "done" || item.part === undefined || item.position === undefined) return null;
  const mine = msg.my_feedback?.find((f) => f.part === item.part && f.position === item.position);
  const busy = give.isPending || remove.isPending;
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs" role="group" aria-label={t("assistant.feedback.groupLabel")}>
      <span className="text-fg-muted">{t("assistant.feedback.ask")}</span>
      {STATEMENT_KINDS.filter((k) => k !== "useful_source" || item.sources.length > 0).map((k) => {
        const active = mine?.kind === k;
        return (
          <Button key={k} size="sm" variant={active ? "primary" : "ghost"} aria-pressed={active} disabled={busy}
            onClick={() => (active && mine ? remove.mutate(mine.public_id) : give.mutate({ kind: k, part: item.part, position: item.position }))}>
            {t(`assistant.feedback.kinds.${k}`)}
          </Button>
        );
      })}
      {give.error ? <span className="text-danger">{errorMessage(t, give.error)}</span> : null}
    </div>
  );
}

/** "A law is missing" for the whole answer, plus the marks already given. */
export function MissingLawFeedback({ msg }: { msg: ResearchMessageInfo }) {
  const { t } = useTranslation();
  const { give, remove } = useMark(msg);
  const [act, setAct] = useState("");
  const [section, setSection] = useState("");
  if (msg.status !== "done") return null;
  const missing = (msg.my_feedback ?? []).filter((f) => f.kind === "missing_law");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    give.mutate({ kind: "missing_law", missing_act: act, missing_section: section }, { onSuccess: () => { setAct(""); setSection(""); } });
  };
  return (
    <details className="rounded-md border border-border p-3">
      <summary className="cursor-pointer text-sm font-semibold">{t("assistant.feedback.missingTitle")}</summary>
      <div className="mt-2 space-y-2">
        <p className="text-xs text-fg-muted">{t("assistant.feedback.privacy")}</p>
        {missing.length ? (
          <ul className="space-y-1 text-sm">
            {missing.map((f) => (
              <li key={f.public_id} className="flex items-center gap-2">
                <span>{f.missing_act}{f.missing_section ? `, ${t("assistant.section", { number: f.missing_section })}` : ""}</span>
                <Button size="sm" variant="ghost" onClick={() => remove.mutate(f.public_id)}>{t("common.remove")}</Button>
              </li>
            ))}
          </ul>
        ) : null}
        <form className="flex flex-wrap items-end gap-2" onSubmit={submit}>
          <TextField label={t("assistant.feedback.act")} value={act} onChange={(e) => setAct(e.target.value)} maxLength={120} />
          <TextField label={t("assistant.feedback.sectionNo")} value={section} onChange={(e) => setSection(e.target.value)} maxLength={40} />
          <Button type="submit" size="sm" disabled={give.isPending || act.trim().length < 2}>{t("assistant.feedback.add")}</Button>
        </form>
        {give.error ? <Alert tone="danger">{errorMessage(t, give.error)}</Alert> : null}
      </div>
    </details>
  );
}
