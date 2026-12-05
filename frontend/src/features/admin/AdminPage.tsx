import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Badge, Card, PageHeader } from "../../components/ui/Card";
import { SelectField, TextAreaField, TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { ApiError, api } from "../../lib/api";
import { useMe } from "../../lib/auth";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatDateTime } from "../../lib/format";
import { LIMIT_KEYS, type LimitKey, type Plan } from "../subscription/subscription";
import type { Grant, Person, Ticket } from "../support/support";
import { TicketStatus } from "../support/SupportPage";

const TABS = ["overview", "verification", "users", "chambers", "plans", "tickets", "templates", "emails", "jobs", "audit", "support", "feedback"] as const;
type Tab = (typeof TABS)[number];
interface Page<T> { count: number; next: string | null; previous: string | null; results: T[] }

function fieldError(err: unknown, field: string): string | undefined {
  return err instanceof ApiError ? err.fieldErrors[field]?.[0] : undefined;
}

/** Loading / error / content wrapper for one query. */
function Q<T>({ q, children }: { q: { isLoading: boolean; isError: boolean; error: unknown; data: T | undefined }; children: (d: T) => ReactNode }) {
  const { t } = useTranslation();
  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError) return <ErrorState message={errorMessage(t, q.error)} />;
  return q.data === undefined ? null : <>{children(q.data)}</>;
}

function Pager({ page, data, setPage }: { page: number; data: Page<unknown>; setPage: (n: number) => void }) {
  const { t } = useTranslation();
  if (!data.next && !data.previous) return null;
  return (
    <div className="mt-3 flex items-center gap-2 text-sm">
      <Button size="sm" variant="ghost" disabled={!data.previous} onClick={() => setPage(page - 1)}>{t("admin.prev")}</Button>
      <span>{t("admin.pageOf", { page, count: data.count })}</span>
      <Button size="sm" variant="ghost" disabled={!data.next} onClick={() => setPage(page + 1)}>{t("admin.next")}</Button>
    </div>
  );
}

// ------------------------------------------------------------------------------------ overview

interface OverviewData {
  users: Record<string, number>; chambers: number; live_subscriptions: Record<string, number>; pending_verifications: number;
  open_tickets: number; open_reports: number; active_support_grants: number; payment_errors_24h: number; shared_feedback_new: number;
}

function Overview({ go }: { go: (t: Tab) => void }) {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "overview"], queryFn: () => api.get<OverviewData>("/admin/overview/") });
  return (
    <Q q={q}>{(d) => (
      <div className="space-y-4">
        <div className="grid gap-3 sm:grid-cols-3">
          {([["verification", d.pending_verifications], ["tickets", d.open_tickets], ["support", d.active_support_grants],
            ["feedback", d.shared_feedback_new], ["plans", d.payment_errors_24h]] as const).map(([tab, n]) => (
            <button key={tab} type="button" className="rounded-md border border-border p-3 text-left hover:border-primary" onClick={() => go(tab)}>
              <p className="text-2xl font-semibold">{n}</p><p className="text-sm text-fg-muted">{t(`admin.overview.${tab}`)}</p>
            </button>
          ))}
          <Link className="rounded-md border border-border p-3 hover:border-primary" to="/app/forum/moderation">
            <p className="text-2xl font-semibold">{d.open_reports}</p><p className="text-sm text-fg-muted">{t("admin.overview.reports")}</p>
          </Link>
        </div>
        <Card title={t("admin.overview.people")}>
          <ul className="flex flex-wrap gap-4 text-sm">
            {Object.entries(d.users).map(([k, n]) => <li key={k}>{t(`accountTypes.${k}`)}: <strong>{n}</strong></li>)}
            <li>{t("admin.overview.chambers")}: <strong>{d.chambers}</strong></li>
            {Object.entries(d.live_subscriptions).map(([k, n]) => <li key={k}>{t("admin.overview.onPlan", { plan: k })}: <strong>{n}</strong></li>)}
          </ul>
        </Card>
        <Card title={t("admin.overview.otherTools")}>
          <ul className="list-disc space-y-1 pl-5 text-sm">
            <li><Link className="text-primary underline" to="/app/forum/moderation">{t("admin.overview.moderation")}</Link></li>
            <li><Link className="text-primary underline" to="/app/research/admin">{t("admin.overview.library")}</Link></li>
          </ul>
        </Card>
      </div>
    )}</Q>
  );
}

// ------------------------------------------------------------------------------------ verification

interface Verification {
  public_id: string; status: string; created_at: string; advocate: Person; enrolment_number: string; enrolment_date: string;
  state_bar_council: string; profile_matches: boolean; certificate_url: string; reason: string; reviewed_by: Person | null;
}

