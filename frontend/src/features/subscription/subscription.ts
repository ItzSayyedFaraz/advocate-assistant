import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";

export type LimitKey = "active_cases" | "juniors" | "storage_mb" | "ai_queries_month" | "ocr_pages_month";
export const LIMIT_KEYS: LimitKey[] = ["active_cases", "juniors", "storage_mb", "ai_queries_month", "ocr_pages_month"];
export type Period = "monthly" | "yearly";

export interface Plan {
  code: string; kind: "base" | "addon"; name_en: string; name_mr: string; description_en: string; description_mr: string;
  price_monthly: string; price_yearly: string; gst_rate: string; limits: Partial<Record<LimitKey, number | null>>; is_free: boolean;
}
export type SubStatus = "created" | "authenticated" | "active" | "past_due" | "halted" | "cancelled" | "expired" | "abandoned";
export interface Sub {
  public_id: string; plan: Plan; kind: "base" | "addon"; period: Period; status: SubStatus; provider: string;
  provider_subscription_id: string; checkout_url: string; starts_at: string | null;
  current_period_start: string | null; current_period_end: string | null; cancel_at_period_end: boolean; created_at: string;
}
export interface BillingProfile { legal_name: string; gstin: string; address: string; state: string; email: string }
export interface Overview {
  plans: Plan[]; base: Sub | null; addon: Sub | null; pending: Sub[];
  limits: Record<LimitKey, number | null>; usage: Record<LimitKey, number>; enforced: boolean; provider: string;
  can_manage: boolean; billing?: BillingProfile | null; states?: string[];
}
export interface Checkout {
  subscription: Sub;
  checkout: { provider: string; key_id: string; subscription_id: string; url: string };
}
export interface InvoiceRow {
  public_id: string; number: string; plan_name: string; period: Period; issued_at: string; total: string;
  taxable_amount: string; cgst: string; sgst: string; igst: string; test_mode: boolean; tax_invoice: boolean;
}

export function useSubscription() {
  return useQuery({ queryKey: ["subscription"], queryFn: () => api.get<Overview>("/subscription/") });
}

export function planName(p: { name_en: string; name_mr: string }, lang: string | undefined) {
  return lang === "mr" ? p.name_mr : p.name_en;
}

export function planDescription(p: Plan, lang: string | undefined) {
  return lang === "mr" ? p.description_mr : p.description_en;
}
