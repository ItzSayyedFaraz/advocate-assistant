import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { Button } from "../../components/ui/Button";
import { Alert, Card, PageHeader } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { EmptyState, ErrorState, LoadingState } from "../../components/ui/StateViews";
import { api } from "../../lib/api";
import { hasPermission, useMe } from "../../lib/auth";
import { applyFieldErrors, errorMessage } from "../../lib/errors";
import type { ClientRecord, Paginated } from "../../lib/types";
import { CLIENT_FIELDS, ClientForm } from "./ClientForm";

export function ClientsPage() {
  const { t } = useTranslation();
  const me = useMe().data;
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const canView = hasPermission(me, "clients.view");
  const clients = useQuery({
    queryKey: ["clients", q],
    queryFn: () => api.get<Paginated<ClientRecord>>(`/clients/?q=${encodeURIComponent(q)}`),
    placeholderData: keepPreviousData,
    enabled: canView,
  });
  const create = useMutation({
    mutationFn: (v: object) => api.post<ClientRecord>("/clients/", v),
    onSuccess: (c) => {
      void qc.invalidateQueries({ queryKey: ["clients"] });
      void navigate(`/app/clients/${c.public_id}`);
    },
  });
  if (!me) return null;
  if (!canView) return <Alert>{t("errors.permission_denied")}</Alert>;

  return (
    <div className="space-y-6">
      <PageHeader title={t("clients.title")} />
      {hasPermission(me, "clients.edit") ? (
        adding ? (
          <Card title={t("clients.add")}>
            <ClientForm submitLabel={t("clients.add")} pending={create.isPending} error={create.error}
              onCancel={() => setAdding(false)}
              onSubmit={(v, setError) => create.mutate(v, { onError: (err) => applyFieldErrors(err, setError, CLIENT_FIELDS) })} />
          </Card>
        ) : <Button onClick={() => setAdding(true)}>{t("clients.add")}</Button>
      ) : null}
      <Card>
        <div className="mb-4 max-w-sm">
          <TextField label={t("common.search")} type="search" value={q} placeholder={t("clients.searchHint")}
            onChange={(e) => setQ(e.target.value)} />
        </div>
        {clients.isPending ? <LoadingState label={t("common.loading")} /> : clients.isError ? (
          <ErrorState message={errorMessage(t, clients.error)} onRetry={() => void clients.refetch()} retryLabel={t("common.retry")} />
        ) : clients.data.results.length === 0 ? <EmptyState title={q ? t("common.noMatches") : t("clients.empty")} /> : (
          <ul className="divide-y divide-border">
            {clients.data.results.map((c) => (
              <li key={c.public_id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                <div>
                  <Link className="font-semibold text-primary underline" to={`/app/clients/${c.public_id}`}>{c.name}</Link>
                  <p className="text-sm text-fg-muted">{[c.phone, c.city].filter(Boolean).join(" · ")}</p>
                </div>
                <span className="text-sm text-fg-muted">{t("clients.caseCount", { count: c.case_count })}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
