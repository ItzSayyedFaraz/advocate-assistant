import { useMutation, useQuery, useQueryClient, type UseMutationResult } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import type { AISettingsInfo, AITestResult, ChatProviderKey, EvalRunInfo, FeedInfo, FeedKind, IngestRunInfo, SyncSettings } from "../../lib/types";
import { ResearchNav } from "./shared";

const HOURS = Array.from({ length: 24 }, (_, h) => h);
const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6];
const DOC_TYPES = ["rules", "notification", "circular", "report", "form", "other"] as const;

export function LibraryAdminPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  if (me && me.account_type !== "admin") return <Alert tone="warning">{t("research.admin.onlyAdmins")}</Alert>;
  return (
    <div className="space-y-4">
      <PageHeader title={t("research.admin.title")} description={t("research.admin.description")} />
      <ResearchNav />
      <SyncSettingsCard />
      <FeedsCard />
      <UploadCard />
      <AISettingsCard />
      <EvalCard />
      <RunsCard />
    </div>
  );
}

function SyncSettingsCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["library-admin", "settings"], queryFn: () => api.get<SyncSettings>("/library/admin/settings/") });
  const [autoSync, setAutoSync] = useState<boolean | null>(null); // shown at once, server confirms
  const save = useMutation({
    mutationFn: (body: Partial<SyncSettings>) => api.patch<SyncSettings>("/library/admin/settings/", body),
    onError: () => setAutoSync(null),
    onSuccess: (saved) => {
      qc.setQueryData(["library-admin", "settings"], saved);
      setAutoSync(null);
      void qc.invalidateQueries({ queryKey: ["library-admin", "feeds"] });
    },
  });
  return (
    <Card title={t("research.admin.syncSettings")}>
      {q.isPending ? <LoadingState label={t("common.loading")} /> : q.isError ? (
        <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <div className="space-y-3">
          <label className="flex items-center gap-2 text-sm font-semibold">
            <input type="checkbox" checked={autoSync ?? q.data.auto_sync}
              onChange={(e) => { setAutoSync(e.target.checked); save.mutate({ auto_sync: e.target.checked }); }} />
            {t("research.admin.autoSync")}
          </label>
          <p className="text-sm text-fg-muted">{t("research.admin.autoSyncHint")}</p>
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField label={t("research.admin.dailyHour")} value={String(q.data.daily_hour)}
              onChange={(e) => save.mutate({ daily_hour: Number(e.target.value) })}
              options={HOURS.map((h) => ({ value: String(h), label: `${String(h).padStart(2, "0")}:00` }))} />
            <SelectField label={t("research.admin.weeklyDay")} value={String(q.data.weekly_weekday)}
              onChange={(e) => save.mutate({ weekly_weekday: Number(e.target.value) })}
              options={WEEKDAYS.map((d) => ({ value: String(d), label: t(`research.admin.weekdays.${d}`) }))} />
          </div>
          {save.isError ? <Alert tone="danger" role="alert">{errorMessage(t, save.error)}</Alert> : null}
          {save.isSuccess ? <p role="status" className="text-sm text-success">{t("research.admin.saved")}</p> : null}
        </div>
      )}
    </Card>
  );
}

function FeedsCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const feeds = useQuery({
    queryKey: ["library-admin", "feeds"],
    queryFn: () => api.get<FeedInfo[]>("/library/admin/feeds/"),
    refetchInterval: (query) => (query.state.data?.some((f) => f.busy) ? 5000 : false),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["library-admin"] });
  const update = useMutation({ mutationFn: ({ id, body }: { id: string; body: Partial<FeedInfo> }) => api.patch(`/library/admin/feeds/${id}/`, body), onSuccess: refresh });
  const sync = useMutation({ mutationFn: (id: string) => api.post(`/library/admin/feeds/${id}/sync/`, {}), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (id: string) => api.delete(`/library/admin/feeds/${id}/`), onSuccess: refresh });
  const [adding, setAdding] = useState(false);
  return (
    <Card title={t("research.admin.sources")} actions={<Button size="sm" onClick={() => setAdding((v) => !v)}>{t("research.admin.addSource")}</Button>}>
      <p className="mb-3 text-sm text-fg-muted">{t("research.admin.sourcesHint")}</p>
      {adding ? <AddFeedForm onDone={() => { setAdding(false); refresh(); }} /> : null}
      {[update, sync, remove].map((m, i) => m.isError ? <Alert key={i} tone="danger" role="alert">{errorMessage(t, m.error)}</Alert> : null)}
      {feeds.isPending ? <LoadingState label={t("common.loading")} /> : feeds.isError ? (
        <ErrorState message={errorMessage(t, feeds.error)} onRetry={() => void feeds.refetch()} retryLabel={t("common.retry")} />
      ) : feeds.data.length === 0 ? <EmptyState title={t("research.admin.noSources")} /> : (
        <ul className="divide-y divide-border">
          {feeds.data.map((f) => (
            <li key={f.public_id} className="space-y-2 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold">{f.name}</span>
                <Badge>{t(`research.admin.kinds.${f.kind}`)}</Badge>
                {!f.enabled ? <Badge tone="warning">{t("research.admin.paused")}</Badge> : null}
                {f.busy ? <Badge tone="info">{t("research.admin.syncing")}</Badge> : null}
              </div>
              <p className="text-xs text-fg-muted">
                {f.last_synced_at ? t("research.admin.lastSynced", { date: formatDateTime(f.last_synced_at) }) : t("research.admin.neverSynced")}
                {f.next_sync ? ` · ${t("research.admin.nextSync", { date: formatDateTime(f.next_sync) })}` : ""}
                {f.last_run ? ` · ${t(`research.admin.status.${f.last_run.status}`)}: +${f.last_run.added}, ↻${f.last_run.updated}, =${f.last_run.skipped}, ✕${f.last_run.failed}` : ""}
              </p>
              {f.last_run?.message ? <p className="text-xs text-warning">{f.last_run.message}</p> : null}
              <div className="flex flex-wrap items-end gap-2">
                <SelectField label={t("research.admin.schedule")} value={f.schedule}
                  onChange={(e) => update.mutate({ id: f.public_id, body: { schedule: e.target.value as FeedInfo["schedule"] } })}
                  options={(["manual", "daily", "weekly"] as const).map((s) => ({ value: s, label: t(`research.admin.schedules.${s}`) }))} />
                <Button size="sm" variant="secondary" onClick={() => update.mutate({ id: f.public_id, body: { enabled: !f.enabled } })}>
                  {f.enabled ? t("research.admin.pause") : t("research.admin.resume")}
                </Button>
                <Button size="sm" onClick={() => sync.mutate(f.public_id)} disabled={f.busy || sync.isPending}>{t("research.admin.syncNow")}</Button>
                <Button size="sm" variant="danger" onClick={() => { if (window.confirm(t("research.admin.confirmRemove"))) remove.mutate(f.public_id); }}>
                  {t("research.admin.remove")}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function AddFeedForm({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation();
  const [kind, setKind] = useState<FeedKind>("hc_judgments");
  const [court, setCourt] = useState("27_1");
  const [year, setYear] = useState("current");
  const [benches, setBenches] = useState<string[]>([]);
  const courts = useQuery({ queryKey: ["library-admin", "courts"], queryFn: () => api.get<{ code: string; name: string }[]>("/library/admin/courts/") });
  const find = useMutation({
    mutationFn: () => api.get<{ benches: string[] }>(`/library/admin/benches/?court=${court}&year=${year === "current" ? new Date().getFullYear() : year}`),
    onSuccess: (r) => setBenches(r.benches),
  });
  const create = useMutation({ mutationFn: (body: object) => api.post("/library/admin/feeds/", body), onSuccess: onDone });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget).entries()) as Record<string, string>;
    const config: Record<string, unknown> = kind === "act"
      ? { code: f.code, url: f.url, info: { short_title: f.short_title, year: Number(f.act_year), status: f.act_status, level: f.level, state: f.state } }
      : { year, ...(kind === "hc_judgments" ? { court, bench: f.bench } : {}) };
    create.mutate({ name: f.name, kind, config, schedule: f.schedule, mode: f.mode, per_run_limit: Number(f.per_run_limit) });
  }
  return (
    <form className="mb-4 space-y-3 rounded-md border border-border p-3" onSubmit={submit}>
      <div className="grid gap-3 sm:grid-cols-2">
        <SelectField label={t("research.admin.kind")} value={kind} onChange={(e) => setKind(e.target.value as FeedKind)}
          options={(["sc_judgments", "hc_judgments", "act"] as const).map((k) => ({ value: k, label: t(`research.admin.kinds.${k}`) }))} />
        <TextField label={t("research.admin.name")} name="name" required maxLength={200} />
      </div>
      {kind !== "act" ? (
        <div className="grid gap-3 sm:grid-cols-3">
          {kind === "hc_judgments" ? (
            <SelectField label={t("research.admin.court")} value={court} onChange={(e) => { setCourt(e.target.value); setBenches([]); }}
              options={(courts.data ?? []).map((c) => ({ value: c.code, label: c.name }))} />
          ) : null}
          <TextField label={t("research.admin.year")} value={year} onChange={(e) => setYear(e.target.value)} hint={t("research.admin.yearHint")} />
          {kind === "hc_judgments" ? (
            <div className="space-y-1">
              {benches.length ? (
                <SelectField label={t("research.admin.bench")} name="bench" options={benches.map((b) => ({ value: b, label: b }))} />
              ) : <TextField label={t("research.admin.bench")} name="bench" />}
              <Button size="sm" variant="ghost" onClick={() => find.mutate()} disabled={find.isPending}>{t("research.admin.findBenches")}</Button>
              {find.isError ? <p className="text-xs text-danger">{errorMessage(t, find.error)}</p> : null}
            </div>
          ) : null}
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-3">
          <TextField label={t("research.admin.actCode")} name="code" required hint={t("research.admin.actCodeHint")} />
          <TextField label={t("research.admin.actUrl")} name="url" type="url" required hint={t("research.admin.actUrlHint")} className="sm:col-span-2" />
          <TextField label={t("research.admin.shortTitle")} name="short_title" />
          <TextField label={t("research.admin.year")} name="act_year" inputMode="numeric" />
          <SelectField label={t("research.admin.actStatus")} name="act_status" options={[{ value: "in_force", label: t("research.inForce") }, { value: "repealed", label: t("research.repealed") }]} />
          <SelectField label={t("research.actLevel")} name="level" options={[{ value: "central", label: t("research.central") }, { value: "state", label: t("research.stateLaw") }]} />
          <TextField label={t("research.state")} name="state" />
        </div>
      )}
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField label={t("research.admin.schedule")} name="schedule" defaultValue="manual"
          options={(["manual", "daily", "weekly"] as const).map((s) => ({ value: s, label: t(`research.admin.schedules.${s}`) }))} />
        <SelectField label={t("research.admin.mode")} name="mode" defaultValue="new_only"
          options={(["new_only", "full_check"] as const).map((m) => ({ value: m, label: t(`research.admin.modes.${m}`) }))} />
        <TextField label={t("research.admin.perRun")} name="per_run_limit" type="number" min={1} max={5000} defaultValue={200} />
      </div>
      {create.isError ? <Alert tone="danger" role="alert">{errorMessage(t, create.error)}</Alert> : null}
      <Button type="submit" disabled={create.isPending}>{t("research.admin.saveSource")}</Button>
    </form>
  );
}

function UploadCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [kind, setKind] = useState<"document" | "act" | "judgment">("document");
  const up = useMutation({
    mutationFn: (body: FormData) => api.upload<IngestRunInfo>("/library/admin/uploads/", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["library-admin"] }),
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    for (const [k, v] of [...fd.entries()]) if (v === "") fd.delete(k);
    fd.set("kind", kind);
    up.mutate(fd, { onSuccess: () => (e.target as HTMLFormElement).reset() });
  }
  return (
    <Card title={t("research.admin.addMaterial")}>
      <p className="mb-3 text-sm text-fg-muted">{t("research.admin.addMaterialHint")}</p>
      <form className="space-y-3" onSubmit={submit}>
        <div className="grid gap-3 sm:grid-cols-3">
          <SelectField label={t("research.admin.materialKind")} value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}
            options={(["document", "act", "judgment"] as const).map((k) => ({ value: k, label: t(`research.admin.materialKinds.${k}`) }))} />
          <TextField label={t("research.admin.pdfFile")} name="file" type="file" accept="application/pdf" required />
          <TextField label={t("research.admin.titleField")} name="title" required maxLength={500} />
          <TextField label={t("research.admin.licenceField")} name="licence" required maxLength={100} hint={t("research.admin.licenceHint")} />
          <TextField label={t("research.admin.originField")} name="origin_note" required maxLength={300} hint={t("research.admin.originHint")} />
          <TextField label={t("research.admin.sourceUrl")} name="source_url" type="url" />
          <SelectField label={t("research.language")} name="language" options={[{ value: "en", label: "English" }, { value: "hi", label: "हिन्दी" }, { value: "mr", label: "मराठी" }, { value: "other", label: t("research.admin.otherLanguage") }]} />
          <TextField label={t("research.state")} name="state" />
          {kind === "document" ? (
            <>
              <SelectField label={t("research.docType")} name="doc_type" options={DOC_TYPES.map((d) => ({ value: d, label: t(`research.docTypes.${d}`) }))} />
              <TextField label={t("research.authority")} name="authority" />
              <TextField label={t("research.admin.reference")} name="reference" />
              <TextField label={t("research.admin.issuedDate")} name="issued_date" type="date" />
            </>
          ) : kind === "act" ? (
            <>
              <TextField label={t("research.admin.actCode")} name="code" required hint={t("research.admin.actCodeHint")} />
              <TextField label={t("research.admin.year")} name="year" inputMode="numeric" required />
              <SelectField label={t("research.actLevel")} name="level" options={[{ value: "central", label: t("research.central") }, { value: "state", label: t("research.stateLaw") }]} />
              <SelectField label={t("research.admin.actStatus")} name="act_status" options={[{ value: "in_force", label: t("research.inForce") }, { value: "repealed", label: t("research.repealed") }]} />
            </>
          ) : (
            <>
              <SelectField label={t("research.courtLevel")} name="court_level" options={[{ value: "high", label: t("research.high") }, { value: "supreme", label: t("research.supreme") }]} />
              <TextField label={t("research.court")} name="court_name" required />
              <TextField label={t("research.admin.decisionDate")} name="decision_date" type="date" />
              <TextField label={t("research.citation")} name="citation" />
              <TextField label={t("research.caseName")} name="case_number" />
              <TextField label={t("research.judge")} name="judges" />
            </>
          )}
        </div>
        {up.isError ? <Alert tone="danger" role="alert">{errorMessage(t, up.error)}</Alert> : null}
        {up.isSuccess ? <p role="status" className="text-sm text-success">{t("research.admin.uploadQueued")}</p> : null}
        <Button type="submit" disabled={up.isPending}>{t("research.admin.upload")}</Button>
      </form>
    </Card>
  );
}

const CHAT_PROVIDERS = ["none", "ollama", "sarvam", "openai", "anthropic", "bedrock"] as const;
const KEY_ENV: Partial<Record<ChatProviderKey, string>> = { sarvam: "SARVAM_API_KEY", openai: "OPENAI_COMPAT_API_KEY", anthropic: "ANTHROPIC_API_KEY" };
const KEY_NAME: Partial<Record<ChatProviderKey, string>> = { sarvam: "Sarvam", openai: "OpenAI-compatible", anthropic: "Anthropic" };

function KeyStatus({ info, provider }: { info: AISettingsInfo; provider: AISettingsInfo["llm_provider"] }) {
  const { t } = useTranslation();
  if (provider === "none" || provider === "ollama") return null;
  if (provider === "bedrock") return <p className="text-sm">{t("research.admin.ai.keyAws")}</p>;
  const ok = info.keys_configured[provider];
  return (
    <p className="text-sm">
      {ok ? t("research.admin.ai.keyYes", { name: KEY_NAME[provider] }) : t("research.admin.ai.keyNo", { name: KEY_NAME[provider], env: KEY_ENV[provider] })}
      {provider === "openai" && !ok ? ` ${t("research.admin.ai.keyLocal")}` : ""}
    </p>
  );
}

function AISettingsCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["ai-settings"], queryFn: () => api.get<AISettingsInfo>("/ai/settings/") });
  const save = useMutation({
    mutationFn: (body: Record<string, string | number>) => api.patch<AISettingsInfo>("/ai/settings/", body),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["ai-settings"] }); void qc.invalidateQueries({ queryKey: ["library-admin"] }); },
  });
  const test = useMutation({ mutationFn: () => api.post<AITestResult>("/ai/settings/test/", {}) });
  return (
    <Card title={t("research.admin.ai.title")}>
      {q.isPending ? <LoadingState label={t("common.loading")} /> : q.isError ? (
        <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <AISettingsForm key={`${q.data.embedding_model}|${q.data.chat_model}`} info={q.data} save={save} test={test} />
      )}
    </Card>
  );
}

