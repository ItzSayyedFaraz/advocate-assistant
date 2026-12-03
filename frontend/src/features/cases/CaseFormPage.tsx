import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Controller, useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { CheckboxGroup, SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { hasPermission, isOwner, useMe } from "../../lib/auth";
import { pick, useCaseTypes } from "../../lib/cases";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { localName, useCourts } from "../../lib/reference";
import type { CaseDetail, ClientRecord, Member, Paginated } from "../../lib/types";

interface Values {
  title: string;
  court: string;
  court_other: string;
  case_type: string;
  stage: string;
  court_case_number: string;
  cnr: string;
  source: string;
  opposite_party: string;
  opposite_advocate: string;
  filing_date: string;
  date_of_offence: string;
  status: string;
  outcome: string;
  disposal_date: string;
  priority: string;
  fee_agreed: string;
  tags: string;
  remarks: string;
  assigned_members: string[];
}

const SERVER_FIELDS = ["title", "court", "court_other", "case_type", "stage", "court_case_number", "cnr", "opposite_party",
  "opposite_advocate", "filing_date", "date_of_offence", "status", "outcome", "disposal_date", "fee_agreed", "remarks"] as const;

function ClientPicker({ value, onChange, billing, onBilling }: {
  value: { client: string; name: string; role: string }[];
  onChange: (next: { client: string; name: string; role: string }[]) => void;
  billing: string;
  onBilling: (id: string) => void;
}) {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const results = useQuery({
    queryKey: ["clients", "picker", q],
    queryFn: () => api.get<Paginated<ClientRecord>>(`/clients/?q=${encodeURIComponent(q)}`),
    enabled: q.trim().length >= 2,
  });
  const add = (c: ClientRecord) => {
    if (!value.some((v) => v.client === c.public_id)) onChange([...value, { client: c.public_id, name: c.name, role: "" }]);
    if (!billing) onBilling(c.public_id);
    setQ("");
  };
  return (
    <fieldset className="space-y-3 sm:col-span-2">
      <legend className="text-sm font-semibold">{t("cases.clients")}</legend>
      {value.map((v, i) => (
        <div key={v.client} className="flex flex-wrap items-end gap-2">
          <span className="min-w-40 py-2 font-semibold">{v.name}</span>
          <TextField label={t("cases.clientRole")} value={v.role} placeholder={t("cases.clientRoleHint")}
            onChange={(e) => onChange(value.map((x, j) => (j === i ? { ...x, role: e.target.value } : x)))} />
          <label className="flex items-center gap-1 py-2 text-sm">
            <input type="radio" name="billing" checked={billing === v.client} onChange={() => onBilling(v.client)} /> {t("cases.billTo")}
          </label>
          <Button size="sm" variant="ghost" onClick={() => onChange(value.filter((x) => x.client !== v.client))}>{t("common.remove")}</Button>
        </div>
      ))}
      <TextField label={t("cases.addClient")} type="search" value={q} placeholder={t("cases.addClientHint")} onChange={(e) => setQ(e.target.value)} />
      {results.data?.results.length ? (
        <ul className="rounded-md border border-border">
          {results.data.results.map((c) => (
            <li key={c.public_id}>
              <button type="button" className="w-full px-3 py-2 text-left hover:bg-surface-muted" onClick={() => add(c)}>
                {c.name} <span className="text-sm text-fg-muted">{c.phone}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : q.trim().length >= 2 && results.isSuccess ? (
        <p className="text-sm text-fg-muted">{t("cases.noClientFound")} <Link className="text-primary underline" to="/app/clients">{t("clients.add")}</Link></p>
      ) : null}
    </fieldset>
  );
}

function CaseForm({ existing }: { existing?: CaseDetail }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.resolvedLanguage;
  const me = useMe().data;
  const navigate = useNavigate();
  const qc = useQueryClient();
  const courts = useCourts();
  const types = useCaseTypes();
  const owner = isOwner(me);
  const members = useQuery({ queryKey: ["chamber", "members"], queryFn: () => api.get<Member[]>("/chambers/current/members/"), enabled: owner });
  const [clients, setClients] = useState(existing?.clients ?? []);
  const [billing, setBilling] = useState(existing?.billing_client ?? "");
  const { register, control, handleSubmit, setError, formState: { errors } } = useForm<Values>({
    defaultValues: {
      title: existing?.title ?? "", court: existing?.court ?? "", court_other: existing?.court_other ?? "",
      case_type: existing ? String(existing.case_type) : "", stage: existing?.stage ? String(existing.stage) : "",
      court_case_number: existing?.court_case_number ?? "", cnr: existing?.cnr ?? "", source: existing?.source ?? "own_client",
      opposite_party: existing?.opposite_party ?? "", opposite_advocate: existing?.opposite_advocate ?? "",
      filing_date: existing?.filing_date ?? "", date_of_offence: existing?.date_of_offence ?? "",
      status: existing?.status ?? "active", outcome: existing?.outcome ?? "", disposal_date: existing?.disposal_date ?? "",
      priority: existing?.priority ?? "normal", fee_agreed: existing?.fee_agreed ?? "", tags: existing?.tags.join(", ") ?? "",
      remarks: existing?.remarks ?? "", assigned_members: existing?.assigned_members.map((m) => m.public_id) ?? [],
    },
  });
  const caseTypeId = useWatch({ control, name: "case_type" });
  const status = useWatch({ control, name: "status" });
  const selectedType = types.data?.find((ct) => String(ct.id) === caseTypeId);

  const save = useMutation({
    mutationFn: (v: Values) => {
      const body: Record<string, unknown> = {
        title: v.title, court: v.court || null, court_other: v.court_other, case_type: Number(v.case_type) || null,
        stage: v.stage ? Number(v.stage) : null, court_case_number: v.court_case_number, cnr: v.cnr, source: v.source,
        opposite_party: v.opposite_party, opposite_advocate: v.opposite_advocate, filing_date: v.filing_date || null,
        date_of_offence: v.date_of_offence || null, priority: v.priority, remarks: v.remarks,
        tags: v.tags.split(",").map((x) => x.trim()).filter(Boolean),
        clients: clients.map(({ client, role }) => ({ client, role })), billing_client: billing || null,
      };
      if (existing) Object.assign(body, { status: v.status, outcome: v.outcome, disposal_date: v.disposal_date || null });
      if (hasPermission(me, "fees.record")) body.fee_agreed = v.fee_agreed === "" ? null : v.fee_agreed;
      if (owner) body.assigned_members = v.assigned_members;
      return existing ? api.patch<CaseDetail>(`/cases/${existing.public_id}/`, body) : api.post<CaseDetail>("/cases/", body);
    },
    onSuccess: (saved) => {
      void qc.invalidateQueries({ queryKey: ["cases"] });
      void qc.invalidateQueries({ queryKey: ["case", saved.public_id] });
      qc.removeQueries({ queryKey: ["dashboard"] }); // counts and fee totals change
      void navigate(`/app/cases/${saved.public_id}`);
    },
  });
  const err = (k: keyof Values) => errors[k]?.message as string | undefined;

  if (courts.isPending || types.isPending) return <LoadingState label={t("common.loading")} />;
  if (courts.isError || types.isError) return <ErrorState message={errorMessage(t, courts.error ?? types.error)} />;

  return (
    <form noValidate className="space-y-6"
      onSubmit={(e) => void handleSubmit((v) => {
        if (!v.title.trim()) { setError("title", { message: t("validation.required") }); return; }
        if (!v.case_type) { setError("case_type", { message: t("validation.required") }); return; }
        save.mutate(v, { onError: (error) => applyFieldErrors(error, setError, SERVER_FIELDS) });
      })(e)}>
      <Card title={t("cases.sectionMatter")}>
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField label={t("cases.titleLabel")} placeholder={t("cases.titleHint")} className="sm:col-span-2" error={err("title")} {...register("title")} />
          <SelectField label={t("cases.caseType")} error={err("case_type")} {...register("case_type")}
            options={[{ value: "", label: t("common.choose") }, ...types.data.filter((ct) => ct.is_active).map((ct) => ({ value: String(ct.id), label: pick(lang, ct.name_en, ct.name_mr) }))]} />
          <SelectField label={t("cases.stage")} error={err("stage")} {...register("stage")}
            options={[{ value: "", label: t("cases.firstStage") }, ...(selectedType?.stages ?? []).map((s) => ({ value: String(s.id), label: pick(lang, s.name_en, s.name_mr) }))]} />
          <SelectField label={t("cases.court")} error={err("court")} {...register("court")}
            options={[{ value: "", label: t("cases.otherCourt") }, ...courts.data.map((c) => ({ value: c.code, label: localName(c, lang) }))]} />
          <TextField label={t("cases.courtOther")} error={err("court_other")} {...register("court_other")} />
          <TextField label={t("cases.caseNumber")} placeholder="RCS 123/2025" error={err("court_case_number")} {...register("court_case_number")} />
          <TextField label={t("cases.cnr")} placeholder="MHPU010012342025" hint={t("cases.cnrHint")} error={err("cnr")} {...register("cnr")} />
          <SelectField label={t("cases.source")} {...register("source")}
            options={[{ value: "own_client", label: t("cases.sources.own_client") }, { value: "platform", label: t("cases.sources.platform") }]} />
          <SelectField label={t("cases.priorityLabel")} {...register("priority")}
            options={(["normal", "high", "urgent", "low"] as const).map((p) => ({ value: p, label: t(`cases.priority.${p}`) }))} />
          <TextField label={t("cases.filingDate")} type="date" error={err("filing_date")} {...register("filing_date")} />
          {selectedType?.category === "criminal" ? (
            <TextField label={t("cases.dateOfOffence")} type="date" hint={t("cases.dateOfOffenceHint")} error={err("date_of_offence")} {...register("date_of_offence")} />
          ) : null}
          <TextField label={t("cases.tags")} hint={t("cases.tagsHint")} {...register("tags")} />
        </div>
      </Card>

      <Card title={t("cases.sectionParties")}>
        <div className="grid gap-4 sm:grid-cols-2">
          <ClientPicker value={clients} onChange={setClients} billing={billing} onBilling={setBilling} />
          <TextField label={t("cases.oppositeParty")} {...register("opposite_party")} />
          <TextField label={t("cases.oppositeAdvocate")} {...register("opposite_advocate")} />
        </div>
      </Card>

      {existing ? (
        <Card title={t("cases.sectionStatus")}>
          <div className="grid gap-4 sm:grid-cols-3">
            <SelectField label={t("cases.statusLabel")} {...register("status")}
              options={(["active", "pending", "disposed"] as const).map((s) => ({ value: s, label: t(`cases.status.${s}`) }))} />
            {status === "disposed" ? (
              <>
                <SelectField label={t("cases.outcomeLabel")} error={err("outcome")} {...register("outcome")}
                  options={[{ value: "", label: t("common.choose") }, ...(["allowed", "dismissed", "settled", "withdrawn", "other"] as const).map((o) => ({ value: o, label: t(`cases.outcome.${o}`) }))]} />
                <TextField label={t("cases.disposalDate")} type="date" error={err("disposal_date")} {...register("disposal_date")} />
              </>
            ) : null}
          </div>
        </Card>
      ) : null}

      <Card title={t("cases.sectionOffice")}>
        <div className="grid gap-4 sm:grid-cols-2">
          {hasPermission(me, "fees.record") ? (
            <TextField label={t("cases.feeAgreed")} inputMode="decimal" hint={t("advocate.feeNote")} error={err("fee_agreed")} {...register("fee_agreed")} />
          ) : null}
          <TextAreaField label={t("cases.remarks")} className="sm:col-span-2" {...register("remarks")} />
          {owner && members.data ? (
            <div className="sm:col-span-2">
              <Controller control={control} name="assigned_members" render={({ field }) => (
                <CheckboxGroup legend={t("cases.assignJuniors")} value={field.value} onChange={field.onChange}
                  options={members.data.filter((m) => m.role !== "owner" && m.status === "active").map((m) => ({ value: m.public_id, label: m.full_name }))} />
              )} />
            </div>
          ) : null}
        </div>
      </Card>

      {save.error ? <Alert tone="danger">{errorMessage(t, save.error)}</Alert> : null}
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending}>{save.isPending ? t("common.saving") : existing ? t("common.save") : t("cases.create")}</Button>
        <Link className="self-center text-sm underline" to={existing ? `/app/cases/${existing.public_id}` : "/app/cases"}>{t("common.cancel")}</Link>
      </div>
    </form>
  );
}

export function CaseNewPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  if (me && !hasPermission(me, "cases.create")) return <Alert>{t("errors.permission_denied")}</Alert>;
  return (
    <div>
      <PageHeader title={t("cases.new")} />
      <CaseForm />
    </div>
  );
}

export function CaseEditPage() {
  const { t } = useTranslation();
  const { caseId = "" } = useParams();
  const c = useQuery({ queryKey: ["case", caseId], queryFn: () => api.get<CaseDetail>(`/cases/${caseId}/`) });
  if (c.isPending) return <LoadingState label={t("common.loading")} />;
  if (c.isError) return <ErrorState message={errorMessage(t, c.error)} onRetry={() => void c.refetch()} retryLabel={t("common.retry")} />;
  return (
    <div>
      <PageHeader title={t("cases.edit")} description={c.data.title} />
      <CaseForm existing={c.data} />
    </div>
  );
}
