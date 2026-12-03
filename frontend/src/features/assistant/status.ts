import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { AssistantStatus } from "../../lib/types";

export function useAssistantStatus() {
  return useQuery({ queryKey: ["assistant", "status"], queryFn: () => api.get<AssistantStatus>("/ai/assistant/status/") });
}
