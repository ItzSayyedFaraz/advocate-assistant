import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import i18n, { SUPPORTED_LANGUAGES, storeLanguage, type Language as UiLanguage } from "../i18n";
import { api, ApiError } from "./api";
import type { Me } from "./types";

export const ME_KEY = ["me"] as const;

/** The logged-in user, or null when logged out. */
export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        return await api.get<Me>("/auth/me/");
      } catch (error) {
        if (error instanceof ApiError && (error.status === 401 || error.status === 403)) return null;
        throw error;
      }
    },
    staleTime: 60_000,
    retry: false,
  });
}

/**
 * Switch the cached session to another user (or to logged out).
 * Updates "me" in place — components already watching it re-render — and drops
 * every other cached query, which belonged to the previous session.
 */
export function switchSession(qc: QueryClient, me: Me | null): void {
  qc.setQueryData(ME_KEY, me);
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== ME_KEY[0] });
}

export function applyUserLanguage(me: Me | null | undefined): void {
  const lang = me?.preferred_language;
  if (lang && (SUPPORTED_LANGUAGES as readonly string[]).includes(lang) && i18n.language !== lang) {
    storeLanguage(lang as UiLanguage);
    void i18n.changeLanguage(lang);
  }
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { email: string; password: string; otp_code?: string }) =>
      api.post<Me>("/auth/login/", body),
    onSuccess: (me) => {
      switchSession(qc, me);
      applyUserLanguage(me);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api.post<void>("/auth/logout/"),
    onSettled: () => switchSession(qc, null),
  });
}

export function useUpdateMe() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Partial<Pick<Me, "full_name" | "preferred_language">>) => api.patch<Me>("/auth/me/", body),
    onSuccess: (me) => qc.setQueryData(ME_KEY, me),
  });
}

export function hasPermission(me: Me | null | undefined, code: string): boolean {
  const m = me?.membership;
  if (!m || m.status !== "active") return false;
  return m.role === "owner" || m.permissions[code] === true;
}

export const isOwner = (me: Me | null | undefined): boolean =>
  me?.membership?.role === "owner" && me.membership.status === "active";
