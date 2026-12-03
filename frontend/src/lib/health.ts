import { useQuery } from "@tanstack/react-query";

import { apiFetch } from "./api";

export type CheckValue = "ok" | "error" | "missing" | "not_applicable";

export interface Health {
  status: "ok" | "degraded";
  version: string;
  checks: Record<string, CheckValue>;
}

export function useHealth() {
  return useQuery({
    queryKey: ["health"],
    // 503 still carries a valid health body ("degraded"), so it is data, not an error.
    queryFn: () => apiFetch<Health>("/health/", { acceptStatuses: [503] }),
    retry: false,
  });
}
