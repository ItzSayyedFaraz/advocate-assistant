import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { Button } from "../../components/ui/Button";
import { ClientMessagePanel } from "../../components/ui/ClientMessagePanel";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { announceIfPending } from "../../lib/approvals";
import { hasPermission, isOwner, useMe } from "../../lib/auth";
import { amount } from "../../lib/cases";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import { formatDate, formatINR, todayInIndia } from "../../lib/format";
import type { ClientRecord, Expense, Ledger, Payment } from "../../lib/types";
import { CLIENT_FIELDS, ClientForm } from "./ClientForm";

const today = todayInIndia;

function EntryForm({ kind, clientId, cases, onDone }: {
  kind: "payment" | "expense";
  clientId: string;
  cases: { public_id: string; title: string }[];
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const schema = z.object({
    date: z.string().min(1, t("validation.required")),
    amount: z.string().regex(/^\d+(\.\d{1,2})?$/, t("validation.amount")),
    mode: z.string(),
    reference: z.string(),
    note: kind === "expense" ? z.string().trim().min(1, t("validation.required")) : z.string(),
    case: z.string(),
  });
  type Values = z.infer<typeof schema>;
  const { register, handleSubmit, setError, setValue, getFieldState, getValues, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { date: today(), amount: "", mode: "upi", reference: "", note: "", case: cases[0]?.public_id ?? "" },
  });
  // The client's cases may arrive after the form opens: pre-select the first one then too,
  // unless the user already chose ("No case" included). Otherwise the entry would silently
  // be saved without a case and be missing from case and dashboard totals.
  const firstCase = cases[0]?.public_id ?? "";
  useEffect(() => {
    if (firstCase && !getValues("case") && !getFieldState("case").isDirty) setValue("case", firstCase);
  }, [firstCase, getValues, getFieldState, setValue]);
  const save = useMutation({
    mutationFn: (v: Values) => api.post(`/clients/${clientId}/${kind === "payment" ? "payments" : "expenses"}/`, {
      date: v.date, amount: v.amount, note: v.note, case: v.case || null,
      ...(kind === "payment" ? { mode: v.mode, reference: v.reference } : {}),
    }),
    onSuccess: (res) => { announceIfPending(res); onDone(); },
  });
  return (
    <form noValidate className="grid gap-3 rounded-md border border-border p-4 sm:grid-cols-3"
      onSubmit={(e) => void handleSubmit((v) => save.mutate(v, { onError: (err) => applyFieldErrors(err, setError, ["date", "amount", "note", "reference"]) }))(e)}>
      <TextField label={t("ledger.date")} type="date" max={today()} error={errors.date?.message} {...register("date")} />
      <TextField label={t("ledger.amount")} inputMode="decimal" error={errors.amount?.message} {...register("amount")} />
      {kind === "payment" ? (
        <SelectField label={t("ledger.mode")} options={(["cash", "upi", "bank", "cheque"] as const).map((m) => ({ value: m, label: t(`ledger.modes.${m}`) }))} {...register("mode")} />
      ) : null}
      {kind === "payment" ? <TextField label={t("ledger.reference")} {...register("reference")} /> : null}
      <TextField label={kind === "expense" ? t("ledger.expenseNote") : t("ledger.note")} error={errors.note?.message} {...register("note")} />
      <SelectField label={t("ledger.case")} options={[{ value: "", label: t("ledger.noCase") }, ...cases.map((c) => ({ value: c.public_id, label: c.title }))]} {...register("case")} />
      {save.error ? <div className="sm:col-span-3"><Alert tone="danger">{errorMessage(t, save.error)}</Alert></div> : null}
      <div className="flex gap-2 sm:col-span-3">
        <Button type="submit" disabled={save.isPending}>{t("common.save")}</Button>
        <Button variant="ghost" onClick={onDone}>{t("common.cancel")}</Button>
      </div>
    </form>
  );
}

