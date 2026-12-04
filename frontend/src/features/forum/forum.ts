import { useQuery } from "@tanstack/react-query";

import { api, apiFetch } from "../../lib/api";

export interface ForumPerson { public_id: string; full_name: string; verified: boolean }
export interface ForumTopic { slug: string; name_en: string; name_mr: string; followed: boolean }
export interface ForumMe {
  can_read: boolean; can_post: boolean; is_moderator: boolean; verified: boolean;
  own_pin_hours: number; own_pin_limit: number; read_access: string; topics: ForumTopic[];
}
export interface Headline {
  public_id: string; title: string; summary: string; source_url: string; source_name: string;
  published_at: string | null; from_feed: boolean; hidden: boolean; created_at: string;
}
export interface JudgmentLink { public_id: string; case_name: string; court_name: string; citation: string; decision_date: string | null }
export type PostStatus = "visible" | "removed" | "deleted";
export interface DiscussionSummary {
  public_id: string; title: string; topic: ForumTopic; author: ForumPerson;
  court: { code: string; name_en: string } | null; tags: string[]; headline: Headline | null; judgment: JudgmentLink | null;
  status: PostStatus; pin: "" | "own" | "site"; pinned_until: string | null;
  comment_count: number | null; agree_count: number | null; disagree_count: number | null;
  created_at: string; last_activity_at: string; edited: boolean;
}
export interface ForumComment {
  public_id: string; parent: string | null; depth: number; author: ForumPerson | null; body: string; status: PostStatus;
  removed_reason: string; mine: boolean; created_at: string; edited: boolean;
}
export interface Stance {
  public_id: string; author: ForumPerson; position: "agree" | "disagree"; reason: string; status: PostStatus;
  removed_reason: string; mine: boolean; updated_at: string;
}
export interface Poll {
  question: string; closes_at: string | null; closed: boolean; total: number; my_vote: number | null;
  options: { id: number; text: string; votes: number }[];
}
export interface DiscussionDetail extends DiscussionSummary {
  body: string; removed_reason: string; comments: ForumComment[]; stances: Stance[]; poll: Poll | null;
  attachments: { public_id: string; name: string; mime: string; size: number }[];
  mine: boolean; bookmarked: boolean; following: boolean; following_author: boolean; edit_count: number;
  appeal: { action: string; state: string | null; can_appeal: boolean } | null;
  comment_count: number; agree_count: number; disagree_count: number;
}
export interface Page<T> { count: number; next: string | null; previous: string | null; results: T[] }
export type TargetType = "discussion" | "comment" | "stance";

export function useForumMe() {
  return useQuery({ queryKey: ["forum", "me"], queryFn: () => api.get<ForumMe>("/forum/me/") });
}

export function topicName(t: { name_en: string; name_mr: string }, lang: string | undefined) {
  return lang === "mr" ? t.name_mr : t.name_en;
}

/** DELETE with a JSON body (unfollow names what to stop following). */
export function deleteWith<T>(path: string, json: unknown) {
  return apiFetch<T>(path, { method: "DELETE", json });
}

export const REPORT_CATEGORIES = ["confidential", "abusive", "spam", "misleading", "other"] as const;
