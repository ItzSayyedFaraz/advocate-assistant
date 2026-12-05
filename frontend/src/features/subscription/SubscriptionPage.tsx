import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatINR } from "../../lib/format";
import {
  LIMIT_KEYS, planDescription, planName, useSubscription,
  type BillingProfile, type Checkout, type InvoiceRow, type LimitKey, type Overview, type Period, type Plan, type Sub,
} from "./subscription";

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

function Meter({ k, used, limit }: { k: LimitKey; used: number; limit: number | null }) {
  const { t } = useTranslation();
  const pct = limit ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  const unit = k === "storage_mb" ? " MB" : "";
  return (
    <div className="space-y-1">
      <div className="flex justify-between text-sm">
        <span>{t(`subscription.limits.${k}`)}</span>
        <span className={limit !== null && used >= limit ? "font-semibold text-danger" : "text-fg-muted"}>
          {limit === null ? t("subscription.usedNoLimit", { used: `${used}${unit}` }) : t("subscription.usedOf", { used: `${used}${unit}`, limit: `${limit}${unit}` })}
        </span>
      </div>
      {limit !== null ? (
        <div className="h-2 rounded bg-surface-muted" role="progressbar" aria-label={t(`subscription.limits.${k}`)}
          aria-valuemin={0} aria-valuemax={limit} aria-valuenow={Math.min(used, limit)}>
          <div className={`h-2 rounded ${pct >= 100 ? "bg-danger" : pct >= 80 ? "bg-warning" : "bg-primary"}`} style={{ width: `${pct}%` }} />
        </div>
      ) : null}
    </div>
  );
}

function SubLine({ sub }: { sub: Sub }) {
  const { t, i18n } = useTranslation();
  return (
    <p className="text-sm">
      <strong>{planName(sub.plan, i18n.language)}</strong> · {t(`subscription.periods.${sub.period}`)} ·{" "}
      <Badge tone={sub.status === "active" ? "success" : sub.status === "past_due" ? "warning" : "info"}>{t(`subscription.status.${sub.status}`)}</Badge>
      {sub.current_period_end ? (
        <span className="text-fg-muted"> · {sub.cancel_at_period_end
          ? t("subscription.endsOn", { date: formatDate(sub.current_period_end) })
          : t("subscription.renewsOn", { date: formatDate(sub.current_period_end) })}</span>
      ) : null}
      {sub.starts_at ? <span className="text-fg-muted"> · {t("subscription.startsOn", { date: formatDate(sub.starts_at) })}</span> : null}
    </p>
  );
}

function CurrentPlan({ data }: { data: Overview }) {
  const { t, i18n } = useTranslation();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const free = data.plans.find((p) => p.code === "free");
  const cancel = useMutation({
    mutationFn: (id: string) => api.post(`/subscription/items/${id}/cancel/`),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["subscription"] }),
  });
  return (
    <Card title={t("subscription.current")}>
      <div className="space-y-3">
        {data.base ? <SubLine sub={data.base} /> : <p className="text-sm"><strong>{free ? planName(free, i18n.language) : "Free"}</strong> · {t("subscription.freeNote")}</p>}
        {data.addon ? <SubLine sub={data.addon} /> : null}
        {data.base?.status === "past_due" ? <Alert tone="warning">{t("subscription.pastDue")}</Alert> : null}
        {data.pending.map((s) => (
          <div key={s.public_id} className="flex flex-wrap items-center gap-2 rounded-md border border-border p-2">
            <SubLine sub={s} />
            {data.can_manage && s.status === "created" ? (
              <Button size="sm" variant="secondary" onClick={() => void navigate(`/app/subscription/checkout/${s.public_id}`)}>{t("subscription.completePayment")}</Button>
            ) : null}
            {data.can_manage ? <Button size="sm" variant="ghost" onClick={() => cancel.mutate(s.public_id)}>{t("subscription.dropChange")}</Button> : null}
          </div>
        ))}
        <div className="grid gap-3 sm:grid-cols-2">
          {LIMIT_KEYS.map((k) => <Meter key={k} k={k} used={data.usage[k]} limit={data.limits[k]} />)}
        </div>
        {!data.enforced ? <p className="text-xs text-fg-muted">{t("subscription.notEnforced")}</p> : null}
        <p className="text-xs text-fg-muted">{t("subscription.overLimitNote")}</p>
        {data.can_manage && (data.base || data.addon) ? (
          <div className="flex flex-wrap gap-2">
            {[data.base, data.addon].filter((s): s is Sub => Boolean(s && !s.cancel_at_period_end)).map((s) => (
              <Button key={s.public_id} size="sm" variant="danger" disabled={cancel.isPending}
                onClick={() => { if (window.confirm(t("subscription.cancelConfirm"))) cancel.mutate(s.public_id); }}>
                {t("subscription.cancel", { plan: planName(s.plan, i18n.language) })}
              </Button>
            ))}
          </div>
        ) : null}
        {cancel.error ? <ErrorState message={errorMessage(t, cancel.error)} /> : null}
        {!data.can_manage ? <Alert>{t("subscription.ownerManages")}</Alert> : null}
      </div>
    </Card>
  );
}