function VerificationRow({ v }: { v: Verification }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const decide = useMutation({
    mutationFn: (decision: string) => api.post(`/admin/verifications/${v.public_id}/decide/`, { decision, reason }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin"] }),
  });
  return (
    <li className="space-y-2 py-3">
      <p className="text-sm"><strong>{v.advocate.full_name}</strong> · {v.advocate.email}</p>
      <p className="text-sm">{t("admin.verification.enrolment", { number: v.enrolment_number, date: formatDate(v.enrolment_date) })}
        {v.state_bar_council ? ` · ${v.state_bar_council}` : ""} · {t("admin.verification.sent", { date: formatDateTime(v.created_at) })}</p>
      {!v.profile_matches ? <Alert tone="warning">{t("admin.verification.changed")}</Alert> : null}
      <a className="text-sm text-primary underline" href={v.certificate_url} target="_blank" rel="noopener noreferrer">{t("admin.verification.certificate")}</a>
      {v.status === "pending" ? (
        <div className="space-y-2">
          <TextAreaField label={t("admin.verification.reason")} rows={2} value={reason} onChange={(e) => setReason(e.target.value)} error={fieldError(decide.error, "reason")} />
          <div className="flex gap-2">
            <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate("approve")}>{t("admin.verification.approve")}</Button>
            <Button size="sm" variant="danger" disabled={decide.isPending || reason.trim().length < 5} onClick={() => decide.mutate("reject")}>{t("admin.verification.reject")}</Button>
          </div>
          {decide.error && !fieldError(decide.error, "reason") ? <ErrorState message={errorMessage(t, decide.error)} /> : null}
        </div>
      ) : <p className="text-sm"><Badge>{v.status}</Badge> {v.reason}</p>}
    </li>
  );
}

function VerificationTab() {
  const { t } = useTranslation();
  const [status, setStatus] = useState("pending");
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["admin", "verifications", status, page], queryFn: () => api.get<Page<Verification>>(`/admin/verifications/?status=${status}&page=${page}`) });
  return (
    <Card actions={<SelectField label={t("admin.show")} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}
      options={["pending", "verified", "rejected", "all"].map((s) => ({ value: s, label: t(`admin.verification.statuses.${s}`) }))} />}>
      <Q q={q}>{(d) => d.results.length ? (
        <><ul className="divide-y divide-border">{d.results.map((v) => <VerificationRow key={v.public_id} v={v} />)}</ul><Pager page={page} data={d} setPage={setPage} /></>
      ) : <EmptyState title={t("admin.verification.none")} />}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ users

interface UserRow extends Person { is_active: boolean; date_joined: string; last_login: string | null; email_verified: boolean; totp_enabled: boolean }

function UserActions({ u }: { u: UserRow }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const me = useMe().data;
  const [reason, setReason] = useState("");
  const toggle = useMutation({
    mutationFn: () => api.post(`/admin/users/${u.public_id}/active/`, { active: !u.is_active, reason }),
    onSuccess: () => { setReason(""); void qc.invalidateQueries({ queryKey: ["admin", "users"] }); },
  });
  if (me?.public_id === u.public_id) return null;
  return (
    <div className="flex flex-wrap items-end gap-2">
      <TextField label={t("admin.users.reason")} value={reason} onChange={(e) => setReason(e.target.value)} />
      <Button size="sm" variant={u.is_active ? "danger" : "secondary"} disabled={toggle.isPending || reason.trim().length < 5} onClick={() => toggle.mutate()}>
        {u.is_active ? t("admin.users.deactivate") : t("admin.users.reactivate")}
      </Button>
      {toggle.error ? <span className="text-sm text-danger">{errorMessage(t, toggle.error)}</span> : null}
    </div>
  );
}

