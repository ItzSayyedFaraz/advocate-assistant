import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { CheckboxGroup, SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { isOwner, useMe } from "../../lib/auth";
import { pick, useCaseTypes } from "../../lib/cases";
import { errorMessage } from "../../lib/errors";
import type { ApprovalRule, CaseType, PresetInfo } from "../../lib/types";
import { FeedbackSharingCard, SupportAccessCard } from "../support/OwnerCards";
import { useActiveMembers } from "../tasks/tasks";

type StageDraft = { id?: number; name_en: string; name_mr: string };

function CaseTypeEditor({ initial, onDone }: { initial?: CaseType; onDone: () => void }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [nameEn, setNameEn] = useState(initial?.name_en ?? "");
  const [nameMr, setNameMr] = useState(initial?.name_mr ?? "");
  const [category, setCategory] = useState(initial?.category ?? "civil");
  const [stages, setStages] = useState<StageDraft[]>(initial?.stages.map(({ id, name_en, name_mr }) => ({ id, name_en, name_mr })) ?? [{ name_en: "", name_mr: "" }]);
  const save = useMutation({
    mutationFn: () => {
      const body = { name_en: nameEn, name_mr: nameMr, category, stages };
      return initial && !initial.is_system ? api.patch(`/case-types/${initial.id}/`, body) : api.post("/case-types/", body);
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["case-types"] }); onDone(); },
  });
  const move = (i: number, d: -1 | 1) => {
    const next = [...stages];
    const j = i + d;
    if (j < 0 || j >= next.length) return;
    [next[i], next[j]] = [next[j]!, next[i]!];
    setStages(next);
  };
  return (
    <div className="space-y-3 rounded-md border border-border p-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <TextField label={t("settings.nameEn")} value={nameEn} onChange={(e) => setNameEn(e.target.value)} />
        <TextField label={t("settings.nameMr")} value={nameMr} onChange={(e) => setNameMr(e.target.value)} />
        <SelectField label={t("settings.category")} value={category} onChange={(e) => setCategory(e.target.value)}
          options={["civil", "criminal", "family", "property", "consumer", "labour", "writ", "other"].map((c) => ({ value: c, label: t(`settings.categories.${c}`) }))} />
      </div>
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">{t("settings.stages")}</legend>
        {stages.map((s, i) => (
          <div key={s.id ?? `new-${i}`} className="flex flex-wrap items-end gap-2">
            <span className="w-6 py-2 text-sm text-fg-muted">{i + 1}.</span>
            <TextField label={t("settings.nameEn")} value={s.name_en} onChange={(e) => setStages(stages.map((x, j) => (j === i ? { ...x, name_en: e.target.value } : x)))} />
            <TextField label={t("settings.nameMr")} value={s.name_mr} onChange={(e) => setStages(stages.map((x, j) => (j === i ? { ...x, name_mr: e.target.value } : x)))} />
            <Button size="sm" variant="ghost" aria-label={t("settings.moveUp")} onClick={() => move(i, -1)}>↑</Button>
            <Button size="sm" variant="ghost" aria-label={t("settings.moveDown")} onClick={() => move(i, 1)}>↓</Button>
            <Button size="sm" variant="ghost" onClick={() => setStages(stages.filter((_, j) => j !== i))}>{t("common.remove")}</Button>
          </div>
        ))}
        <Button size="sm" variant="secondary" onClick={() => setStages([...stages, { name_en: "", name_mr: "" }])}>{t("settings.addStage")}</Button>
      </fieldset>
      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button disabled={save.isPending} onClick={() => save.mutate()}>{t("common.save")}</Button>
        <Button variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </div>
  );
}

