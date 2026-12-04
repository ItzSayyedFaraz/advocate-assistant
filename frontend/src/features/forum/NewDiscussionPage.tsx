import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { localName, useCourts } from "../../lib/reference";
import type { JudgmentSummary } from "../../lib/types";
import { topicName, useForumMe, type DiscussionDetail, type Headline } from "./forum";
import { ForumAccessNotice } from "./ForumPage";

const MAX_FILES = 3;

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

export function NewDiscussionPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const headlineId = params.get("headline") ?? "";
  const judgmentId = params.get("judgment") ?? "";
  const me = useForumMe();
  const courts = useCourts();
  const headlines = useQuery({
    queryKey: ["forum", "headlines"], enabled: Boolean(headlineId),
    queryFn: () => api.get<Headline[]>("/forum/headlines/"),
  });
  const judgment = useQuery({
    queryKey: ["research", "judgment", judgmentId], enabled: Boolean(judgmentId),
    queryFn: () => api.get<JudgmentSummary>(`/library/judgments/${judgmentId}/`),
  });
  const headline = headlines.data?.find((h) => h.public_id === headlineId);
  const [withPoll, setWithPoll] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [uploadError, setUploadError] = useState("");
  const create = useMutation({
    mutationFn: async (body: Record<string, unknown>) => {
      const d = await api.post<DiscussionDetail>("/forum/discussions/", body);
      for (const file of files) {
        const form = new FormData();
        form.append("file", file);
        try {
          await api.upload(`/forum/discussions/${d.public_id}/attachments/`, form);
        } catch (err) {
          setUploadError(`${file.name}: ${errorMessage(t, err)}`);
        }
      }
      return d;
    },
    onSuccess: (d) => void navigate(`/app/forum/discussions/${d.public_id}`),
  });

  if (me.isPending) return <LoadingState label={t("common.loading")} />;
  if (me.isError) return <ErrorState message={errorMessage(t, me.error)} />;
  if (!me.data.can_post) {
    return (
      <div className="space-y-4">
        <PageHeader title={t("forum.newDiscussion")} />
        <ForumAccessNotice me={me.data} />
      </div>
    );
  }

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    const text = (k: string) => String(data.get(k) ?? "").trim();
    create.mutate({
      topic: text("topic"), title: text("title"), body: text("body"), court: text("court"),
      tags: text("tags").split(",").map((s) => s.trim()).filter(Boolean),
      headline: headlineId || null, judgment: judgmentId || null,
      confirm_no_confidential: data.get("confirm") === "on",
      poll: withPoll ? {
        question: text("poll_question"),
        options: text("poll_options").split("\n").map((s) => s.trim()).filter(Boolean),
        closes_at: text("poll_closes") ? new Date(text("poll_closes")).toISOString() : null,
      } : null,
    });
  }

  const err = create.error;
  return (
    <div className="space-y-4">
      <PageHeader title={t("forum.newDiscussion")} />
      <ForumAccessNotice me={me.data} />
      {headline ? (
        <Card title={t("forum.aboutHeadline")}>
          <a href={headline.source_url} target="_blank" rel="noopener noreferrer nofollow" className="font-semibold underline">{headline.title}</a>
          <p className="text-xs text-fg-muted">{headline.source_name}</p>
        </Card>
      ) : null}
      {judgment.data ? (
        <Card title={t("forum.aboutJudgment")}>
          <p className="font-semibold">{judgment.data.case_name}</p>
          <p className="text-xs text-fg-muted">{judgment.data.court_name} · {judgment.data.neutral_citation || judgment.data.reported_citation}</p>
        </Card>
      ) : null}
      <Card>
        <form onSubmit={submit} className="space-y-4" noValidate>
          <SelectField label={t("forum.topic")} name="topic" defaultValue={headline ? "news" : ""} error={fieldError(err, "topic")}
            options={[{ value: "", label: t("common.choose") },
              ...me.data.topics.map((x) => ({ value: x.slug, label: topicName(x, i18n.resolvedLanguage) }))]} />
          <TextField label={t("forum.titleField")} name="title" maxLength={200} required error={fieldError(err, "title")}
            defaultValue={headline?.title ?? ""} />
          <TextAreaField label={t("forum.bodyField")} name="body" rows={8} required error={fieldError(err, "body")} />
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField label={t("forum.court")} name="court"
              options={[{ value: "", label: t("forum.noCourt") },
                ...(courts.data ?? []).map((c) => ({ value: c.code, label: localName(c, i18n.resolvedLanguage) }))]} />
            <TextField label={t("forum.tags")} name="tags" hint={t("forum.tagsHint")} />
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={withPoll} onChange={(e) => setWithPoll(e.target.checked)} />
            {t("forum.addPoll")}
          </label>
          {withPoll ? (
            <fieldset className="space-y-3 rounded-md border border-border p-3">
              <legend className="px-1 text-sm font-semibold">{t("forum.poll")}</legend>
              <TextField label={t("forum.pollQuestion")} name="poll_question" error={fieldError(err, "poll")} />
              <TextAreaField label={t("forum.pollOptions")} name="poll_options" rows={4} />
              <TextField label={t("forum.pollCloses")} name="poll_closes" type="datetime-local" />
            </fieldset>
          ) : null}
          <div>
            <label className="text-sm font-semibold" htmlFor="forum-files">{t("forum.attachments", { max: MAX_FILES })}</label>
            <input id="forum-files" type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.docx" className="mt-1 block text-sm"
              onChange={(e) => setFiles(Array.from(e.target.files ?? []).slice(0, MAX_FILES))} />
          </div>
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" name="confirm" className="mt-1" />
            <span>{t("forum.confirmNoConfidential")}</span>
          </label>
          {fieldError(err, "confirm_no_confidential") ? <p className="text-sm text-danger">{t("forum.confirmRequired")}</p> : null}
          {err && !(err instanceof ApiError && Object.keys(err.fieldErrors).length) ? <ErrorState message={errorMessage(t, err)} /> : null}
          {uploadError ? <Alert tone="warning">{uploadError}</Alert> : null}
          <Button type="submit" disabled={create.isPending}>{create.isPending ? t("common.saving") : t("forum.publish")}</Button>
        </form>
      </Card>
    </div>
  );
}