function UsersTab() {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["admin", "users", search, type, page],
    queryFn: () => api.get<Page<UserRow>>(`/admin/users/?q=${encodeURIComponent(search)}&type=${type}&page=${page}`),
  });
  return (
    <Card>
      <div className="mb-3 flex flex-wrap gap-2">
        <TextField label={t("admin.search")} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
        <SelectField label={t("admin.users.type")} value={type} onChange={(e) => { setType(e.target.value); setPage(1); }}
          options={[{ value: "", label: t("admin.all") }, ...["advocate", "junior", "staff", "client", "moderator", "admin"].map((x) => ({ value: x, label: t(`accountTypes.${x}`) }))]} />
      </div>
      <Q q={q}>{(d) => d.results.length ? (
        <>
          <ul className="divide-y divide-border">
            {d.results.map((u) => (
              <li key={u.public_id} className="space-y-2 py-2 text-sm">
                <button type="button" className="text-left" onClick={() => setOpen(open === u.public_id ? null : u.public_id)} aria-expanded={open === u.public_id}>
                  <strong>{u.full_name}</strong> · {u.email} · {t(`accountTypes.${u.account_type}`)}{" "}
                  {!u.is_active ? <Badge tone="danger">{t("admin.users.inactive")}</Badge> : null}{" "}
                  {u.totp_enabled ? <Badge tone="success">2FA</Badge> : null}
                </button>
                {open === u.public_id ? (
                  <div className="space-y-2 rounded-md bg-surface-muted p-2">
                    <p>{t("admin.users.joined", { date: formatDate(u.date_joined) })} · {u.last_login ? t("admin.users.lastLogin", { date: formatDateTime(u.last_login) }) : t("admin.users.neverLoggedIn")}</p>
                    <UserActions u={u} />
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
          <Pager page={page} data={d} setPage={setPage} />
        </>
      ) : <EmptyState title={t("admin.none")} />}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ chambers

interface ChamberRow { public_id: string; name: string; owner: Person; members: number; plan: string; created_at: string }
interface ChamberDetail {
  public_id: string; name: string; city: string; owner: Person; members: { user: Person; role: string; status: string }[];
  limits: Record<LimitKey, number | null>; usage: Record<LimitKey, number>; support_grants: Grant[];
  subscriptions: { public_id: string; plan: Plan; status: string; period: string; current_period_end: string | null }[];
}

function ChamberInfo({ id }: { id: string }) {
  const { t, i18n } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "chamber", id], queryFn: () => api.get<ChamberDetail>(`/admin/chambers/${id}/`) });
  return (
    <Q q={q}>{(c) => (
      <div className="space-y-2 rounded-md bg-surface-muted p-3 text-sm">
        <p className="text-xs text-fg-muted">{t("admin.chambers.noCaseData")}</p>
        <p><strong>{t("admin.chambers.members")}:</strong> {c.members.map((m) => `${m.user.full_name} (${t(`roles.${m.role}`)})`).join(", ")}</p>
        <p><strong>{t("admin.chambers.usage")}:</strong> {LIMIT_KEYS.map((k) => `${t(`subscription.limits.${k}`)} ${c.usage[k]}/${c.limits[k] ?? "∞"}`).join(" · ")}</p>
        <p><strong>{t("admin.chambers.subscriptions")}:</strong> {c.subscriptions.length ? c.subscriptions.map((s) =>
          `${i18n.language === "mr" ? s.plan.name_mr : s.plan.name_en} (${s.status})`).join(", ") : t("subscription.free")}</p>
      </div>
    )}</Q>
  );
}

function ChambersTab() {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["admin", "chambers", search, page], queryFn: () => api.get<Page<ChamberRow>>(`/admin/chambers/?q=${encodeURIComponent(search)}&page=${page}`) });
  return (
    <Card>
      <TextField label={t("admin.search")} value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
      <Q q={q}>{(d) => d.results.length ? (
        <>
          <ul className="mt-3 divide-y divide-border">
            {d.results.map((c) => (
              <li key={c.public_id} className="space-y-2 py-2 text-sm">
                <button type="button" className="text-left" aria-expanded={open === c.public_id} onClick={() => setOpen(open === c.public_id ? null : c.public_id)}>
                  <strong>{c.name}</strong> · {c.owner.full_name} · {t("admin.chambers.memberCount", { count: c.members })} · <Badge>{c.plan}</Badge>
                </button>
                {open === c.public_id ? <ChamberInfo id={c.public_id} /> : null}
              </li>
            ))}
          </ul>
          <Pager page={page} data={d} setPage={setPage} />
        </>
      ) : <EmptyState title={t("admin.none")} />}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ plans & billing

interface AdminPlan extends Plan { is_active: boolean; sort_order: number; provider_plan_monthly: string; provider_plan_yearly: string; subscribers: number }

function PlanEditor({ p }: { p: AdminPlan }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [f, setF] = useState({
    name_en: p.name_en, name_mr: p.name_mr, price_monthly: p.price_monthly, price_yearly: p.price_yearly, gst_rate: p.gst_rate,
    is_active: p.is_active, provider_plan_monthly: p.provider_plan_monthly, provider_plan_yearly: p.provider_plan_yearly,
    limits: Object.fromEntries(LIMIT_KEYS.filter((k) => p.kind === "base" || k in p.limits).map((k) => [k, p.limits[k] === null || p.limits[k] === undefined ? "" : String(p.limits[k])])) as Record<string, string>,
  });
  const save = useMutation({
    mutationFn: () => api.patch(`/admin/plans/${p.code}/`, f),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin", "plans"] }),
  });
  const err = save.error instanceof ApiError ? Object.values(save.error.fieldErrors).flat()[0] ?? errorMessage(t, save.error) : save.error ? errorMessage(t, save.error) : null;
  return (
    <details className="rounded-md border border-border p-3">
      <summary className="cursor-pointer text-sm"><strong>{p.name_en}</strong> ({p.code}) · {t("admin.plans.subscribers", { count: p.subscribers })} {!p.is_active ? <Badge tone="warning">{t("admin.plans.inactive")}</Badge> : null}</summary>
      <form className="mt-3 grid gap-2 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <TextField label={t("admin.plans.nameEn")} value={f.name_en} onChange={(e) => setF({ ...f, name_en: e.target.value })} />
        <TextField label={t("admin.plans.nameMr")} lang="mr" value={f.name_mr} onChange={(e) => setF({ ...f, name_mr: e.target.value })} />
        <TextField label={t("admin.plans.gst")} inputMode="decimal" value={f.gst_rate} onChange={(e) => setF({ ...f, gst_rate: e.target.value })} />
        <TextField label={t("admin.plans.monthly")} inputMode="decimal" value={f.price_monthly} disabled={p.code === "free"} onChange={(e) => setF({ ...f, price_monthly: e.target.value })} />
        <TextField label={t("admin.plans.yearly")} inputMode="decimal" value={f.price_yearly} disabled={p.code === "free"} onChange={(e) => setF({ ...f, price_yearly: e.target.value })} />
        <label className="flex items-center gap-2 self-end text-sm"><input type="checkbox" checked={f.is_active} disabled={p.code === "free"} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />{t("admin.plans.active")}</label>
        {Object.keys(f.limits).map((k) => (
          <TextField key={k} label={t(`subscription.limits.${k}`)} hint={t("admin.plans.emptyNoLimit")} inputMode="numeric" value={f.limits[k] ?? ""}
            onChange={(e) => setF({ ...f, limits: { ...f.limits, [k]: e.target.value } })} />
        ))}
        <TextField label={t("admin.plans.providerMonthly")} value={f.provider_plan_monthly} onChange={(e) => setF({ ...f, provider_plan_monthly: e.target.value })} />
        <TextField label={t("admin.plans.providerYearly")} value={f.provider_plan_yearly} onChange={(e) => setF({ ...f, provider_plan_yearly: e.target.value })} />
        <div className="flex items-end gap-2"><Button type="submit" size="sm" disabled={save.isPending}>{t("common.save")}</Button>
          {save.isSuccess ? <span className="text-sm text-success" role="status">{t("admin.saved")}</span> : null}</div>
        {err ? <div className="sm:col-span-3"><ErrorState message={err} /></div> : null}
      </form>
    </details>
  );
}

interface BillingSettings { legal_name: string; gstin: string; address: string; state: string; sac_code: string; invoice_prefix: string; tax_invoice_ready: boolean;
  provider: string; provider_keys_set: boolean; webhook_secret_set: boolean; test_keys: boolean | null }

function BillingSettingsForm({ b }: { b: BillingSettings }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [f, setF] = useState({ legal_name: b.legal_name, gstin: b.gstin, address: b.address, state: b.state, sac_code: b.sac_code, invoice_prefix: b.invoice_prefix });
  const save = useMutation({ mutationFn: () => api.put("/admin/billing-settings/", f), onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin", "billing"] }) });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="space-y-3">
      <ul className="text-sm">
        <li>{t("admin.billing.provider")}: <strong>{b.provider}</strong></li>
        <li>{t("admin.billing.keys")}: {b.provider_keys_set ? (b.test_keys ? t("admin.billing.testKeys") : t("admin.billing.liveKeys")) : t("admin.billing.notSet")}</li>
        <li>{t("admin.billing.webhook")}: {b.webhook_secret_set ? t("admin.billing.set") : t("admin.billing.notSet")}</li>
      </ul>
      {!b.tax_invoice_ready ? <Alert tone="warning">{t("admin.billing.notReady")}</Alert> : null}
      <form className="grid gap-2 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <TextField label={t("admin.billing.legalName")} value={f.legal_name} onChange={set("legal_name")} />
        <TextField label={t("subscription.billing.gstin")} value={f.gstin} onChange={set("gstin")} error={fieldError(save.error, "gstin")} />
        <TextField label={t("subscription.billing.state")} value={f.state} onChange={set("state")} />
        <TextField label={t("admin.billing.sac")} hint={t("admin.billing.sacHint")} value={f.sac_code} onChange={set("sac_code")} />
        <TextField label={t("admin.billing.prefix")} value={f.invoice_prefix} onChange={set("invoice_prefix")} error={fieldError(save.error, "invoice_prefix")} />
        <div className="sm:col-span-2"><TextAreaField label={t("subscription.billing.address")} rows={2} value={f.address} onChange={set("address")} /></div>
        <div className="flex items-center gap-2"><Button type="submit" size="sm" disabled={save.isPending}>{t("common.save")}</Button>
          {save.isSuccess ? <span className="text-sm text-success" role="status">{t("admin.saved")}</span> : null}</div>
      </form>
    </div>
  );
}

interface PaymentEventRow { event_id: string; event_type: string; result: string; message: string; signature_valid: boolean; received_at: string; chamber: string | null; plan: string | null }

function PlansTab() {
  const { t } = useTranslation();
  const plans = useQuery({ queryKey: ["admin", "plans"], queryFn: () => api.get<AdminPlan[]>("/admin/plans/") });
  const billing = useQuery({ queryKey: ["admin", "billing"], queryFn: () => api.get<BillingSettings>("/admin/billing-settings/") });
  const events = useQuery({ queryKey: ["admin", "payment-events"], queryFn: () => api.get<Page<PaymentEventRow>>("/admin/payment-events/") });
  return (
    <div className="space-y-4">
      <Card title={t("admin.plans.title")}>
        <p className="mb-3 text-xs text-fg-muted">{t("admin.plans.note")}</p>
        <Q q={plans}>{(d) => <div className="space-y-2">{d.map((p) => <PlanEditor key={p.code} p={p} />)}</div>}</Q>
      </Card>
      <Card title={t("admin.billing.title")}><Q q={billing}>{(b) => <BillingSettingsForm b={b} />}</Q></Card>
      <Card title={t("admin.billing.events")}>
        <Q q={events}>{(d) => d.results.length ? (
          <ul className="divide-y divide-border text-sm">
            {d.results.map((e) => (
              <li key={e.event_id} className="py-1">{formatDateTime(e.received_at)} · {e.event_type} · <Badge tone={e.result === "applied" ? "success" : e.result === "error" ? "danger" : "info"}>{e.result}</Badge>
                {e.chamber ? ` · ${e.chamber}` : ""}{e.plan ? ` · ${e.plan}` : ""}{e.message ? ` · ${e.message}` : ""}</li>
            ))}
          </ul>
        ) : <EmptyState title={t("admin.none")} />}</Q>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------------ tickets

function TicketsTab() {
  const { t } = useTranslation();
  const [status, setStatus] = useState("open");
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["admin", "tickets", status, page], queryFn: () => api.get<Page<Ticket>>(`/admin/tickets/?status=${status}&page=${page}`) });
  return (
    <Card actions={<SelectField label={t("admin.show")} value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}
      options={["open", "waiting", "closed", "all"].map((s) => ({ value: s, label: t(`admin.tickets.statuses.${s}`) }))} />}>
      <Q q={q}>{(d) => d.results.length ? (
        <>
          <ul className="divide-y divide-border text-sm">
            {d.results.map((tk) => (
              <li key={tk.public_id} className="flex flex-wrap items-center gap-2 py-2">
                <Link className="font-semibold text-primary underline" to={`/app/admin/tickets/${tk.public_id}`}>{tk.subject}</Link>
                <TicketStatus status={tk.status} /><span>{tk.user.full_name}</span>
                <span className="text-fg-muted">{t(`support.categories.${tk.category}`)} · {formatDateTime(tk.last_activity_at)}</span>
                {tk.assignee ? <span className="text-fg-muted">→ {tk.assignee.full_name}</span> : null}
              </li>
            ))}
          </ul>
          <Pager page={page} data={d} setPage={setPage} />
        </>
      ) : <EmptyState title={t("admin.tickets.none")} />}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ templates & emails

interface TemplateRow { public_id: string; code: string; title: string; category: string; language: string; is_active: boolean;
  platform_review: string; platform_review_note: string; platform_reviewed_at: string | null; platform_reviewed_by: string }

function TemplateRowView({ tp }: { tp: TemplateRow }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [note, setNote] = useState(tp.platform_review_note);
  const review = useMutation({
    mutationFn: (body: Record<string, unknown>) => api.post(`/admin/templates/${tp.public_id}/review/`, { note, ...body }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin", "templates"] }),
  });
  return (
    <li className="space-y-2 py-2 text-sm">
      <p><strong>{tp.title}</strong> · {tp.language} · {tp.category}{" "}
        {tp.platform_review ? <Badge tone={tp.platform_review === "reviewed" ? "success" : "warning"}>{t(`admin.templates.${tp.platform_review}`)}</Badge> : <Badge>{t("admin.templates.notReviewed")}</Badge>}{" "}
        {!tp.is_active ? <Badge tone="danger">{t("admin.templates.hidden")}</Badge> : null}</p>
      {tp.platform_reviewed_at ? <p className="text-xs text-fg-muted">{tp.platform_reviewed_by} · {formatDateTime(tp.platform_reviewed_at)}</p> : null}
      <div className="flex flex-wrap items-end gap-2">
        <TextField label={t("admin.templates.note")} value={note} onChange={(e) => setNote(e.target.value)} />
        <Button size="sm" disabled={review.isPending} onClick={() => review.mutate({ review: "reviewed" })}>{t("admin.templates.markReviewed")}</Button>
        <Button size="sm" variant="secondary" disabled={review.isPending || note.trim().length < 5} onClick={() => review.mutate({ review: "needs_changes" })}>{t("admin.templates.markNeedsChanges")}</Button>
        <Button size="sm" variant="ghost" disabled={review.isPending} onClick={() => review.mutate({ review: tp.platform_review || "needs_changes", is_active: !tp.is_active })}>
          {tp.is_active ? t("admin.templates.hide") : t("admin.templates.show")}</Button>
      </div>
      {review.error ? <ErrorState message={fieldError(review.error, "note") ?? errorMessage(t, review.error)} /> : null}
    </li>
  );
}

function TemplatesTab() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "templates"], queryFn: () => api.get<TemplateRow[]>("/admin/templates/") });
  return (
    <Card title={t("admin.templates.title")}>
      <p className="mb-2 text-xs text-fg-muted">{t("admin.templates.explain")}</p>
      <Q q={q}>{(d) => d.length ? <ul className="divide-y divide-border">{d.map((tp) => <TemplateRowView key={tp.public_id} tp={tp} />)}</ul> : <EmptyState title={t("admin.none")} />}</Q>
    </Card>
  );
}

interface EmailRow { key: string; language: string; placeholders: string[]; default_subject: string; default_body: string; custom: boolean; subject: string; body: string; updated_at: string | null }

function EmailEditor({ row }: { row: EmailRow }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [subject, setSubject] = useState(row.subject);
  const [body, setBody] = useState(row.body);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["admin", "emails"] });
  const save = useMutation({ mutationFn: () => api.put(`/admin/email-templates/${row.key}/${row.language}/`, { subject, body }), onSuccess: refresh });
  const reset = useMutation({ mutationFn: () => api.delete(`/admin/email-templates/${row.key}/${row.language}/`), onSuccess: () => { setSubject(row.default_subject); setBody(row.default_body); refresh(); } });
  return (
    <details className="rounded-md border border-border p-3">
      <summary className="cursor-pointer text-sm"><strong>{t(`admin.emails.keys.${row.key}`)}</strong> · {row.language} {row.custom ? <Badge tone="warning">{t("admin.emails.custom")}</Badge> : null}</summary>
      <form className="mt-2 space-y-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <p className="text-xs text-fg-muted">{t("admin.emails.placeholders", { list: row.placeholders.map((p) => `{${p}}`).join(", ") })}</p>
        <TextField label={t("admin.emails.subject")} lang={row.language} value={subject} onChange={(e) => setSubject(e.target.value)} />
        <TextAreaField label={t("admin.emails.body")} lang={row.language} rows={6} value={body} onChange={(e) => setBody(e.target.value)} error={fieldError(save.error, "body")} />
        <div className="flex gap-2">
          <Button type="submit" size="sm" disabled={save.isPending}>{t("common.save")}</Button>
          {row.custom ? <Button size="sm" variant="ghost" disabled={reset.isPending} onClick={() => reset.mutate()}>{t("admin.emails.reset")}</Button> : null}
          {save.isSuccess ? <span className="text-sm text-success" role="status">{t("admin.saved")}</span> : null}
        </div>
      </form>
    </details>
  );
}

