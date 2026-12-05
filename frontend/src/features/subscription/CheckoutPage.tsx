import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDate, formatINR } from "../../lib/format";
import { planName, type Checkout } from "./subscription";

interface RazorpayInstance { open: () => void }
declare global {
  interface Window { Razorpay?: new (options: Record<string, unknown>) => RazorpayInstance }
}

/** Razorpay's own checkout script, loaded only when a payment is started. */
function loadRazorpay(): Promise<void> {
  if (window.Razorpay) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("razorpay"));
    document.body.appendChild(s);
  });
}

const DONE = new Set(["active", "authenticated"]);

export function CheckoutPage() {
  const { t, i18n } = useTranslation();
  const { subscriptionId } = useParams();
  const qc = useQueryClient();
  const [waiting, setWaiting] = useState(false);
  const q = useQuery({
    queryKey: ["subscription", "item", subscriptionId],
    queryFn: () => api.get<Checkout>(`/subscription/items/${subscriptionId}/`),
    // after paying, the plan starts only when the payment service's webhook arrives: keep checking
    refetchInterval: (query) => (waiting && !DONE.has(query.state.data?.subscription.status ?? "") ? 3000 : false),
  });
  const simulate = useMutation({
    mutationFn: (outcome: "success" | "failure") => api.post<Checkout>(`/subscription/items/${subscriptionId}/simulate/`, { outcome }),
    onSuccess: (data) => { qc.setQueryData(["subscription", "item", subscriptionId], data); void qc.invalidateQueries({ queryKey: ["subscription"] }); },
  });
  const [scriptError, setScriptError] = useState(false);
  const payRazorpay = async (c: Checkout) => {
    try {
      await loadRazorpay();
    } catch {
      setScriptError(true);
      return;
    }
    const Rzp = window.Razorpay;
    if (!Rzp) { setScriptError(true); return; }
    new Rzp({
      key: c.checkout.key_id, subscription_id: c.checkout.subscription_id, name: t("app.name"),
      description: planName(c.subscription.plan, i18n.language),
      handler: () => setWaiting(true),
    }).open();
  };

  if (q.isLoading) return <LoadingState label={t("common.loading")} />;
  if (q.isError || !q.data) return <ErrorState message={errorMessage(t, q.error)} />;
  const { subscription: s, checkout } = q.data;
  const amount = Number(s.period === "yearly" ? s.plan.price_yearly : s.plan.price_monthly);
  const total = amount * (1 + Number(s.plan.gst_rate) / 100);
  return (
    <div className="space-y-6">
      <PageHeader title={t("subscription.checkout.title")} />
      <Card>
        <div className="space-y-3">
          <p className="text-sm"><strong>{planName(s.plan, i18n.language)}</strong> · {t(`subscription.periods.${s.period}`)}</p>
          <p className="text-sm">{t("subscription.checkout.amount", { price: formatINR(amount), rate: Number(s.plan.gst_rate), total: formatINR(Math.round(total * 100) / 100) })}</p>
          {s.starts_at ? <Alert>{t("subscription.checkout.startsLater", { date: formatDate(s.starts_at) })}</Alert> : null}
          {s.status === "active" ? <Alert tone="success" role="status">{t("subscription.checkout.active")}</Alert>
            : s.status === "authenticated" ? <Alert tone="success" role="status">{t("subscription.checkout.scheduled")}</Alert>
            : s.status === "created" ? (
              checkout.provider === "simulated" ? (
                <div className="space-y-3">
                  <Alert tone="warning">{t("subscription.checkout.simulated")}</Alert>
                  <div className="flex flex-wrap gap-2">
                    <Button disabled={simulate.isPending} onClick={() => simulate.mutate("success")}>{t("subscription.checkout.payTest")}</Button>
                    <Button variant="secondary" disabled={simulate.isPending} onClick={() => simulate.mutate("failure")}>{t("subscription.checkout.failTest")}</Button>
                  </div>
                  {simulate.data && simulate.data.subscription.status === "created" ? <Alert tone="danger" role="alert">{t("subscription.checkout.failed")}</Alert> : null}
                  {simulate.error ? <ErrorState message={errorMessage(t, simulate.error)} /> : null}
                </div>
              ) : waiting ? (
                <LoadingState label={t("subscription.checkout.waiting")} />
              ) : (
                <div className="space-y-2">
                  <Button onClick={() => void payRazorpay(q.data)}>{t("subscription.checkout.pay")}</Button>
                  {scriptError ? <ErrorState message={t("subscription.checkout.scriptError")} /> : null}
                  <p className="text-xs text-fg-muted">{t("subscription.checkout.webhookNote")}</p>
                </div>
              )
            ) : <Alert tone="warning">{t(`subscription.status.${s.status}`)}</Alert>}
          <Link className="text-sm text-primary underline" to="/app/subscription">{t("subscription.checkout.back")}</Link>
        </div>
      </Card>
    </div>
  );
}
