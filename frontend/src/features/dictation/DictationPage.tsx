import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import type { CaseListItem, Paginated } from "../../lib/types";
import { DictationPanel } from "./DictationPanel";

/** Dictate anywhere, then turn the text into a new draft for a case. */
export function DictationPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const [caseId, setCaseId] = useState(params.get("case") ?? "");
  const [title, setTitle] = useState("");
  const [language, setLanguage] = useState("mr");
  const cases = useQuery({ queryKey: ["cases", "for-dictation"], queryFn: () => api.get<Paginated<CaseListItem>>("/cases/") });
  const create = useMutation({
    mutationFn: (text: string) => api.post<{ public_id: string }>(`/cases/${caseId}/drafts/`, { title, language, text }),
    onSuccess: (d) => navigate(`/app/drafts/${d.public_id}`),
  });
  const caseOptions = (cases.data?.results ?? []).map((c) => ({ value: c.public_id, label: c.court_case_number ? `${c.title} (${c.court_case_number})` : c.title }));

  return (
    <div className="space-y-4">
      <PageHeader title={t("dictation.title")} description={t("dictation.description")} />
      <DictationPanel defaultLang={language === "hi" ? "hi-IN" : language === "en" ? "en-IN" : "mr-IN"}>
        {(text) => (
          <Card title={t("dictation.newDraft")} className="w-full">
            <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); if (caseId && title.trim() && text.trim()) create.mutate(text); }}>
              <SelectField label={t("dictation.case")} value={caseId} onChange={(e) => setCaseId(e.target.value)}
                options={[{ value: "", label: cases.isPending ? t("common.loading") : t("dictation.chooseCase") }, ...caseOptions]} />
              <TextField label={t("drafts.draftTitle")} lang="mr" value={title} onChange={(e) => setTitle(e.target.value)} />
              <SelectField label={t("dictation.draftLanguage")} value={language} onChange={(e) => setLanguage(e.target.value)}
                options={[{ value: "mr", label: "मराठी" }, { value: "hi", label: "हिन्दी" }, { value: "en", label: "English" }]} />
              <div className="sm:col-span-3">
                <Button type="submit" disabled={!caseId || !title.trim() || !text.trim() || create.isPending}>{t("dictation.createDraft")}</Button>
              </div>
              {cases.isError ? <div className="sm:col-span-3"><Alert tone="danger">{errorMessage(t, cases.error)}</Alert></div> : null}
              {create.error ? <div className="sm:col-span-3"><Alert tone="danger">{errorMessage(t, create.error)}</Alert></div> : null}
            </form>
          </Card>
        )}
      </DictationPanel>
    </div>
  );
}
