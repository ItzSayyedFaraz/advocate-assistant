import { useQuery } from "@tanstack/react-query";

import { api } from "./api";

export interface SiteConfig { public_directory: boolean }

/** Public site switches (the client directory stays off until the legal review). */
export function useSiteConfig() {
  return useQuery({ queryKey: ["site-config"], queryFn: () => api.get<SiteConfig>("/site/config/"), staleTime: 5 * 60_000 });
}
