import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Alert, Badge } from "../../components/ui/Card";
import { LoadingState } from "../../components/ui/StateViews";
import { formatDate } from "../../lib/format";
import type { AnswerItem, AnswerNote, AnswerPart, AnswerSource, ClaimLabel, ResearchMessageInfo } from "../../lib/types";
import { MissingLawFeedback, StatementFeedback } from "./AnswerFeedback";

const PARTS: AnswerPart[] = ["facts", "missing", "issues", "sections", "judgments", "counter", "next"];
const TONE: Record<ClaimLabel, "success" | "info" | "warning" | "danger"> = {
  verified_source: "success", ai_summary: "info", no_source_found: "warning", source_missing: "danger",
};

export function LabelBadge({ label }: { label: ClaimLabel }) {
  const { t } = useTranslation();
  return <Badge tone={TONE[label]}>{t(`assistant.labels.${label}`)}</Badge>;
}

function SourceHeading({ s }: { s: AnswerSource }) {
  const { t } = useTranslation();
  if (s.kind === "section") {
    return (
      <Link className="font-semibold text-primary underline" to={`/app/research/acts/${s.act.code}/sections/${encodeURIComponent(s.number)}`}>
        {s.act.short_title}, {t("assistant.section", { number: s.number })}{s.heading ? ` – ${s.heading}` : ""}
      </Link>
    );
  }
  if (s.kind === "judgment") {
    const j = s.judgment;
    const cite = j.neutral_citation || j.reported_citation || j.case_number;
    return (
      <span>
        <Link className="font-semibold text-primary underline" to={`/app/research/judgments/${j.public_id}#p-${s.paragraph}`}>{j.case_name}</Link>
        <span className="text-fg-muted"> · {[cite, j.court_name, j.decision_date ? formatDate(j.decision_date) : t("assistant.dateNotGiven")].filter(Boolean).join(" · ")} · {t("assistant.para", { number: s.paragraph })}{s.label ? ` (${t("assistant.printedAs", { label: s.label })})` : ""}</span>
      </span>
    );
  }
  if (s.kind === "document") {
    return (
      <Link className="font-semibold text-primary underline" to={`/app/research/documents/${s.document.public_id}#p-${s.paragraph}`}>
        {s.document.title} · {t("assistant.para", { number: s.paragraph })}
      </Link>
    );
  }
  if (s.kind === "case") {
    return <span className="font-semibold">{t("assistant.caseFile", { title: s.document.title, version: s.version, part: s.part })}</span>;
  }
  return null;
}

export function SourceCard({ s }: { s: AnswerSource }) {
  const { t } = useTranslation();
  if (s.missing) return <p className="text-sm text-danger">{t("assistant.sourceMissing")}</p>;
  if (s.hidden || s.kind === "unknown") return <p className="text-sm text-fg-muted">{t("assistant.sourceHidden")}</p>;
  return (
    <div className="space-y-1 rounded-md border border-border bg-surface-muted p-3 text-sm">
      <SourceHeading s={s} />
      <blockquote className="max-h-60 overflow-y-auto whitespace-pre-wrap border-l-4 border-primary/40 pl-3 leading-relaxed">{s.text}</blockquote>
      {"attribution" in s ? (
        <p className="text-xs text-fg-muted">{t("assistant.attribution", { name: s.attribution.name, licence: s.attribution.licence })}</p>
      ) : <p className="text-xs text-fg-muted">{t("assistant.fromCaseFile")}</p>}
      {s.changed ? <p className="text-xs text-warning">{t("assistant.changed")}</p> : null}
    </div>
  );
}

function Item({ item, part, msg }: { item: AnswerItem; part: AnswerPart; msg: ResearchMessageInfo }) {
  const { t } = useTranslation();
  return (
    <li className="space-y-2 py-2">
      <div className="flex flex-wrap items-start gap-2">
        <LabelBadge label={item.label} />
        {item.text ? <p className="flex-1 text-sm">{item.text}</p> : null}
      </div>
      {item.text && (part === "sections" || part === "judgments") ? <p className="text-xs text-fg-muted">{t("assistant.whyIsAiSummary")}</p> : null}
      {item.sources.map((s, i) => <SourceCard key={i} s={s} />)}
      <StatementFeedback msg={msg} item={item} />
    </li>
  );
}

function Note({ note }: { note: AnswerNote }) {
  const { t } = useTranslation();
  const tone = note.code === "no_source" || note.code === "injection_warning" || note.code === "ai_failed" || note.code === "ai_unreadable" ? "warning" : "info";
  return (
    <Alert tone={tone} {...(tone === "warning" ? { role: "alert" as const } : {})}>
      <span>{t(`assistant.notes.${note.code}`, { act: note.act, number: note.number, date: note.date ? formatDate(note.date) : "", title: note.title })}</span>
      {note.source ? <div className="mt-2"><SourceCard s={note.source} /></div> : null}
    </Alert>
  );
}

export function AnswerView({ msg }: { msg: ResearchMessageInfo }) {
  const { t } = useTranslation();
  if (msg.status === "pending" || msg.status === "running") {
    return (
      <div className="space-y-2">
        <LoadingState label={t("assistant.working")} />
        <p className="text-center text-xs text-fg-muted">{t("assistant.workingHint")}</p>
      </div>
    );
  }
  if (msg.status === "failed") return <Alert tone="danger" role="alert">{msg.error || t("assistant.failed")}</Alert>;
  const empty = PARTS.every((p) => !msg.parts[p]?.length);
  return (
    <div className="space-y-4">
      <p className="text-xs text-fg-muted">
        {msg.mode === "ai" ? t("assistant.answeredBy", { model: msg.model }) : t("assistant.sourcesOnly")}
        {msg.seconds ? ` · ${t("assistant.took", { seconds: Math.round(msg.seconds) })}` : ""}
      </p>
      {msg.notes.map((n, i) => <Note key={i} note={n} />)}
      {msg.removed_count ? <Alert tone="warning">{t("assistant.removed", { count: msg.removed_count })}</Alert> : null}
      {PARTS.filter((p) => msg.parts[p]?.length).map((p) => (
        <section key={p} aria-label={t(`assistant.parts.${p}`)}>
          <h3 className="text-base font-semibold">{t(`assistant.parts.${p}`)}</h3>
          <ul className="divide-y divide-border">{msg.parts[p].map((item, i) => <Item key={i} item={item} part={p} msg={msg} />)}</ul>
        </section>
      ))}
      {empty && !msg.notes.some((n) => n.code === "no_source") ? <p className="text-sm text-fg-muted">{t("assistant.nothingShown")}</p> : null}
      {msg.other_sources.length ? (
        <details className="rounded-md border border-border p-3">
          <summary className="cursor-pointer text-sm font-semibold">{t("assistant.otherSources", { count: msg.other_sources.length })}</summary>
          <div className="mt-2 space-y-2">{msg.other_sources.map((s, i) => <SourceCard key={i} s={s} />)}</div>
        </details>
      ) : null}
      <MissingLawFeedback msg={msg} />
    </div>
  );
}
