/**
 * Some actions by juniors need the senior's approval (approval rules). The API then answers
 * 202 with { approval_required: true, review } instead of doing the action. These helpers
 * detect that and show one notice in the layout, wherever the action was started.
 */
import { useSyncExternalStore } from "react";

import type { PendingApproval } from "./types";

export function isPendingApproval(value: unknown): value is PendingApproval {
  return typeof value === "object" && value !== null && (value as { approval_required?: unknown }).approval_required === true;
}

let current: string | null = null; // review id
const listeners = new Set<() => void>();

function emit() {
  for (const l of listeners) l();
}

/** Call with any API result; returns true when it was sent for approval. */
export function announceIfPending(value: unknown): boolean {
  if (!isPendingApproval(value)) return false;
  current = value.review.public_id;
  emit();
  return true;
}

export function dismissApprovalNotice(): void {
  current = null;
  emit();
}

export function usePendingApprovalNotice(): string | null {
  return useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    () => current,
    () => null,
  );
}
