import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { CaseType } from "./types";

export function useCaseTypes() {
  return useQuery({ queryKey: ["case-types"], queryFn: () => api.get<CaseType[]>("/case-types/"), staleTime: 5 * 60_000 });
}

export function useTags() {
  return useQuery({ queryKey: ["tags"], queryFn: () => api.get<{ id: number; name: string }[]>("/tags/") });
}

/** Choose the Marathi or English variant of a name pair. */
export function pick(lang: string | undefined, en: string, mr: string): string {
  return lang === "mr" && mr ? mr : en;
}

/** Money string from the API ("1234.50") → number. */
export const amount = (value: string | null | undefined): number => Number(value ?? 0);
