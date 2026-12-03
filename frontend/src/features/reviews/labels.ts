import type { ReviewStatus, ReviewSummary } from "../../lib/types";

export const reviewTone = (s: ReviewStatus) =>
  s === "approved" ? "success" : s === "rejected" ? "danger" : s === "open" ? "warning" : "info";

export function reviewKindLabel(t: (k: string) => string, r: Pick<ReviewSummary, "kind" | "action">): string {
  return r.kind === "action" ? t(`reviews.actions.${r.action}`) : t(`reviews.kinds.${r.kind}`);
}
