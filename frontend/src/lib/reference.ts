import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { Court, PracticeArea } from "./types";

export function usePracticeAreas() {
  return useQuery({ queryKey: ["ref", "practice-areas"], queryFn: () => api.get<PracticeArea[]>("/reference/practice-areas/"), staleTime: Infinity });
}

export function useCourts() {
  return useQuery({ queryKey: ["ref", "courts"], queryFn: () => api.get<Court[]>("/reference/courts/"), staleTime: Infinity });
}

/** Pick the Marathi or English name of a reference row. */
export function localName(row: { name_en: string; name_mr: string }, language: string | undefined): string {
  return language === "mr" ? row.name_mr : row.name_en;
}

export const SPOKEN_LANGUAGES = ["mr", "hi", "en", "gu", "kn", "te", "ur", "kok", "ta", "bn", "pa", "ml", "or", "sd"] as const;