function EmailsTab() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "emails"], queryFn: () => api.get<EmailRow[]>("/admin/email-templates/") });
  return (
    <Card title={t("admin.emails.title")}>
      <p className="mb-2 text-xs text-fg-muted">{t("admin.emails.explain")}</p>
      <Q q={q}>{(d) => <div className="space-y-2">{d.map((r) => <EmailEditor key={`${r.key}-${r.language}`} row={r} />)}</div>}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ jobs & audit

interface Jobs {
  tool_jobs: { last_24h: Record<string, number>; stuck: number; recent_failures: { tool: string; error_code: string; at: string }[] };
  ai_answers: { last_24h: Record<string, number>; stuck: number };
  library_imports: { public_id: string; kind: string; status: string; added: number; failed: number; message: string; trigger: string; created_at: string }[];
  evaluations: { public_id: string; status: string; mode: string; model: string; created_at: string }[];
  emails_24h: Record<string, number>; payments_24h: Record<string, number>; subscriptions_due: number;
}

function Counts({ data }: { data: Record<string, number> }) {
  const { t } = useTranslation();
  const entries = Object.entries(data);
  return entries.length ? <span>{entries.map(([k, n]) => `${k}: ${n}`).join(" · ")}</span> : <span className="text-fg-muted">{t("admin.jobs.nothing")}</span>;
}

function JobsTab() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "jobs"], queryFn: () => api.get<Jobs>("/admin/jobs/"), refetchInterval: 30_000 });
  return (
    <Q q={q}>{(j) => (
      <div className="space-y-4">
        <Card title={t("admin.jobs.last24")}>
          <ul className="space-y-1 text-sm">
            <li><strong>{t("admin.jobs.tools")}:</strong> <Counts data={j.tool_jobs.last_24h} /> {j.tool_jobs.stuck ? <Badge tone="danger">{t("admin.jobs.stuck", { count: j.tool_jobs.stuck })}</Badge> : null}</li>
            <li><strong>{t("admin.jobs.ai")}:</strong> <Counts data={j.ai_answers.last_24h} /> {j.ai_answers.stuck ? <Badge tone="danger">{t("admin.jobs.stuck", { count: j.ai_answers.stuck })}</Badge> : null}</li>
            <li><strong>{t("admin.jobs.emails")}:</strong> <Counts data={j.emails_24h} /></li>
            <li><strong>{t("admin.jobs.payments")}:</strong> <Counts data={j.payments_24h} /></li>
            <li><strong>{t("admin.jobs.due")}:</strong> {j.subscriptions_due}</li>
          </ul>
          <p className="mt-2 text-xs text-fg-muted">{t("admin.jobs.privacy")}</p>
        </Card>
        <Card title={t("admin.jobs.failures")}>
          {j.tool_jobs.recent_failures.length ? <ul className="text-sm">{j.tool_jobs.recent_failures.map((f, i) => <li key={i}>{formatDateTime(f.at)} · {f.tool} · {f.error_code}</li>)}</ul> : <EmptyState title={t("admin.none")} />}
        </Card>
        <Card title={t("admin.jobs.imports")}>
          {j.library_imports.length ? <ul className="text-sm">{j.library_imports.map((r) => (
            <li key={r.public_id}>{formatDateTime(r.created_at)} · {r.kind} · <Badge tone={r.status === "failed" ? "danger" : r.status === "done" ? "success" : "info"}>{r.status}</Badge> · +{r.added}{r.failed ? ` / ${r.failed} ✗` : ""} {r.message}</li>
          ))}</ul> : <EmptyState title={t("admin.none")} />}
        </Card>
        <Card title={t("admin.jobs.evals")}>
          {j.evaluations.length ? <ul className="text-sm">{j.evaluations.map((r) => <li key={r.public_id}>{formatDateTime(r.created_at)} · {r.mode} · {r.model || "-"} · {r.status}</li>)}</ul> : <EmptyState title={t("admin.none")} />}
        </Card>
      </div>
    )}</Q>
  );
}