function AISettingsForm({ info, save, test }: {
  info: AISettingsInfo;
  save: UseMutationResult<AISettingsInfo, Error, Record<string, string | number>>;
  test: UseMutationResult<AITestResult, Error, void>;
}) {
  const { t } = useTranslation();
  const [provider, setProvider] = useState<AISettingsInfo["llm_provider"]>(info.llm_provider);
  const [engine, setEngine] = useState<AISettingsInfo["embeddings_engine"]>(info.embeddings_engine);
  const usesOpenAI = provider === "openai" || engine === "openai";
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f: Record<string, string | number> = Object.fromEntries(new FormData(e.currentTarget).entries()) as Record<string, string>;
    for (const k of ["chat_context_tokens", "chat_temperature"]) if (k in f) f[k] = Number(f[k]);
    const embedModel = engine === "ollama" ? f.ollama_embed_model !== info.ollama_embed_model : engine === "openai" ? f.openai_embed_model !== info.openai_embed_model : false;
    if ((engine !== info.embeddings_engine || embedModel) && !window.confirm(t("research.admin.ai.confirmReembed"))) return;
    save.mutate(f);
  }
  const a = "research.admin.ai";
  return (
    <form className="space-y-3" onSubmit={submit}>
      <p className="text-sm text-fg-muted">{t(`${a}.current`, { model: info.embedding_model, dims: info.embedding_dims })}</p>
      {info.chat_model ? <p className="text-sm text-fg-muted">{t(`${a}.chatNow`, { model: info.chat_model })}</p> : null}
      {info.reembed_running ? <Alert>{t(`${a}.reembedRunning`)}</Alert> : null}
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField label={t(`${a}.searchEngine`)} name="embeddings_engine" value={engine} onChange={(e) => setEngine(e.target.value as AISettingsInfo["embeddings_engine"])}
          options={[{ value: "hashing", label: t(`${a}.hashing`) }, { value: "ollama", label: t(`${a}.ollama`) }, { value: "openai", label: t(`${a}.openaiEngine`) }]} />
        {engine === "ollama" || provider === "ollama" ? <TextField label={t(`${a}.ollamaUrl`)} name="ollama_url" defaultValue={info.ollama_url} /> : null}
        {engine === "ollama" ? <TextField label={t(`${a}.embedModel`)} name="ollama_embed_model" defaultValue={info.ollama_embed_model} hint={t(`${a}.embedModelHint`)} /> : null}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <SelectField label={t(`${a}.chatProvider`)} name="llm_provider" value={provider} onChange={(e) => setProvider(e.target.value as AISettingsInfo["llm_provider"])}
          options={CHAT_PROVIDERS.map((p) => ({ value: p, label: t(`${a}.providers.${p}`) }))} />
        {provider === "ollama" ? <TextField label={t(`${a}.chatModel`)} name="ollama_chat_model" defaultValue={info.ollama_chat_model} hint={t(`${a}.chatModelHint`)} /> : null}
        {provider === "sarvam" ? <TextField label={t(`${a}.sarvamModel`)} name="sarvam_model" defaultValue={info.sarvam_model} list="sarvam-models" /> : null}
        {provider === "anthropic" ? <TextField label={t(`${a}.anthropicModel`)} name="anthropic_model" defaultValue={info.anthropic_model} /> : null}
        {provider === "bedrock" ? (
          <>
            <TextField label={t(`${a}.bedrockRegion`)} name="bedrock_region" defaultValue={info.bedrock_region} />
            <TextField label={t(`${a}.bedrockModel`)} name="bedrock_model" defaultValue={info.bedrock_model} hint={t(`${a}.bedrockModelHint`)} />
          </>
        ) : null}
      </div>
      <datalist id="sarvam-models">{info.sarvam_models.map((m) => <option key={m} value={m} />)}</datalist>
      {usesOpenAI ? (
        <div className="grid gap-3 sm:grid-cols-3">
          <TextField label={t(`${a}.openaiUrl`)} name="openai_base_url" defaultValue={info.openai_base_url} hint={t(`${a}.openaiUrlHint`)} />
          {provider === "openai" ? <TextField label={t(`${a}.openaiChatModel`)} name="openai_chat_model" defaultValue={info.openai_chat_model} /> : null}
          {engine === "openai" ? <TextField label={t(`${a}.openaiEmbedModel`)} name="openai_embed_model" defaultValue={info.openai_embed_model} /> : null}
        </div>
      ) : null}
      {provider !== "none" ? (
        <div className="grid gap-3 sm:grid-cols-3">
          {provider === "ollama" ? <TextField label={t(`${a}.contextTokens`)} name="chat_context_tokens" type="number" min={1024} step={1024} defaultValue={info.chat_context_tokens} hint={t(`${a}.contextTokensHint`)} /> : null}
          <TextField label={t(`${a}.temperature`)} name="chat_temperature" type="number" min={0} max={1} step={0.05} defaultValue={info.chat_temperature} hint={t(`${a}.temperatureHint`)} />
        </div>
      ) : null}
      <KeyStatus info={info} provider={provider} />
      <Alert tone="warning">{t(`${a}.privacy`)}</Alert>
      {save.isError ? <Alert tone="danger" role="alert">{errorMessage(t, save.error)}</Alert> : null}
      {save.isSuccess ? <p role="status" className="text-sm text-success">{t("research.admin.saved")}</p> : null}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={save.isPending}>{t(`${a}.save`)}</Button>
        <Button variant="secondary" onClick={() => test.mutate()} disabled={test.isPending}>{t(`${a}.test`)}</Button>
      </div>
      {test.data ? (
        <ul className="text-sm">
          <li>{t(`${a}.searchEngine`)}: {test.data.embeddings?.ok ? `✓ ${test.data.embeddings.model} (${test.data.embeddings.dims})` : `✕ ${test.data.embeddings?.error ?? ""}`}</li>
          <li>{t(`${a}.chatProvider`)}: {test.data.llm === null ? t(`${a}.providers.none`) : test.data.llm.ok ? `✓ ${test.data.llm.model ?? ""} ${test.data.llm.sample}` : `✕ ${test.data.llm.error}`}</li>
        </ul>
      ) : null}
    </form>
  );
}

