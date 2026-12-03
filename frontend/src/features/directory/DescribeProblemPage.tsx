import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { localName, useCourts, usePracticeAreas } from "../../lib/reference";
import { useSiteConfig } from "../../lib/site";
import type { ProblemInfo, TriageResult } from "../../lib/types";
import { DictationPanel } from "../dictation/DictationPanel";
import { DirectoryClosed } from "./FindAdvocatePage";

export function DescribeProblemPage() {
  const site = useSiteConfig();
  const { t } = useTranslation();
  if (site.isPending) return <LoadingState label={t("common.loading")} />;
  if (!site.data?.public_directory) return <DirectoryClosed />;
  return <Describe />;
}

function Describe() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const me = useMe().data;
  const areas = usePracticeAreas();
  const courts = useCourts();
  const [text, setText] = useState("");
  const [language, setLanguage] = useState(i18n.resolvedLanguage === "en" ? "en" : "mr");
  const [speak, setSpeak] = useState(false);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const suggest = useMutation({
    mutationFn: () => api.post<TriageResult>("/directory/triage/", { text, language }),
    onSuccess: (r) => setAnswers({ type: r.practice_areas[0] ?? "", where: r.district }),
  });
  const save = useMutation({
    mutationFn: () => api.post<ProblemInfo>("/me/problems/", { text, language, district: answers.where ?? "", answers }),
  });
  const r = suggest.data;
  const districts = [...new Set((courts.data ?? []).map((c) => c.district).filter(Boolean))].sort();
  const areaName = (code: string) => {
    const a = areas.data?.find((x) => x.code === code);
    return a ? localName(a, i18n.resolvedLanguage) : code;
  };
  const showAdvocates = () => {
    const q = new URLSearchParams();
    if (answers.type) q.set("practice_area", answers.type);
    if (answers.where) q.set("district", answers.where);
    if (answers.mode) q.set("mode", answers.mode);
    navigate(`/find?${q.toString()}`);
  };

  return (
    <div className="max-w-3xl space-y-4">
      <PageHeader title={t("describe.title")} description={t("describe.description")} />
      <Alert tone="warning">{t("describe.disclaimer")}</Alert>
      <Card>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); if (text.trim()) suggest.mutate(); }}>
          <SelectField label={t("describe.language")} value={language} onChange={(e) => setLanguage(e.target.value)}
            options={[{ value: "mr", label: "मराठी" }, { value: "hi", label: "हिन्दी" }, { value: "en", label: "English" }]} />
          <TextAreaField label={t("describe.yourProblem")} lang={language} rows={6} maxLength={4000} value={text}
            onChange={(e) => setText(e.target.value)} placeholder={t("describe.placeholder")} />
          <p className="text-xs text-fg-muted">{t("describe.privacy")}</p>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" disabled={!text.trim() || suggest.isPending}>{t("describe.suggest")}</Button>
            <Button variant="secondary" onClick={() => setSpeak(!speak)}>🎤 {t("describe.speak")}</Button>
          </div>
        </form>
        {speak ? (
          <div className="mt-3">
            <DictationPanel defaultLang={language === "hi" ? "hi-IN" : language === "en" ? "en-IN" : "mr-IN"} insertLabel={t("describe.useText")}
              onInsert={(said) => { setText((prev) => (prev ? `${prev}\n${said}` : said)); setSpeak(false); }} onClose={() => setSpeak(false)} />
          </div>
        ) : null}
        {suggest.error ? <div className="mt-3"><Alert tone="danger">{errorMessage(t, suggest.error)}</Alert></div> : null}
      </Card>

      {r ? (
        <Card title={t("describe.suggestions")}>
          <div className="space-y-4">
            {r.practice_areas.length ? (
              <p>{t("describe.suggestedAreas", { areas: r.practice_areas.map(areaName).join(", ") })}</p>
            ) : <p>{t("describe.noArea")}</p>}
            <div className="grid gap-3 sm:grid-cols-2">
              {r.follow_up.map((q) => (
                <div key={q.key}>
                  {q.kind === "district" ? (
                    <SelectField label={q.question} value={answers.where ?? ""} onChange={(e) => setAnswers({ ...answers, where: e.target.value })}
                      options={[{ value: "", label: t("common.choose") }, ...districts.map((d) => ({ value: d, label: d }))]} />
                  ) : q.kind === "date" ? (
                    <TextField label={q.question} type="month" value={answers.when ?? ""} onChange={(e) => setAnswers({ ...answers, when: e.target.value })} />
                  ) : q.kind === "practice_area" ? (
                    <SelectField label={q.question} value={answers.type ?? ""} onChange={(e) => setAnswers({ ...answers, type: e.target.value })}
                      options={[{ value: "", label: t("common.choose") }, ...(areas.data ?? []).map((a) => ({ value: a.code, label: localName(a, i18n.resolvedLanguage) }))]} />
                  ) : (
                    <SelectField label={q.question} value={answers.mode ?? ""} onChange={(e) => setAnswers({ ...answers, mode: e.target.value })}
                      options={[{ value: "", label: t("describe.either") }, { value: "in_person", label: t("advocate.modes.in_person") }, { value: "online", label: t("advocate.modes.online") }]} />
                  )}
                </div>
              ))}
            </div>
            <Alert tone="warning">{r.disclaimer}</Alert>
            <div className="flex flex-wrap gap-2">
              <Button onClick={showAdvocates}>{t("describe.showAdvocates")}</Button>
              {me?.account_type === "client" ? (
                <Button variant="secondary" disabled={save.isPending || save.isSuccess} onClick={() => save.mutate()}>{t("describe.save")}</Button>
              ) : !me ? <Link className="self-center text-sm text-primary underline" to="/login" state={{ from: "/describe" }}>{t("describe.loginToSave")}</Link> : null}
            </div>
            {save.isSuccess ? <Alert tone="success">{t("describe.saved")}</Alert> : null}
            {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
          </div>
        </Card>
      ) : null}
    </div>
  );
}
