import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";

export function useUnreadCount(enabled: boolean) {
  return useQuery({
    queryKey: ["notifications", "unread"],
    queryFn: () => api.get<{ unread: number }>("/notifications/unread-count/"),
    enabled,
    refetchInterval: 60_000,
  });
}
