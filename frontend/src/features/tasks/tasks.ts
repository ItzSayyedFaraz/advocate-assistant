import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { CaseListItem, Member, Paginated, Priority, TaskStatus } from "../../lib/types";

export const PRIORITIES: Priority[] = ["urgent", "high", "normal", "low"];

export const priorityTone = (p: Priority) =>
  p === "urgent" ? "danger" : p === "high" ? "warning" : "info";

export const statusTone = (s: TaskStatus) =>
  s === "done" || s === "approved" ? "success" : s === "changes_requested" ? "danger" : s === "submitted" ? "warning" : "info";

/** Moves a member can make by hand; review states come from the review workflow. */
export const MANUAL_MOVES: TaskStatus[] = ["todo", "in_progress", "done"];

export function useActiveMembers(enabled = true) {
  return useQuery({
    queryKey: ["chamber", "members"],
    queryFn: () => api.get<Member[]>("/chambers/current/members/"),
    enabled,
    select: (rows) => rows.filter((m) => m.status === "active"),
  });
}

export function useCaseSearch(q: string) {
  return useQuery({
    queryKey: ["cases", "picker", q],
    queryFn: () => api.get<Paginated<CaseListItem>>(`/cases/?q=${encodeURIComponent(q)}`),
  });
}