interface AuditRow { created_at: string; action: string; actor: string | null; chamber: string | null; object_type: string; object_id: string; ip_address: string | null; metadata: Record<string, unknown> }

function AuditTab() {
  const { t } = useTranslation();
  const [f, setF] = useState({ action: "", actor: "", chamber: "", from: "", to: "" });
  const [applied, setApplied] = useState(f);
  const [page, setPage] = useState(1);
  const params = new URLSearchParams({ ...applied, page: String(page) }).toString();
  const q = useQuery({ queryKey: ["admin", "audit", params], queryFn: () => api.get<Page<AuditRow>>(`/admin/audit/?${params}`) });
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  return (
    <Card>
      <form className="mb-3 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setApplied(f); setPage(1); }}>
        <TextField label={t("admin.audit.action")} value={f.action} onChange={set("action")} />
        <TextField label={t("admin.audit.actor")} value={f.actor} onChange={set("actor")} />
        <TextField label={t("admin.audit.chamber")} value={f.chamber} onChange={set("chamber")} />
        <TextField label={t("admin.audit.from")} type="date" value={f.from} onChange={set("from")} />
        <TextField label={t("admin.audit.to")} type="date" value={f.to} onChange={set("to")} />
        <Button type="submit" size="sm">{t("admin.search")}</Button>
      </form>
      <Q q={q}>{(d) => d.results.length ? (
        <>
          <ul className="divide-y divide-border text-sm">
            {d.results.map((e, i) => (
              <li key={i} className="py-1">
                <span className="text-fg-muted">{formatDateTime(e.created_at)}</span> · <strong>{e.action}</strong> · {e.actor ?? t("admin.audit.system")}
                {e.chamber ? ` · ${e.chamber}` : ""}{e.object_type ? ` · ${e.object_type} ${e.object_id}` : ""}
                {Object.keys(e.metadata).length ? <code className="ml-1 text-xs">{JSON.stringify(e.metadata)}</code> : null}
              </li>
            ))}
          </ul>
          <Pager page={page} data={d} setPage={setPage} />
        </>
      ) : <EmptyState title={t("admin.none")} />}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ support & feedback

function SupportTab() {
  const { t } = useTranslation();
  const q = useQuery({ queryKey: ["admin", "grants"], queryFn: () => api.get<Grant[]>("/admin/support-grants/") });
  return (
    <Card title={t("admin.support.title")}>
      <p className="mb-2 text-xs text-fg-muted">{t("admin.support.explain")}</p>
      <Q q={q}>{(d) => d.length ? (
        <ul className="divide-y divide-border text-sm">
          {d.map((g) => (
            <li key={g.public_id} className="flex flex-wrap items-center gap-2 py-2">
              <Link className="font-semibold text-primary underline" to={`/app/admin/support/${g.public_id}`}>{g.chamber.name}</Link>
              <span>{t("supportAccess.until", { date: formatDateTime(g.expires_at) })}</span>
              <span className="text-fg-muted">{g.granted_by}{g.reason ? ` · ${g.reason}` : ""}</span>
            </li>
          ))}
        </ul>
      ) : <EmptyState title={t("admin.support.none")} />}</Q>
    </Card>
  );
}

interface FeedbackRow { public_id: string; kind: string; sources: string[]; missing_act: string; missing_section: string; language: string; mode: string; model: string;
  created_at: string; review: string; review_note: string; eval_case: string | null }

function FeedbackReview({ f }: { f: FeedbackRow }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [review, setReview] = useState("library_gap");
  const [note, setNote] = useState("");
  const [ev, setEv] = useState({ code: "", question: "", expected_sections: "" });
  const save = useMutation({
    mutationFn: () => api.post(`/admin/feedback/${f.public_id}/review/`, { review, note, ...(review === "eval_case" ? { eval: ev } : {}) }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["admin", "feedback"] }),
  });
  if (f.review !== "new") return <p className="text-xs"><Badge>{t(`admin.feedback.reviews.${f.review}`)}</Badge> {f.review_note}{f.eval_case ? ` · ${f.eval_case}` : ""}</p>;
  return (
    <form className="grid gap-2 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <SelectField label={t("admin.feedback.outcome")} value={review} onChange={(e) => setReview(e.target.value)}
        options={["eval_case", "glossary", "library_gap", "retrieval", "no_action"].map((r) => ({ value: r, label: t(`admin.feedback.reviews.${r}`) }))} />
      <div className="sm:col-span-2"><TextField label={t("admin.feedback.note")} value={note} onChange={(e) => setNote(e.target.value)} /></div>
      {review === "eval_case" ? (
        <>
          <TextField label={t("admin.feedback.evalCode")} value={ev.code} onChange={(e) => setEv({ ...ev, code: e.target.value })} />
          <TextField label={t("admin.feedback.expected")} hint="bns:103, bnss:480" value={ev.expected_sections} onChange={(e) => setEv({ ...ev, expected_sections: e.target.value })} />
          <div className="space-y-1 sm:col-span-3"><TextAreaField label={t("admin.feedback.question")} rows={2} value={ev.question} onChange={(e) => setEv({ ...ev, question: e.target.value })} />
            <p className="text-xs text-fg-muted">{t("admin.feedback.syntheticOnly")}</p></div>
        </>
      ) : null}
      <div><Button type="submit" size="sm" disabled={save.isPending}>{t("admin.feedback.record")}</Button></div>
      {save.error ? <div className="sm:col-span-3"><ErrorState message={fieldError(save.error, "eval") ?? errorMessage(t, save.error)} /></div> : null}
    </form>
  );
}

function FeedbackTab() {
  const { t } = useTranslation();
  const [review, setReview] = useState("new");
  const [page, setPage] = useState(1);
  const q = useQuery({ queryKey: ["admin", "feedback", review, page], queryFn: () => api.get<Page<FeedbackRow> & { summary: Record<string, number> }>(`/admin/feedback/?review=${review}&page=${page}`) });
  return (
    <Card title={t("admin.feedback.title")} actions={<SelectField label={t("admin.show")} value={review} onChange={(e) => { setReview(e.target.value); setPage(1); }}
      options={[{ value: "new", label: t("admin.feedback.reviews.new") }, { value: "all", label: t("admin.all") }]} />}>
      <p className="mb-2 text-xs text-fg-muted">{t("admin.feedback.explain")}</p>
      <Q q={q}>{(d) => d.results.length ? (
        <>
          <ul className="divide-y divide-border text-sm">
            {d.results.map((f) => (
              <li key={f.public_id} className="space-y-2 py-3">
                <p><Badge tone={f.kind === "useful_source" ? "success" : "warning"}>{t(`assistant.feedback.kinds.${f.kind}`)}</Badge>{" "}
                  {f.kind === "missing_law" ? <strong>{f.missing_act}{f.missing_section ? `, ${t("assistant.section", { number: f.missing_section })}` : ""}</strong> : f.sources.join(", ") || t("admin.feedback.noLibrarySource")}
                  <span className="text-fg-muted"> · {f.language} · {f.mode}{f.model ? ` · ${f.model}` : ""} · {formatDate(f.created_at)}</span></p>
                <FeedbackReview f={f} />
              </li>
            ))}
          </ul>
          <Pager page={page} data={d} setPage={setPage} />
        </>
      ) : <EmptyState title={t("admin.feedback.none")} />}</Q>
    </Card>
  );
}

// ------------------------------------------------------------------------------------ page

export function AdminPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const [params, setParams] = useSearchParams();
  const tab = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? (params.get("tab") as Tab) : "overview";
  const go = (next: Tab) => setParams({ tab: next });
  if (me && me.account_type !== "admin") return <Alert tone="danger">{t("admin.onlyAdmins")}</Alert>;
  return (
    <div className="space-y-4">
      <PageHeader title={t("admin.title")} description={t("admin.description")} />
      <nav aria-label={t("admin.sections")} className="overflow-x-auto">
        <ul className="flex flex-wrap gap-2">
          {TABS.map((x) => (
            <li key={x}><Button size="sm" variant={tab === x ? "primary" : "ghost"} aria-current={tab === x ? "page" : undefined} onClick={() => go(x)}>{t(`admin.tabs.${x}`)}</Button></li>
          ))}
        </ul>
      </nav>
      {tab === "overview" ? <Overview go={go} /> : null}
      {tab === "verification" ? <VerificationTab /> : null}
      {tab === "users" ? <UsersTab /> : null}
      {tab === "chambers" ? <ChambersTab /> : null}
      {tab === "plans" ? <PlansTab /> : null}
      {tab === "tickets" ? <TicketsTab /> : null}
      {tab === "templates" ? <TemplatesTab /> : null}
      {tab === "emails" ? <EmailsTab /> : null}
      {tab === "jobs" ? <JobsTab /> : null}
      {tab === "audit" ? <AuditTab /> : null}
      {tab === "support" ? <SupportTab /> : null}
      {tab === "feedback" ? <FeedbackTab /> : null}
    </div>
  );
}
