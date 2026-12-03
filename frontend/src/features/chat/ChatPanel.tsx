import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "../../components/ui/Button";
import { Alert } from "../../components/ui/Card";
import { TextAreaField, TextField } from "../../components/ui/Field";
import { ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { formatDateTime } from "../../lib/format";
import type { ChatMessage, SignedLink, ThreadInfo } from "../../lib/types";
import { ACCEPT, formatSize } from "../files/fileUtils";

/** One conversation: messages (refreshed every few seconds), search, attachments, read ticks. */
export function ChatPanel({ threadId }: { threadId: string }) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [body, setBody] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [inputKey, setInputKey] = useState(0);
  const search = q.trim();
  const messages = useQuery({
    queryKey: ["chat", threadId, search],
    queryFn: () => api.get<{ thread: ThreadInfo; messages: ChatMessage[] }>(`/chats/${threadId}/messages/${search ? `?q=${encodeURIComponent(search)}` : ""}`),
    refetchInterval: search ? false : 5000,
  });
  const send = useMutation({
    mutationFn: () => {
      const form = new FormData();
      form.append("body", body);
      if (file) form.append("file", file);
      return api.upload<ChatMessage>(`/chats/${threadId}/messages/`, form);
    },
    onSuccess: () => {
      setBody(""); setFile(null); setInputKey((k) => k + 1);
      void qc.invalidateQueries({ queryKey: ["chat", threadId] });
      void qc.invalidateQueries({ queryKey: ["chats"] });
    },
  });
  const open = useMutation({
    mutationFn: (id: string) => api.get<SignedLink>(`/chat-messages/${id}/link/`),
    onSuccess: (link) => window.location.assign(link.url),
  });

  if (messages.isPending) return <LoadingState label={t("common.loading")} />;
  if (messages.isError) return <ErrorState message={errorMessage(t, messages.error)} onRetry={() => void messages.refetch()} retryLabel={t("common.retry")} />;
  const { thread, messages: list } = messages.data;

  return (
    <section aria-label={t("chat.conversationWith", { name: thread.other.full_name })} className="space-y-3">
      <TextField label={t("chat.search")} type="search" value={q} onChange={(e) => setQ(e.target.value)} />
      <ol className="max-h-[50vh] space-y-2 overflow-y-auto rounded-md border border-border bg-surface-muted p-3" aria-live="polite">
        {list.length === 0 ? <li className="text-sm text-fg-muted">{search ? t("chat.noMatches") : t("chat.empty")}</li> : null}
        {list.map((m) => (
          <li key={m.public_id} className={`flex ${m.mine ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[80%] rounded-lg px-3 py-2 text-sm ${m.mine ? "bg-primary/15" : "bg-surface"}`}>
              {!m.mine ? <p className="text-xs font-semibold">{m.sender.full_name}</p> : null}
              {m.body ? <p className="whitespace-pre-wrap" lang="mr">{m.body}</p> : null}
              {m.attachment ? (
                <button type="button" className="mt-1 text-primary underline" disabled={open.isPending} onClick={() => open.mutate(m.public_id)}>
                  📎 {m.attachment.name} ({formatSize(m.attachment.size)})
                </button>
              ) : null}
              <p className="mt-1 text-right text-xs text-fg-muted">
                {formatDateTime(m.created_at)}{m.mine ? ` · ${m.read ? t("chat.read") : t("chat.sent")}` : ""}
              </p>
            </div>
          </li>
        ))}
      </ol>
      {open.error ? <Alert tone="danger">{errorMessage(t, open.error)}</Alert> : null}
      {thread.can_write ? (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); if (body.trim() || file) send.mutate(); }}>
          <TextAreaField label={t("chat.message")} lang="mr" rows={3} maxLength={5000} value={body} onChange={(e) => setBody(e.target.value)} />
          <label className="grid gap-1 text-sm">
            <span className="font-semibold">{t("chat.attach")}</span>
            <input key={inputKey} type="file" accept={ACCEPT} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
          {send.error ? <Alert tone="danger">{errorMessage(t, send.error)}</Alert> : null}
          <Button type="submit" disabled={send.isPending || (!body.trim() && !file)}>{t("chat.send")}</Button>
          <p className="text-xs text-fg-muted">{t("chat.privacy")}</p>
        </form>
      ) : <Alert>{t("chat.closed")}</Alert>}
    </section>
  );
}
