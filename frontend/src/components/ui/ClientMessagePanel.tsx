import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { api } from "../../lib/api";
import { errorMessage } from "../../lib/errors";
import { announceIfPending } from "../../lib/approvals";
import type { ClientMessage, PendingApproval } from "../../lib/types";
import { Button } from "./Button";
import { Alert } from "./Card";
import { SelectField } from "./Field";

/**
 * Prepare a message for a client and open it in WhatsApp / SMS on this device (free click-to-send).
 * The server builds the text from the template and logs it in the case history.
 */
export function ClientMessagePanel({ endpoint, clients, extraBody = {}, onClose }: {
  endpoint: string;
  clients: { public_id: string; name: string }[];
  extraBody?: Record<string, unknown>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [client, setClient] = useState(clients[0]?.public_id ?? "");
  const [language, setLanguage] = useState<"" | "en" | "mr">("");
  const [copied, setCopied] = useState(false);
  const send = useMutation({
    mutationFn: async (channel: "whatsapp_link" | "sms_link" | "copy"): Promise<ClientMessage | null> => {
      const res = await api.post<ClientMessage | PendingApproval>(endpoint, { ...extraBody, ...(clients.length ? { client } : {}), channel, ...(language ? { language } : {}) });
      return announceIfPending(res) ? null : (res as ClientMessage);
    },
    onSuccess: (msg) => {
      if (!msg) { onClose(); return; }
      if (msg.link) window.open(msg.link, "_blank", "noopener");
      // The server logged the message in the case/client history; refresh those views.
      void qc.invalidateQueries({ queryKey: ["case"] });
      void qc.invalidateQueries({ queryKey: ["client"] });
    },
  });
  const sent = send.data;
  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="space-y-3 rounded-md border border-border bg-surface-muted p-4">
      <div className="grid gap-3 sm:grid-cols-2">
        {clients.length > 1 ? (
          <SelectField label={t("message.client")} value={client} onChange={(e) => setClient(e.target.value)}
            options={clients.map((c) => ({ value: c.public_id, label: c.name }))} />
        ) : null}
        <SelectField label={t("message.language")} value={language} onChange={(e) => setLanguage(e.target.value as "" | "en" | "mr")}
          options={[{ value: "", label: t("message.clientLanguage") }, { value: "mr", label: "मराठी" }, { value: "en", label: "English" }]} />
      </div>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={send.isPending} onClick={() => send.mutate("whatsapp_link")}>{t("message.whatsapp")}</Button>
        <Button size="sm" variant="secondary" disabled={send.isPending} onClick={() => send.mutate("sms_link")}>{t("message.sms")}</Button>
        <Button size="sm" variant="secondary" disabled={send.isPending} onClick={() => send.mutate("copy")}>{t("message.showText")}</Button>
        <Button size="sm" variant="ghost" onClick={onClose}>{t("common.close")}</Button>
      </div>
      {send.error ? <Alert tone="danger">{errorMessage(t, send.error)}</Alert> : null}
      {sent ? (
        <div className="space-y-2">
          <p className="rounded border border-border bg-surface p-3 text-sm whitespace-pre-wrap">{sent.text}</p>
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <Button size="sm" variant="secondary" onClick={() => void copy(sent.text)}>{copied ? t("message.copied") : t("message.copy")}</Button>
            {sent.link ? <a className="text-primary underline" href={sent.link} target="_blank" rel="noopener noreferrer">{t("message.openAgain")}</a> : null}
            <span className="text-fg-muted">{t("message.logged")}</span>
          </div>
        </div>
      ) : <p className="text-xs text-fg-muted">{t("message.freeNote")}</p>}
    </div>
  );
}