function price(p: Plan, period: Period) {
  return Number(period === "yearly" ? p.price_yearly : p.price_monthly);
}

function Plans({ data }: { data: Overview }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [period, setPeriod] = useState<Period>("monthly");
  const choose = useMutation({
    mutationFn: (code: string) => api.post<Checkout>("/subscription/checkout/", { plan: code, period }),
    onSuccess: (r) => void navigate(`/app/subscription/checkout/${r.subscription.public_id}`),
  });
  const current = (p: Plan) => (p.kind === "base" ? data.base : data.addon);
  const render = (plans: Plan[]) => (
    <ul className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
      {plans.map((p) => {
        const cur = current(p);
        const isCurrent = cur ? cur.plan.code === p.code && cur.period === period : p.is_free && !data.base;
        return (
          <li key={p.code} className={`space-y-2 rounded-md border p-3 ${isCurrent ? "border-primary" : "border-border"}`}>
            <h3 className="font-semibold">{planName(p, i18n.language)} {isCurrent ? <Badge tone="success">{t("subscription.yourPlan")}</Badge> : null}</h3>
            <p className="text-sm text-fg-muted">{planDescription(p, i18n.language)}</p>
            <p className="text-lg font-semibold">
              {p.is_free ? t("subscription.free") : formatINR(price(p, period))}
              {!p.is_free ? <span className="text-xs font-normal text-fg-muted"> {t(`subscription.per.${period}`)} + {t("subscription.gst", { rate: Number(p.gst_rate) })}</span> : null}
            </p>
            <ul className="space-y-0.5 text-xs">
              {LIMIT_KEYS.filter((k) => k in p.limits).map((k) => (
                <li key={k}>{t(`subscription.limits.${k}`)}: {p.limits[k] === null ? t("subscription.noLimit")
                  : `${p.kind === "addon" ? "+" : ""}${p.limits[k]}${k === "storage_mb" ? " MB" : ""}`}</li>
              ))}
            </ul>
            {data.can_manage && !p.is_free && !isCurrent && price(p, period) > 0 ? (
              <Button size="sm" disabled={choose.isPending} onClick={() => choose.mutate(p.code)}>
                {cur ? t("subscription.switch") : t("subscription.choose")}
              </Button>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
  return (
    <Card title={t("subscription.plans")} actions={
      <div className="flex gap-1" role="group" aria-label={t("subscription.period")}>
        {(["monthly", "yearly"] as const).map((p) => (
          <Button key={p} size="sm" variant={period === p ? "primary" : "ghost"} aria-pressed={period === p} onClick={() => setPeriod(p)}>
            {t(`subscription.periods.${p}`)}
          </Button>
        ))}
      </div>
    }>
      <div className="space-y-4">
        {render(data.plans.filter((p) => p.kind === "base"))}
        <h3 className="font-semibold">{t("subscription.addons")}</h3>
        {render(data.plans.filter((p) => p.kind === "addon"))}
        {choose.error ? <ErrorState message={choose.error instanceof ApiError && choose.error.code === "billing_details_required"
          ? t("subscription.billingFirst") : errorMessage(t, choose.error)} /> : null}
        <p className="text-xs text-fg-muted">{t("subscription.changeRules")}</p>
        <p className="text-xs text-fg-muted">{t("subscription.directoryNote")}</p>
      </div>
    </Card>
  );
}

function BillingForm({ data }: { data: Overview }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const b = data.billing;
  const [form, setForm] = useState<BillingProfile>({
    legal_name: b?.legal_name ?? "", gstin: b?.gstin ?? "", address: b?.address ?? "", state: b?.state ?? "Maharashtra", email: b?.email ?? "",
  });
  const save = useMutation({
    mutationFn: () => api.put<BillingProfile>("/subscription/billing/", form),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["subscription"] }),
  });
  const submit = (e: FormEvent) => { e.preventDefault(); save.mutate(); };
  const set = (k: keyof BillingProfile) => (e: { target: { value: string } }) => setForm({ ...form, [k]: e.target.value });
  return (
    <Card title={t("subscription.billing.title")}>
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={submit}>
        <TextField label={t("subscription.billing.legalName")} value={form.legal_name} onChange={set("legal_name")} error={fieldError(save.error, "legal_name")} required />
        <TextField label={t("subscription.billing.gstin")} hint={t("subscription.billing.gstinHint")} value={form.gstin} onChange={set("gstin")} error={fieldError(save.error, "gstin")} maxLength={15} />
        <SelectField label={t("subscription.billing.state")} value={form.state} onChange={set("state")}
          options={(data.states ?? []).map((s) => ({ value: s, label: s }))} />
        <TextField label={t("subscription.billing.email")} type="email" value={form.email} onChange={set("email")} error={fieldError(save.error, "email")} />
        <div className="sm:col-span-2"><TextAreaField label={t("subscription.billing.address")} rows={2} value={form.address} onChange={set("address")} /></div>
        <div className="flex items-center gap-3 sm:col-span-2">
          <Button type="submit" disabled={save.isPending}>{t("common.save")}</Button>
          {save.isSuccess ? <span className="text-sm text-success" role="status">{t("subscription.billing.saved")}</span> : null}
        </div>
      </form>
    </Card>
  );
}

function Invoices() {
  const { t } = useTranslation();
  const q = useQuery({
    queryKey: ["subscription", "invoices"],
    queryFn: () => api.get<{ invoices: InvoiceRow[]; payments: { at: string; plan: string; outcome: string; amount: string }[] }>("/subscription/invoices/"),
  });
  return (
    <Card title={t("subscription.invoices.title")}>
      {q.isLoading ? <LoadingState label={t("common.loading")} /> : q.isError ? <ErrorState message={errorMessage(t, q.error)} /> : (
        <div className="space-y-4">
          {q.data?.invoices.length ? (
            <table className="w-full text-sm">
              <thead><tr className="text-left text-fg-muted">
                <th className="py-1">{t("subscription.invoices.number")}</th><th>{t("subscription.invoices.date")}</th>
                <th>{t("subscription.invoices.plan")}</th><th className="text-right">{t("subscription.invoices.total")}</th><th />
              </tr></thead>
              <tbody>
                {q.data.invoices.map((i) => (
                  <tr key={i.public_id} className="border-t border-border">
                    <td className="py-1">{i.number} {i.test_mode ? <Badge tone="warning">{t("subscription.invoices.test")}</Badge> : null}</td>
                    <td>{formatDate(i.issued_at)}</td><td>{i.plan_name}</td>
                    <td className="text-right">{formatINR(Number(i.total))}</td>
                    <td className="text-right"><a className="text-primary underline" href={`/api/v1/subscription/invoices/${i.public_id}/pdf/`}>{t("subscription.invoices.pdf")}</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <EmptyState title={t("subscription.invoices.none")} />}
          {q.data?.payments.length ? (
            <div>
              <h3 className="text-sm font-semibold">{t("subscription.invoices.history")}</h3>
              <ul className="text-sm">
                {q.data.payments.map((p, n) => (
                  <li key={n}>{formatDate(p.at)} · {p.plan} · {t(`subscription.invoices.outcome.${p.outcome}`)}{p.outcome === "paid" ? ` · ${formatINR(Number(p.amount))}` : ""}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      )}
    </Card>
  );
}

export function SubscriptionPage() {
  const { t } = useTranslation();
  const q = useSubscription();
  return (
    <div className="space-y-6">
      <PageHeader title={t("subscription.title")} description={t("subscription.description")} />
      {q.isLoading ? <LoadingState label={t("common.loading")} /> : q.isError ? <ErrorState message={errorMessage(t, q.error)} /> : q.data ? (
        <>
          {q.data.provider === "simulated" ? <Alert tone="warning">{t("subscription.simulatedBanner")}</Alert> : null}
          <CurrentPlan data={q.data} />
          <Plans data={q.data} />
          {q.data.can_manage ? <BillingForm data={q.data} /> : null}
          {q.data.can_manage ? <Invoices /> : null}
        </>
      ) : null}
    </div>
  );
}
