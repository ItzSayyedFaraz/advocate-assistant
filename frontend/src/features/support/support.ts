export interface Person { public_id: string; full_name: string; email: string; account_type: string }
export interface Grant {
  public_id: string; chamber: { public_id: string; name: string }; granted_by: string; scope: string; reason: string;
  ticket: string | null; created_at: string; expires_at: string; revoked_at: string | null; active: boolean;
  uses: number; first_used_at: string | null;
}
export interface Ticket {
  public_id: string; subject: string; category: string; status: "open" | "waiting" | "closed"; user: Person;
  chamber: string | null; assignee: Person | null; created_at: string; last_activity_at: string;
  messages?: { author: string; from_support: boolean; body: string; created_at: string }[];
  grants?: Grant[];
}
export const TICKET_CATEGORIES = ["account", "billing", "verification", "technical", "other"] as const;