function CaseTypes() {
  const { t, i18n } = useTranslation();
  const types = useCaseTypes();
  const [editing, setEditing] = useState<CaseType | "new" | null>(null);
  return (
    <Card title={t("settings.caseTypes")} actions={editing ? null : <Button size="sm" onClick={() => setEditing("new")}>{t("settings.newType")}</Button>}>
      <p className="mb-3 text-sm text-fg-muted">{t("settings.caseTypesHint")}</p>
      {editing === "new" ? <CaseTypeEditor onDone={() => setEditing(null)} /> : null}
      {types.isPending ? <LoadingState label={t("common.loading")} /> : types.isError ? <ErrorState message={errorMessage(t, types.error)} /> : (
        <ul className="divide-y divide-border">
          {types.data.map((ct) => (
            <li key={ct.id} className="space-y-2 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-semibold">{pick(i18n.resolvedLanguage, ct.name_en, ct.name_mr)} {ct.is_system ? <Badge>{t("settings.builtIn")}</Badge> : null}</p>
                <Button size="sm" variant="secondary" onClick={() => setEditing(ct)}>{ct.is_system ? t("settings.copyType") : t("common.edit")}</Button>
              </div>
              <p className="text-sm text-fg-muted">{ct.stages.map((s) => pick(i18n.resolvedLanguage, s.name_en, s.name_mr)).join(" → ")}</p>
              {editing !== "new" && editing?.id === ct.id ? (
                <CaseTypeEditor initial={ct.is_system ? { ...ct, name_en: `${ct.name_en} (own)`, stages: ct.stages.map((s) => ({ ...s, id: 0 })) } : ct}
                  onDone={() => setEditing(null)} />
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function ReminderSettings() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const settings = useQuery({ queryKey: ["reminder-settings"], queryFn: () => api.get<{ hearing_offsets_days: number[]; send_hour: number }>("/reminder-settings/") });
  const save = useMutation({
    mutationFn: (body: object) => api.patch("/reminder-settings/", body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["reminder-settings"] }),
  });
  if (settings.isPending) return <LoadingState label={t("common.loading")} />;
  if (settings.isError) return <ErrorState message={errorMessage(t, settings.error)} />;
  const offsets = settings.data.hearing_offsets_days.map(String);
  return (
    <Card title={t("settings.reminders")}>
      <div className="grid gap-4 sm:grid-cols-2">
        <CheckboxGroup legend={t("settings.remindBefore")} value={offsets}
          onChange={(next) => next.length && save.mutate({ hearing_offsets_days: next.map(Number) })}
          options={["7", "3", "1", "0"].map((d) => ({ value: d, label: t(`settings.offsets.${d}`) }))} />
        <SelectField label={t("settings.sendHour")} value={String(settings.data.send_hour)}
          onChange={(e) => save.mutate({ send_hour: Number(e.target.value) })}
          options={[6, 7, 8, 9, 10].map((h) => ({ value: String(h), label: `${String(h).padStart(2, "0")}:00` }))} />
      </div>
      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      {save.isSuccess ? <Alert tone="success">{t("common.saved")}</Alert> : null}
    </Card>
  );
}

interface TemplateRow { kind: string; language: "en" | "mr"; body: string; is_default: boolean; placeholders: string[] }

function TemplateEditor({ row }: { row: TemplateRow }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [body, setBody] = useState(row.body);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["message-templates"] });
  const save = useMutation({ mutationFn: () => api.put("/message-templates/", { kind: row.kind, language: row.language, body }), onSuccess: refresh });
  const reset = useMutation({ mutationFn: () => api.delete(`/message-templates/?kind=${row.kind}&language=${row.language}`), onSuccess: refresh });
  return (
    <div className="space-y-2">
      <TextAreaField label={`${t(`settings.templateKinds.${row.kind}`)} · ${row.language === "mr" ? "मराठी" : "English"}`} value={body} onChange={(e) => setBody(e.target.value)} />
      <p className="text-xs text-fg-muted">{t("settings.placeholders")}: {row.placeholders.map((p) => `{${p}}`).join(" ")}</p>
      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button size="sm" disabled={save.isPending || body === row.body} onClick={() => save.mutate()}>{t("common.save")}</Button>
        {!row.is_default ? <Button size="sm" variant="ghost" onClick={() => reset.mutate()}>{t("settings.resetDefault")}</Button> : <Badge>{t("settings.defaultText")}</Badge>}
      </div>
    </div>
  );
}

function Templates() {
  const { t } = useTranslation();
  const rows = useQuery({ queryKey: ["message-templates"], queryFn: () => api.get<TemplateRow[]>("/message-templates/") });
  return (
    <Card title={t("settings.templates")}>
      <p className="mb-3 text-sm text-fg-muted">{t("settings.templatesHint")}</p>
      {rows.isPending ? <LoadingState label={t("common.loading")} /> : rows.isError ? <ErrorState message={errorMessage(t, rows.error)} /> : (
        <div className="space-y-5">{rows.data.map((r) => <TemplateEditor key={`${r.kind}-${r.language}-${r.body}`} row={r} />)}</div>
      )}
    </Card>
  );
}

function ApprovalRules() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: ["approval-rules"], queryFn: () => api.get<ApprovalRule[]>("/chamber/approval-rules/") });
  const members = useActiveMembers();
  const [draft, setDraft] = useState<ApprovalRule[] | null>(null);
  const save = useMutation({
    mutationFn: (rows: ApprovalRule[]) => api.put<ApprovalRule[]>("/chamber/approval-rules/", rows.map(({ action, requires_approval, exempt }) => ({ action, requires_approval, exempt }))),
    onSuccess: (rows) => { qc.setQueryData(["approval-rules"], rows); setDraft(null); },
  });
  const rows = draft ?? rules.data ?? [];
  const change = (action: string, patch: Partial<ApprovalRule>) =>
    setDraft(rows.map((r) => (r.action === action ? { ...r, ...patch } : r)));
  const others = (members.data ?? []).filter((m) => m.role !== "owner");
  return (
    <Card title={t("approvals.rulesTitle")}>
      <p className="mb-3 text-sm text-fg-muted">{t("approvals.rulesIntro")}</p>
      {rules.isPending ? <LoadingState label={t("common.loading")} /> : rules.isError ? (
        <ErrorState message={errorMessage(t, rules.error)} onRetry={() => void rules.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <div className="space-y-4">
          {rows.map((r) => (
            <fieldset key={r.action} className="rounded-md border border-border p-3">
              <legend className="px-1 text-sm font-semibold">{t(`approvals.rules.${r.action}`)}</legend>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={r.requires_approval} onChange={(e) => change(r.action, { requires_approval: e.target.checked })} />
                {t("approvals.needsApproval")}
                {r.requires_approval !== r.default ? <Badge tone="warning">{t("approvals.changedFromDefault")}</Badge> : null}
              </label>
              {r.requires_approval && others.length ? (
                <div className="mt-2">
                  <CheckboxGroup legend={t("approvals.exemptLegend")} value={r.exempt} onChange={(exempt) => change(r.action, { exempt })}
                    options={others.map((m) => ({ value: m.public_id, label: m.full_name }))} />
                </div>
              ) : null}
            </fieldset>
          ))}
          {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
          {save.isSuccess && !draft ? <Alert tone="success">{t("common.saved")}</Alert> : null}
          <Button disabled={!draft || save.isPending} onClick={() => draft && save.mutate(draft)}>{t("common.save")}</Button>
        </div>
      )}
    </Card>
  );
}

function CourtPresets() {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const presets = useQuery({ queryKey: ["presets"], queryFn: () => api.get<PresetInfo[]>("/presets/") });
  const [editing, setEditing] = useState<PresetInfo | null>(null);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["presets"] });
  const copy = useMutation({ mutationFn: (id: string) => api.post<PresetInfo>(`/presets/${id}/copy/`, {}), onSuccess: (p) => { refresh(); setEditing(p); } });
  const approve = useMutation({ mutationFn: (id: string) => api.post(`/presets/${id}/approve/`, {}), onSuccess: refresh });
  const save = useMutation({
    mutationFn: (p: PresetInfo) => api.patch<PresetInfo>(`/presets/${p.public_id}/`, {
      name_en: p.name_en, name_mr: p.name_mr, paper: p.paper, margin_top_mm: p.margin_top_mm, margin_right_mm: p.margin_right_mm,
      margin_bottom_mm: p.margin_bottom_mm, margin_left_mm: p.margin_left_mm, font_family: p.font_family,
      font_size_pt: p.font_size_pt, line_spacing: p.line_spacing, blocks: p.blocks,
    }),
    onSuccess: () => { refresh(); setEditing(null); },
  });
  const num = (k: keyof PresetInfo, label: string) => editing ? (
    <TextField label={label} type="number" value={String(editing[k] as number | string)} onChange={(e) => setEditing({ ...editing, [k]: e.target.value })} />
  ) : null;
  const block = (name: string, lang: "en" | "mr") => editing ? (
    <TextAreaField label={`${t(`editor.blocks.${name}`)} (${lang === "mr" ? "मराठी" : "English"})`} lang={lang} value={editing.blocks[name]?.[lang] ?? ""}
      onChange={(e) => setEditing({ ...editing, blocks: { ...editing.blocks, [name]: { ...(editing.blocks[name] ?? {}), [lang]: e.target.value } } })} />
  ) : null;
  return (
    <Card title={t("library.presetsTitle")}>
      <p className="mb-3 text-sm text-fg-muted">{t("library.presetsIntro")}</p>
      {presets.isPending ? <LoadingState label={t("common.loading")} /> : presets.isError ? (
        <ErrorState message={errorMessage(t, presets.error)} onRetry={() => void presets.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <ul className="divide-y divide-border text-sm">
          {presets.data.map((p) => (
            <li key={p.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span>
                <strong>{pick(i18n.resolvedLanguage, p.name_en, p.name_mr)}</strong>{" "}
                <Badge tone={p.approval_status === "unverified" ? "warning" : "success"}>{t(`library.status.${p.approval_status}`)}</Badge>{" "}
                {p.is_builtin ? <Badge>{t("library.builtin")}</Badge> : null}
                <span className="block text-xs text-fg-muted">{p.paper} · {p.margin_top_mm}/{p.margin_right_mm}/{p.margin_bottom_mm}/{p.margin_left_mm} mm · {p.font_family} {p.font_size_pt}pt · {p.line_spacing}{p.approved_by_name ? ` · ${t("library.approvedBy", { name: p.approved_by_name })}` : ""}</span>
              </span>
              <span className="flex gap-1">
                {p.is_builtin ? <Button size="sm" variant="secondary" disabled={copy.isPending} onClick={() => copy.mutate(p.public_id)}>{t("library.makeCopy")}</Button> : (
                  <>
                    <Button size="sm" variant="secondary" onClick={() => setEditing(p)}>{t("common.edit")}</Button>
                    {p.approval_status === "unverified" ? <Button size="sm" disabled={approve.isPending} onClick={() => { if (window.confirm(t("library.approveConfirm"))) approve.mutate(p.public_id); }}>{t("library.approve")}</Button> : null}
                  </>
                )}
              </span>
            </li>
          ))}
        </ul>
      )}
      {copy.error ? <Alert tone="danger">{errorMessage(t, copy.error)}</Alert> : null}
      {editing ? (
        <form className="mt-4 grid gap-3 rounded-md border border-border p-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(editing); }}>
          <TextField label={t("library.nameEn")} value={editing.name_en} onChange={(e) => setEditing({ ...editing, name_en: e.target.value })} />
          <TextField label={t("library.nameMr")} lang="mr" value={editing.name_mr} onChange={(e) => setEditing({ ...editing, name_mr: e.target.value })} />
          <SelectField label={t("editor.paper")} value={editing.paper} onChange={(e) => setEditing({ ...editing, paper: e.target.value as PresetInfo["paper"] })}
            options={[{ value: "A4", label: "A4" }, { value: "Legal", label: t("editor.legalPaper") }]} />
          <SelectField label={t("editor.font")} value={editing.font_family} onChange={(e) => setEditing({ ...editing, font_family: e.target.value })}
            options={["Noto Sans Devanagari", "Mukta"].map((f) => ({ value: f, label: f }))} />
          {num("margin_top_mm", t("editor.margin.top"))}{num("margin_bottom_mm", t("editor.margin.bottom"))}
          {num("margin_left_mm", t("editor.margin.left"))}{num("margin_right_mm", t("editor.margin.right"))}
          {num("font_size_pt", t("editor.fontSize"))}{num("line_spacing", t("editor.lineSpacing"))}
          {(["cause_title", "verification", "signature"] as const).flatMap((b) => [
            <div key={`${b}-en`}>{block(b, "en")}</div>, <div key={`${b}-mr`}>{block(b, "mr")}</div>,
          ])}
          <p className="text-xs text-fg-muted sm:col-span-2">{t("library.editResetsApproval")}</p>
          {save.error ? <div className="sm:col-span-2"><Alert tone="danger">{errorMessage(t, save.error)}</Alert></div> : null}
          <div className="flex gap-2"><Button type="submit" disabled={save.isPending}>{t("common.save")}</Button><Button variant="ghost" onClick={() => setEditing(null)}>{t("common.cancel")}</Button></div>
        </form>
      ) : null}
    </Card>
  );
}

export function SettingsPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  if (!me) return null;
  if (!isOwner(me)) return <Alert>{t("settings.ownerOnly")}</Alert>;
  return (
    <div className="space-y-6">
      <PageHeader title={t("settings.title")} />
      <ApprovalRules />
      <CourtPresets />
      <CaseTypes />
      <ReminderSettings />
      <Templates />
      <FeedbackSharingCard />
      <SupportAccessCard />
    </div>
  );
}
