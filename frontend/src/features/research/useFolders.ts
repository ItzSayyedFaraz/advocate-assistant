import { useQuery } from "@tanstack/react-query";

import { api } from "../../lib/api";
import type { ResearchFolder } from "../../lib/types";

export function useFolders() {
  return useQuery({ queryKey: ["research", "folders"], queryFn: () => api.get<ResearchFolder[]>("/library/folders/") });
}