function VoidButton({ path, onDone }: { path: string; onDone: () => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const voidIt = useMutation({ mutationFn: () => api.post(path, { reason }), onSuccess: onDone });
  if (!open) return <Button size="sm" variant="ghost" onClick={() => setOpen(true)}>{t("ledger.void")}</Button>;
  return (
    <div className="flex flex-wrap items-end gap-2">
      <TextField label={t("ledger.voidReason")} value={reason} onChange={(e) => setReason(e.target.value)} />
      <Button size="sm" disabled={!reason.trim() || voidIt.isPending} onClick={() => voidIt.mutate()}>{t("ledger.void")}</Button>
      <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
      {voidIt.error ? <Alert tone="danger">{errorMessage(t, voidIt.error)}</Alert> : null}
    </div>
  );
}

function Money({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded-md border border-border p-3">
      <p className="text-xs text-fg-muted">{label}</p>
      <p className={`text-lg font-semibold ${tone ?? ""}`}>{formatINR(amount(value))}</p>
    </div>
  );
}

function LedgerSection({ client }: { client: ClientRecord }) {
  const { t, i18n } = useTranslation();
  const me = useMe().data;
  const qc = useQueryClient();
  const [form, setForm] = useState<"payment" | "expense" | "reminder" | null>(null);
  const ledger = useQuery({ queryKey: ["ledger", client.public_id], queryFn: () => api.get<Ledger>(`/clients/${client.public_id}/ledger/`) });
  const refresh = () => {
    setForm(null);
    void qc.invalidateQueries({ queryKey: ["ledger", client.public_id] });
    qc.removeQueries({ queryKey: ["dashboard"] }); // never show old fee totals on the dashboard
  };
  const canRecord = hasPermission(me, "fees.record");
  const owner = isOwner(me);
  const receiptLang = i18n.resolvedLanguage === "mr" ? "mr" : "en";

  return (
    <Card title={t("ledger.title")}>
      <Alert>{t("ledger.recordsOnly")}</Alert>
      {ledger.isPending ? <LoadingState label={t("common.loading")} /> : ledger.isError ? (
        <ErrorState message={errorMessage(t, ledger.error)} onRetry={() => void ledger.refetch()} retryLabel={t("common.retry")} />
      ) : (
        <div className="mt-4 space-y-5">
          <div className="grid gap-3 sm:grid-cols-4">
            <Money label={t("ledger.agreed")} value={ledger.data.balance.fee_agreed} />
            <Money label={t("ledger.expenses")} value={ledger.data.balance.expenses} />
            <Money label={t("ledger.received")} value={ledger.data.balance.received} tone="text-success" />
            <Money label={t("ledger.outstanding")} value={ledger.data.balance.outstanding} tone={amount(ledger.data.balance.outstanding) > 0 ? "text-warning" : ""} />
          </div>
          <div className="flex flex-wrap gap-2">
            {canRecord ? <Button size="sm" onClick={() => setForm("payment")}>{t("ledger.recordPayment")}</Button> : null}
            {canRecord ? <Button size="sm" variant="secondary" onClick={() => setForm("expense")}>{t("ledger.recordExpense")}</Button> : null}
            {hasPermission(me, "messages.send_client") && amount(ledger.data.balance.outstanding) > 0 ? (
              <Button size="sm" variant="secondary" onClick={() => setForm("reminder")}>{t("ledger.paymentReminder")}</Button>
            ) : null}
          </div>
          {form === "payment" || form === "expense" ? (
            <EntryForm kind={form} clientId={client.public_id} cases={ledger.data.cases} onDone={refresh} />
          ) : null}
          {form === "reminder" ? (
            <ClientMessagePanel endpoint={`/clients/${client.public_id}/payment-reminder/`} clients={[]} onClose={() => setForm(null)} />
          ) : null}

          <div>
            <h3 className="mb-2 font-semibold">{t("ledger.payments")}</h3>
            {ledger.data.payments.length === 0 ? <EmptyState title={t("ledger.noPayments")} /> : (
              <ul className="divide-y divide-border text-sm">
                {ledger.data.payments.map((p: Payment) => (
                  <li key={p.public_id} className={`flex flex-wrap items-center justify-between gap-2 py-2 ${p.is_void ? "text-fg-muted line-through" : ""}`}>
                    <span>{t("ledger.receiptNo", { n: p.receipt_number })} · {formatDate(p.date)} · {t(`ledger.modes.${p.mode}`)}{p.reference ? ` · ${p.reference}` : ""}{p.case_info ? ` · ${p.case_info.title}` : ""}</span>
                    <span className="flex items-center gap-3 no-underline">
                      <strong>{formatINR(amount(p.amount))}</strong>
                      <a className="text-primary underline" href={`/api/v1/payments/${p.public_id}/receipt/?lang=${receiptLang}`}>{t("ledger.receipt")}</a>
                      {owner && !p.is_void ? <VoidButton path={`/payments/${p.public_id}/void/`} onDone={refresh} /> : null}
                    </span>
                    {p.is_void ? <span className="w-full no-underline">{t("ledger.voided", { reason: p.void_reason })}</span> : null}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="mb-2 font-semibold">{t("ledger.expenseList")}</h3>
            {ledger.data.expenses.length === 0 ? <EmptyState title={t("ledger.noExpenses")} /> : (
              <ul className="divide-y divide-border text-sm">
                {ledger.data.expenses.map((x: Expense) => (
                  <li key={x.public_id} className={`flex flex-wrap items-center justify-between gap-2 py-2 ${x.is_void ? "text-fg-muted line-through" : ""}`}>
                    <span>{formatDate(x.date)} · {x.note}{x.case_info ? ` · ${x.case_info.title}` : ""}</span>
                    <span className="flex items-center gap-3">
                      <strong>{formatINR(amount(x.amount))}</strong>
                      {owner && !x.is_void ? <VoidButton path={`/expenses/${x.public_id}/void/`} onDone={refresh} /> : null}
                    </span>
                    {x.is_void ? <span className="w-full">{t("ledger.voided", { reason: x.void_reason })}</span> : null}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}

export function ClientDetailPage() {
  const { t } = useTranslation();
  const { clientId = "" } = useParams();
  const me = useMe().data;
  const qc = useQueryClient();
  const [editing, setEditing] = useState(false);
  const client = useQuery({ queryKey: ["client", clientId], queryFn: () => api.get<ClientRecord>(`/clients/${clientId}/`) });
  const update = useMutation({
    mutationFn: (v: object) => api.patch<ClientRecord>(`/clients/${clientId}/`, v),
    onSuccess: () => {
      setEditing(false);
      void qc.invalidateQueries({ queryKey: ["client", clientId] });
    },
  });
  if (client.isPending) return <LoadingState label={t("common.loading")} />;
  if (client.isError) return <ErrorState message={errorMessage(t, client.error)} onRetry={() => void client.refetch()} retryLabel={t("common.retry")} />;
  const c = client.data;

  return (
    <div className="space-y-6">
      <p><Link className="text-sm text-primary underline" to="/app/clients">← {t("clients.title")}</Link></p>
      <PageHeader title={c.name} description={[c.phone, c.city].filter(Boolean).join(" · ")} />
      <Card title={t("clients.details")} actions={hasPermission(me, "clients.edit") && !editing ? <Button size="sm" variant="secondary" onClick={() => setEditing(true)}>{t("common.edit")}</Button> : null}>
        {editing ? (
          <ClientForm initial={c} submitLabel={t("common.save")} pending={update.isPending} error={update.error} onCancel={() => setEditing(false)}
            onSubmit={(v, setError) => update.mutate(v, { onError: (err) => applyFieldErrors(err, setError, CLIENT_FIELDS) })} />
        ) : (
          <dl className="grid gap-3 text-sm sm:grid-cols-2">
            <div><dt className="text-fg-muted">{t("clients.phone")}</dt><dd>{c.phone || "—"}</dd></div>
            <div><dt className="text-fg-muted">{t("clients.whatsapp")}</dt><dd>{c.whatsapp_phone || c.phone || "—"}</dd></div>
            <div><dt className="text-fg-muted">{t("clients.email")}</dt><dd className="break-all">{c.email || "—"}</dd></div>
            <div><dt className="text-fg-muted">{t("clients.language")}</dt><dd>{c.preferred_language === "mr" ? "मराठी" : "English"}</dd></div>
            <div className="sm:col-span-2"><dt className="text-fg-muted">{t("clients.address")}</dt><dd className="whitespace-pre-wrap">{c.address || "—"}</dd></div>
            {c.notes ? <div className="sm:col-span-2"><dt className="text-fg-muted">{t("clients.notes")}</dt><dd className="whitespace-pre-wrap">{c.notes}</dd></div> : null}
          </dl>
        )}
      </Card>
      <Card title={t("cases.title")}>
        {c.cases && c.cases.length ? (
          <ul className="divide-y divide-border">
            {c.cases.map((cs) => (
              <li key={cs.public_id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <Link className="text-primary underline" to={`/app/cases/${cs.public_id}`}>{cs.title}</Link>
                <span className="flex items-center gap-2 text-sm"><Badge>{t(`cases.status.${cs.status}`)}</Badge>{cs.next_hearing_date ? formatDate(cs.next_hearing_date) : ""}</span>
              </li>
            ))}
          </ul>
        ) : <EmptyState title={t("clients.noCases")} />}
      </Card>
      {hasPermission(me, "fees.view") ? <LedgerSection client={c} /> : null}
    </div>
  );
}