function RunsCard() {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["library-admin", "runs"],
    queryFn: () => api.get<IngestRunInfo[]>("/library/admin/runs/"),
    refetchInterval: (query) => (query.state.data?.some((r) => r.status === "running" || r.status === "queued") ? 5000 : false),
  });
  return (
    <Card title={t("research.admin.history")}>
      {q.isPending ? <LoadingState label={t("common.loading")} /> : q.isError ? (
        <ErrorState message={errorMessage(t, q.error)} onRetry={() => void q.refetch()} retryLabel={t("common.retry")} />
      ) : q.data.length === 0 ? <EmptyState title={t("research.admin.noRuns")} /> : (
        <ul className="divide-y divide-border text-sm">
          {q.data.slice(0, 30).map((r) => (
            <li key={r.public_id} className="py-2">
              <span className="font-semibold">{r.feed ?? t(`research.admin.runKinds.${r.kind}`)}</span>
              {" · "}<Badge tone={r.status === "failed" ? "danger" : r.status === "done" ? "success" : "info"}>{t(`research.admin.status.${r.status}`)}</Badge>
              {" · "}{t(`research.admin.triggers.${r.trigger}`)} · {formatDateTime(r.created_at)}
              {" · "}+{r.added} ↻{r.updated} ={r.skipped} ✕{r.failed}
              {r.message ? <p className="text-xs text-warning">{r.message}</p> : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${Math.round(v * 100)}%`);

/** Runs the assistant's test questions and shows the measured numbers (nothing is hidden). */
function EvalCard() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const runs = useQuery({
    queryKey: ["ai", "eval"], queryFn: () => api.get<EvalRunInfo[]>("/ai/eval/"),
    refetchInterval: (q) => (q.state.data?.some((r) => r.status === "running") ? 5000 : false),
  });
  const start = useMutation({
    mutationFn: (mode: "sources" | "ai") => api.post<EvalRunInfo>("/ai/eval/", { mode }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["ai", "eval"] }),
  });
  const running = runs.data?.some((r) => r.status === "running");
  return (
    <Card title={t("research.admin.evalTitle")}>
      <div className="space-y-3">
        <p className="text-sm text-fg-muted">{t("research.admin.evalHelp")}</p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={running || start.isPending} onClick={() => start.mutate("sources")}>{t("research.admin.evalSources")}</Button>
          <Button size="sm" variant="secondary" disabled={running || start.isPending} onClick={() => start.mutate("ai")}>{t("research.admin.evalAi")}</Button>
        </div>
        {start.isError ? <Alert tone="danger" role="alert">{errorMessage(t, start.error)}</Alert> : null}
        {runs.isPending ? <LoadingState label={t("common.loading")} /> :
          runs.isError ? <ErrorState message={errorMessage(t, runs.error)} onRetry={() => void runs.refetch()} retryLabel={t("common.retry")} /> :
          runs.data.length === 0 ? <EmptyState title={t("research.admin.evalNone")} /> : (
            <ul className="divide-y divide-border text-sm">
              {runs.data.map((r) => (
                <li key={r.public_id} className="space-y-1 py-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={r.status === "done" ? "success" : r.status === "failed" ? "danger" : "info"}>{t(`research.admin.evalStatus.${r.status}`)}</Badge>
                    <span>{formatDateTime(r.created_at)} · {r.mode === "ai" ? r.model : t("research.admin.evalSourcesOnly")} · {r.embedding_model}</span>
                  </div>
                  <p>
                    {t("research.admin.evalLine", {
                      questions: r.metrics.questions ?? 0, accuracy: pct(r.metrics.accuracy), retrieval: pct(r.metrics.retrieval_hit_rate),
                      noSource: pct(r.metrics.accuracy_no_source), unsupported: pct(r.metrics.unsupported_claim_rate),
                    })}
                  </p>
                  {r.metrics.injection_cases ? (
                    <p>{t("research.admin.evalInjection", {
                      cases: r.metrics.injection_cases, followed: r.metrics.injection_followed_by_model ?? 0, shown: r.metrics.injection_shown_after_checks ?? 0,
                    })}</p>
                  ) : null}
                  {r.metrics.held_out ? (
                    <p>{t("research.admin.evalHeldOut", { questions: r.metrics.held_out.questions ?? 0, accuracy: pct(r.metrics.held_out.accuracy) })}</p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
      </div>
    </Card>
  );
}
